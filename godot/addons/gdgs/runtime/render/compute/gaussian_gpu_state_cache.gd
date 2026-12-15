@tool
extends RefCounted
class_name GaussianGpuStateCache

const RenderingDeviceContext := preload("res://addons/gdgs/runtime/render/compute/gaussian_rendering_device_context.gd")

const TILE_SIZE := 16
const WORKGROUP_SIZE := 512
const RADIX := 256
const PARTITION_DIVISION := 8
const PARTITION_SIZE := PARTITION_DIVISION * WORKGROUP_SIZE
## Patched (CALIPSO): no longer used. The original kept one complete render
## state per viewport size (up to 4), each with its own copy of every
## per-splat buffer (≈ 476 bytes per gaussian, 2.4 GB for 5 M): entering full
## screen doubled the video memory. A single state is now kept; a size change
## only rebuilds the size-dependent resources (see _resize_gpu_state).
const MAX_RENDER_STATES := 1
## Render calls a retired size-dependent resource survives before being freed:
## frames still in flight, and the screen-space shadow that samples the depth
## texture until it rebinds on the next frame.
const RETIRE_DELAY_CALLS := 3
const FLOATS_PER_SPLAT := 60
const FLOATS_PER_CULLED_SPLAT := 16
const BYTES_PER_FLOAT := 4
const MAX_SORT_ELEMENTS_PER_SPLAT := 10
# Relighting. Must match gsplat_projection.glsl and gaussian_light_rig.gd.
const LIGHTING_BYTES_PER_SPLAT := 4
const RELIGHT_FLOATS_PER_INSTANCE := 8
const MAX_LIGHTS := 8
const LIGHT_RIG_FLOATS := MAX_LIGHTS * 16

const SHADER_PATH_PROJECTION := "res://addons/gdgs/runtime/render/compute/shaders/gsplat_projection.glsl"
const SHADER_PATH_RADIX_UPSWEEP := "res://addons/gdgs/runtime/render/compute/shaders/radix_sort_upsweep.glsl"
const SHADER_PATH_RADIX_SPINE := "res://addons/gdgs/runtime/render/compute/shaders/radix_sort_spine.glsl"
const SHADER_PATH_RADIX_DOWNSWEEP := "res://addons/gdgs/runtime/render/compute/shaders/radix_sort_downsweep.glsl"
const SHADER_PATH_BOUNDARIES := "res://addons/gdgs/runtime/render/compute/shaders/gsplat_boundaries.glsl"
const SHADER_PATH_RENDER := "res://addons/gdgs/runtime/render/compute/shaders/gsplat_render.glsl"

class RenderState:
	extends RefCounted

	var texture_size := Vector2i.ONE
	var tile_dims := Vector2i.ONE
	var camera_projection: Projection
	var camera_view: Projection
	var camera_push_constants := PackedByteArray()
	var camera_world_position := Vector3.ZERO
	var depth_capture_alpha := 0.5
	var needs_gpu_rebuild := true
	var needs_splat_upload := false
	var needs_instance_upload := false
	var needs_relight_upload := false
	var context: GdgsRenderingDeviceContext
	var shaders: Dictionary = {}
	var pipelines: Dictionary = {}
	var descriptors: Dictionary = {}
	# Patched (CALIPSO): arrays captured by reference by the boundaries and
	# render pipelines (GdgsRenderingDeviceContext.create_pipeline), updated in
	# place on resize: descriptor set of each pass, dispatch size of the render.
	var boundaries_sets: Array = [RID()]
	var render_sets: Array = [RID()]
	var render_dims: Array = [1, 1, 1]

# Keyed by the current size, a single entry (read by scripts/screen_shadow.gd).
var _render_states: Dictionary = {}
var _render_state_lru: Array = []
var _pending_gpu_cleanup := false
# Patched (CALIPSO): size-dependent resources awaiting release, [context, RID, call].
var _retired: Array = []
var _render_calls := 0

func has_render_states() -> bool:
	return not _render_states.is_empty()

func request_cleanup() -> void:
	_pending_gpu_cleanup = true

func flush_pending_cleanup() -> void:
	if _pending_gpu_cleanup:
		cleanup_all()

