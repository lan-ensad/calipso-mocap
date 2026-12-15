extends MeshInstance3D
class_name ScreenShadow

## Screen-space shadow catcher: connects the decor depth texture
## (GDGS, Compute backend) to the shadow_screen.gdshader shader.
##
## While that depth is not available (Raster backend, Mobile and
## Compatibility renderers, decor loading), this node stays hidden and
## `fallback`, the ground plane, takes over.
##
## Addon not modified: reads internal fields of GDGS 3.3
## (_gpu_state_cache, _render_states, _render_state_lru, _pending_gpu_cleanup). If they are
## renamed in a later version, automatic fallback to the ground plane.

const MANAGER := preload("res://addons/gdgs/runtime/render/compute/gaussian_render_manager.gd")
const SHADER := preload("res://shaders/shadow_screen.gdshader")

## Plane catcher displayed when screen space is not usable.
@export var fallback: GeometryInstance3D
## Disable screen space (--ombre=plan option) or any shadow (--ombre=aucune).
var mode := "ecran"
## True in a headset (two views): the GDGS depth holds the last eye only, so the
## screen-space effects (this shadow, the rave wash) would be offset in the other
## one; the ground plane takes over.
var stereo := false
## True during the rave: shadow drawn with the spotlights (ambiance.gd). Otherwise this quad
## would react to their light and darken the decor in squares.
var suspended := false

var _depth := Texture2DRD.new()
var _material := ShaderMaterial.new()


func _ready() -> void:
	mesh = QuadMesh.new()
	cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	extra_cull_margin = 16384.0
	_material.shader = SHADER
	_material.render_priority = 1
	material_override = _material
	detach()


## Set the shadow of a decor: mannequin feet, direction toward the light, strength.
func configure(subject: Vector3, to_light: Vector3, strength: float) -> void:
	_material.set_shader_parameter("subject", subject)
	_material.set_shader_parameter("to_light", to_light)
	_material.set_shader_parameter("shadow_strength", strength)


## Release the GDGS texture; to be called before a decor change, which frees it.
func detach() -> void:
	_bind_depth(RID())
	_show_screen(false)


## Decor depth for another screen-space effect (rave), or null (also in stereo).
func get_depth_texture() -> Texture2D:
	return _depth if _depth.texture_rd_rid.is_valid() and not stereo else null


## Decor distance along the view axis (m) under an image point (0 to 1),
## or INF if nothing is readable. Deferred read: answer after a few frames.
func read_depth(uv: Vector2, answer: Callable) -> void:
	var rid := _find_depth()
	var device := RenderingServer.get_rendering_device()
	if not rid.is_valid():
		answer.call(INF)
		return
	var format := device.texture_get_format(rid)
	var size := Vector2i(format.width, format.height)
	var pixel := Vector2i(uv * Vector2(size)).clamp(Vector2i.ZERO, size - Vector2i.ONE)
	var receive := func(data: PackedByteArray) -> void:
		# Median of five neighboring reads, to discard an isolated gaussian in front of the surface.
		var found: Array[float] = []
		for offset: Vector2i in [Vector2i.ZERO, Vector2i(5, 0), Vector2i(-5, 0), Vector2i(0, 5), Vector2i(0, -5)]:
			var p := (pixel + offset).clamp(Vector2i.ZERO, size - Vector2i.ONE)
			var at := (p.y * size.x + p.x) * 4
			var z := data.decode_float(at) if at + 4 <= data.size() else INF
			if z > 0.3 and z < 1e19:
				found.append(z)
		found.sort()
		answer.call(found[(found.size() - 1) / 2] if found.size() >= 2 else INF)
	if device.texture_get_data_async(rid, 0, receive) != OK:
		answer.call(INF)


func _exit_tree() -> void:
	detach()


func _process(_delta: float) -> void:
	var rid := _find_depth()
	if rid != _depth.texture_rd_rid:
		_bind_depth(rid)
	_show_screen(rid.is_valid() and mode == "ecran" and not stereo)


## Rebind the texture to the material on every change: clearing then filling
## a Texture2DRD changes its internal resource, which the material does not track on its own.
func _bind_depth(rid: RID) -> void:
	_material.set_shader_parameter("gs_depth", null)
	_depth.texture_rd_rid = rid
	if rid.is_valid():
		_material.set_shader_parameter("gs_depth", _depth)


func _show_screen(active: bool) -> void:
	visible = active and not suspended
	if fallback != null:
		fallback.visible = not active and mode != "aucune" and not suspended


## Depth texture of the last GDGS render state used, or empty RID.
func _find_depth() -> RID:
	var manager: Object = MANAGER.get_instance()
	if manager == null:
		return RID()
	var cache: Object = manager.get("_gpu_state_cache")
	# Cleanup requested: textures freed at the next render.
	if cache == null or cache.get("_pending_gpu_cleanup") == true:
		return RID()
	var states: Variant = cache.get("_render_states")
	var recent: Variant = cache.get("_render_state_lru")
	if not (states is Dictionary) or not (recent is Array) or (recent as Array).is_empty():
		return RID()
	var state: Variant = states.get(recent.back())
	if state == null or state.needs_gpu_rebuild or not state.descriptors.has("depth_texture"):
		return RID()
	var rid: RID = state.descriptors["depth_texture"].rid
	var device := RenderingServer.get_rendering_device()
	return rid if device != null and device.texture_is_valid(rid) else RID()