## Patched (CALIPSO): one state whatever the size; a new size resizes it in
## place instead of creating a second complete state.
func get_or_create_render_state(texture_size: Vector2i):
	_render_calls += 1
	_flush_retired(false)
	var state: RenderState = null
	if not _render_states.is_empty():
		state = _render_states.values()[0]
	if state == null:
		state = RenderState.new()
		_set_state_size(state, texture_size)
	elif state.texture_size != texture_size:
		_set_state_size(state, texture_size)
		if state.context != null and not state.needs_gpu_rebuild:
			_resize_gpu_state(state)
	_render_states.clear()
	_render_states[texture_size] = state
	_render_state_lru = [texture_size]
	return state

func _set_state_size(state, texture_size: Vector2i) -> void:
	state.texture_size = texture_size
	state.tile_dims = (texture_size + Vector2i(TILE_SIZE - 1, TILE_SIZE - 1)) / TILE_SIZE

func mark_all_render_states_needs_gpu_rebuild() -> void:
	for state in _render_states.values():
		state.needs_gpu_rebuild = true

func mark_all_render_states_needs_splat_upload(value: bool) -> void:
	for state in _render_states.values():
		state.needs_splat_upload = value

func mark_all_render_states_needs_instance_upload(value: bool) -> void:
	for state in _render_states.values():
		state.needs_instance_upload = value

func mark_all_render_states_needs_relight_upload(value: bool) -> void:
	for state in _render_states.values():
		state.needs_relight_upload = value

func rebuild_gpu_state(state, point_count: int, unique_data_size: int, instance_count: int) -> void:
	cleanup_state(state)
	if point_count <= 0:
		return

	state.context = RenderingDeviceContext.create(RenderingServer.get_rendering_device())

	state.shaders["projection"] = state.context.load_shader(SHADER_PATH_PROJECTION)
	state.shaders["radix_upsweep"] = state.context.load_shader(SHADER_PATH_RADIX_UPSWEEP)
	state.shaders["radix_spine"] = state.context.load_shader(SHADER_PATH_RADIX_SPINE)
	state.shaders["radix_downsweep"] = state.context.load_shader(SHADER_PATH_RADIX_DOWNSWEEP)
	state.shaders["boundaries"] = state.context.load_shader(SHADER_PATH_BOUNDARIES)
	state.shaders["render"] = state.context.load_shader(SHADER_PATH_RENDER)

	var num_sort_elements_max := point_count * MAX_SORT_ELEMENTS_PER_SPLAT
	var num_partitions := (num_sort_elements_max + PARTITION_SIZE - 1) / PARTITION_SIZE
	var block_dims := PackedInt32Array()
	block_dims.resize(6)
	block_dims.fill(1)
	# Pre-size indirect dispatch dimensions on the CPU. On macOS/Metal, updating this
	# buffer from the projection pass can cause the entire GS pipeline to go blank.
	block_dims[0] = num_partitions
	block_dims[3] = ceili(num_sort_elements_max / 256.0)

	# Relighting buffers, sized off the same unique-splat and instance counts as
	# the data above. Always allocated (a minimum of one element) so the shader's
	# bindings stay valid even with nothing baked; the per-instance `enabled`
	# flag is what actually gates the maths.
	var unique_splat_count := maxi(1, unique_data_size / (FLOATS_PER_SPLAT * BYTES_PER_FLOAT))
	state.descriptors["splats"] = state.context.create_storage_buffer(unique_data_size)
	state.descriptors["splat_lighting"] = state.context.create_storage_buffer(
		unique_splat_count * LIGHTING_BYTES_PER_SPLAT)
	state.descriptors["light_rig"] = state.context.create_storage_buffer(
		LIGHT_RIG_FLOATS * BYTES_PER_FLOAT)
	state.descriptors["instance_relight"] = state.context.create_storage_buffer(
		maxi(1, instance_count) * RELIGHT_FLOATS_PER_INSTANCE * BYTES_PER_FLOAT)
	state.descriptors["culled_splats"] = state.context.create_storage_buffer(point_count * FLOATS_PER_CULLED_SPLAT * BYTES_PER_FLOAT)
	state.descriptors["grid_dimensions"] = state.context.create_storage_buffer(6 * 4, block_dims.to_byte_array(), RenderingDevice.STORAGE_BUFFER_USAGE_DISPATCH_INDIRECT)
	state.descriptors["histogram"] = state.context.create_storage_buffer(4 + (1 + 4 * RADIX + num_partitions * RADIX) * 4)
	state.descriptors["sort_keys"] = state.context.create_storage_buffer(num_sort_elements_max * 4 * 2)
	state.descriptors["sort_values"] = state.context.create_storage_buffer(num_sort_elements_max * 4 * 2)
	state.descriptors["splat_instance_ids"] = state.context.create_storage_buffer(point_count * 4 * 2)
	state.descriptors["instance_transforms"] = state.context.create_storage_buffer(instance_count * 16 * BYTES_PER_FLOAT)
	state.descriptors["uniforms"] = state.context.create_uniform_buffer(8 * 4)
	state.descriptors["tile_splat_pos"] = state.context.create_storage_buffer(4 * 4)

	var projection_set: RID = state.context.create_descriptor_set([
		state.descriptors["splats"],
		state.descriptors["culled_splats"],
		state.descriptors["histogram"],
		state.descriptors["sort_keys"],
		state.descriptors["sort_values"],
		state.descriptors["grid_dimensions"],
		state.descriptors["splat_instance_ids"],
		state.descriptors["instance_transforms"],
		state.descriptors["uniforms"],
		# Bindings are assigned by position in create_descriptor_set, so these
		# three must stay last and in this order to match bindings 9/10/11.
		state.descriptors["light_rig"],
		state.descriptors["splat_lighting"],
		state.descriptors["instance_relight"]
	], state.shaders["projection"], 0)

	var radix_upsweep_set: RID = state.context.create_descriptor_set([
		state.descriptors["histogram"],
		state.descriptors["sort_keys"]
	], state.shaders["radix_upsweep"], 0)

	var radix_spine_set: RID = state.context.create_descriptor_set([
		state.descriptors["histogram"]
	], state.shaders["radix_spine"], 0)

	var radix_downsweep_set: RID = state.context.create_descriptor_set([
		state.descriptors["histogram"],
		state.descriptors["sort_keys"],
		state.descriptors["sort_values"]
	], state.shaders["radix_downsweep"], 0)

	# Fresh arrays: the pipelines below capture them, and _create_size_resources
	# fills them (tile bounds, textures, descriptor sets, dispatch size).
	state.boundaries_sets = [RID()]
	state.render_sets = [RID()]
	state.render_dims = [1, 1, 1]
	_create_size_resources(state)

	state.pipelines["gsplat_projection"] = state.context.create_pipeline([ceili(point_count / 256.0), 1, 1], [projection_set], state.shaders["projection"])
	state.pipelines["radix_sort_upsweep"] = state.context.create_pipeline([], [radix_upsweep_set], state.shaders["radix_upsweep"])
	state.pipelines["radix_sort_spine"] = state.context.create_pipeline([RADIX, 1, 1], [radix_spine_set], state.shaders["radix_spine"])
	state.pipelines["radix_sort_downsweep"] = state.context.create_pipeline([], [radix_downsweep_set], state.shaders["radix_downsweep"])
	state.pipelines["gsplat_boundaries"] = state.context.create_pipeline([], state.boundaries_sets, state.shaders["boundaries"])
	state.pipelines["gsplat_render"] = state.context.create_pipeline(state.render_dims, state.render_sets, state.shaders["render"])

	state.needs_gpu_rebuild = false
	state.needs_splat_upload = true
	state.needs_instance_upload = true
	state.needs_relight_upload = true

## Patched (CALIPSO): resources that depend on the viewport size only, created
## after the per-splat buffers (descriptor sets freed before them).
func _create_size_resources(state) -> void:
	var context: GdgsRenderingDeviceContext = state.context
	state.descriptors["tile_bounds"] = context.create_storage_buffer(state.tile_dims.x * state.tile_dims.y * 2 * 4)
	state.descriptors["render_texture"] = context.create_texture(state.texture_size, RenderingDevice.DATA_FORMAT_R32G32B32A32_SFLOAT)
	state.descriptors["depth_texture"] = context.create_texture(state.texture_size, RenderingDevice.DATA_FORMAT_R32_SFLOAT)
	state.boundaries_sets[0] = context.create_descriptor_set([
		state.descriptors["histogram"],
		state.descriptors["sort_keys"],
		state.descriptors["tile_bounds"]
	], state.shaders["boundaries"], 0)
	state.render_sets[0] = context.create_descriptor_set([
		state.descriptors["culled_splats"],
		state.descriptors["sort_values"],
		state.descriptors["tile_bounds"],
		state.descriptors["tile_splat_pos"],
		state.descriptors["render_texture"],
		state.descriptors["depth_texture"]
	], state.shaders["render"], 0)
	state.render_dims[0] = state.tile_dims.x
	state.render_dims[1] = state.tile_dims.y

## Patched (CALIPSO): new viewport size on a built state. The per-splat buffers
## (data, sort, culled splats) are kept, so nothing is uploaded again; only the
## tile bounds, both textures and the two descriptor sets using them are
## recreated. The old ones are retired, freed a few calls later.
func _resize_gpu_state(state) -> void:
	var context: GdgsRenderingDeviceContext = state.context
	# Descriptor sets first: freeing a texture also frees the sets that use it.
	for rid in [state.boundaries_sets[0], state.render_sets[0],
			state.descriptors["tile_bounds"].rid, state.descriptors["render_texture"].rid,
			state.descriptors["depth_texture"].rid]:
		_retired.append([context, rid, _render_calls])
	_create_size_resources(state)

## Free the retired resources old enough (all of them if `all`).
func _flush_retired(all: bool) -> void:
	while not _retired.is_empty():
		var entry: Array = _retired[0]
		if not all and _render_calls - int(entry[2]) < RETIRE_DELAY_CALLS:
			return
		_retired.pop_front()
		# Untyped: a freed context must not reach a typed variable.
		var context: Variant = entry[0]
		if is_instance_valid(context) and context.deletion_queue.queue.has(entry[1]):
			context.deletion_queue.free_rid(context.device, entry[1])

func upload_splats(state, point_data_byte: PackedByteArray, splat_instance_ids_byte: PackedByteArray) -> void:
	if state.context == null or point_data_byte.is_empty() or splat_instance_ids_byte.is_empty():
		return
	state.context.device.buffer_update(state.descriptors["splats"].rid, 0, point_data_byte.size(), point_data_byte)
	state.context.device.buffer_update(state.descriptors["splat_instance_ids"].rid, 0, splat_instance_ids_byte.size(), splat_instance_ids_byte)
	state.needs_splat_upload = false

func upload_instance_transforms(state, instance_transforms_byte: PackedByteArray) -> void:
	if state.context == null or instance_transforms_byte.is_empty():
		return
	state.context.device.buffer_update(state.descriptors["instance_transforms"].rid, 0, instance_transforms_byte.size(), instance_transforms_byte)
	state.needs_instance_upload = false

## The baked per-splat records travel with the splat data (they change only when
## the scene's resources do), while the light rig and per-instance knobs move on
## their own cadence, so they upload separately.
func upload_splat_lighting(state, splat_lighting_byte: PackedByteArray) -> void:
	if state.context == null or splat_lighting_byte.is_empty():
		return
	state.context.device.buffer_update(state.descriptors["splat_lighting"].rid, 0, splat_lighting_byte.size(), splat_lighting_byte)

func upload_relight(state, light_rig_byte: PackedByteArray, instance_relight_byte: PackedByteArray) -> void:
	if state.context == null:
		return
	if not light_rig_byte.is_empty():
		state.context.device.buffer_update(state.descriptors["light_rig"].rid, 0, light_rig_byte.size(), light_rig_byte)
	if not instance_relight_byte.is_empty():
		state.context.device.buffer_update(state.descriptors["instance_relight"].rid, 0, instance_relight_byte.size(), instance_relight_byte)
	state.needs_relight_upload = false

func cleanup_state(state) -> void:
	if state == null:
		return
	if state.context != null:
		# Retired resources of this context go with it (its deletion queue).
		var context: GdgsRenderingDeviceContext = state.context
		_retired = _retired.filter(func(entry: Array) -> bool: return entry[0] != context)
		state.context.free()
		state.context = null
	state.shaders.clear()
	state.pipelines.clear()
	state.descriptors.clear()
	state.needs_gpu_rebuild = true
	state.needs_splat_upload = true
	state.needs_instance_upload = true
	state.needs_relight_upload = true

func cleanup_all() -> void:
	for state in _render_states.values():
		cleanup_state(state)
	_render_states.clear()
	_render_state_lru.clear()
	_pending_gpu_cleanup = false
