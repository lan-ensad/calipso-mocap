extends Node3D
class_name Mannequin

## Mannequin animated with several mocap takes.
##
## The model is the "Model" child (glTF imported as a scene) or `model_scene`.
## The extra takes (`extra_take_scenes`, glTF with the same skeleton) only
## provide their animation, added to the model's AnimationPlayer: a
## single mesh in memory, take switch without any node change.
##
## Continuity: every discontinuity (take change, restart from the beginning) goes
## through a pose fade (PoseFade, skeleton modifier), including while paused.
##
## End of take: automatic looping restart, with a pose fade (the end of a
## take does not match its beginning). Without `loop`: stop on the last frame;
## "play" then restarts from the beginning.
##
## Grounding: `auto_ground` measures the feet over the whole animation (CPU
## skinning) and offsets the model; unnecessary for MPFB GLBs, already standing on y = 0.

signal playing_changed(playing: bool)
signal take_changed(take: StringName)

## Model scene (glTF imported as a scene), used when there is no "Model" child.
@export var model_scene: PackedScene
## Scenes from which only the animation is taken (same skeleton as the model).
@export var extra_take_scenes: Array[PackedScene] = []
## Initial take; empty = first animation found.
@export var initial_take: StringName = &""
## Restart from the beginning at the end of the take.
@export var loop := true
## Duration of the pose fades, in seconds.
@export var fade_duration := 0.5
## Measure and correct the feet height (models not standing on the ground).
@export var auto_ground := false
## Number of frames sampled for grounding.
@export_range(4, 256) var ground_samples := 48
## Height, above the lowest point at rest, below which a vertex
## is considered part of the feet.
@export var foot_band := 0.15

var height_rest := 0.0
var ground_offset := 0.0

var _model: Node3D
var _player: AnimationPlayer
var _skeleton: Skeleton3D
var _fade: PoseFade
var _take: StringName = &""
var _takes: Array[StringName] = []
## True if the take follows an external clock (sync_to).
var _synced := false


func _ready() -> void:
	_model = get_node_or_null("Model") as Node3D
	if _model == null:
		if model_scene == null:
			push_error("[mannequin] ni enfant « Model » ni scène de modèle assignée")
			return
		_model = model_scene.instantiate() as Node3D
		_model.name = "Model"
		add_child(_model)
	_player = _model.find_child("AnimationPlayer", true, false) as AnimationPlayer
	_skeleton = _find_skeleton(_model)
	if _player == null:
		push_warning("[mannequin] aucun AnimationPlayer dans le modèle")
	else:
		_collect_takes()
		_player.animation_finished.connect(_on_animation_finished)
	if _skeleton != null:
		_fade = PoseFade.new()
		_fade.name = "PoseFade"
		_fade.duration = fade_duration
		_skeleton.add_child(_fade)

	_measure_and_ground()
	var start := initial_take if _takes.has(initial_take) else (_takes[0] if not _takes.is_empty() else &"")
	_take = start
	# First frame, paused; the scene starts the playback (main.gd).
	_show_frame(0.0)
	take_changed.emit(_take)


## Names of the available takes, in order (model then extra takes).
func get_takes() -> Array[StringName]:
	return _takes


func get_take() -> StringName:
	return _take


func is_playing() -> bool:
	return _player != null and _player.is_playing()


func get_length() -> float:
	if _player == null or _take == &"":
		return 0.0
	return _player.get_animation(_take).length


func get_time() -> float:
	if _player == null or _player.assigned_animation == &"":
		return 0.0
	return _player.current_animation_position


## Duration of one frame of the current take (s): sampling step of the mocap,
## kept by the glTF import (25, 60 or 85 frames per second depending on the take).
func get_frame_duration() -> float:
	if _player == null or _take == &"":
		return 1.0 / 30.0
	var step := _player.get_animation(_take).step
	return step if step > 1e-4 else 1.0 / 30.0


## Number of frames of the current take (first and last included).
func get_frame_count() -> int:
	return roundi(get_length() / get_frame_duration()) + 1


## Frame displayed, from 0 to get_frame_count() - 1.
func get_frame() -> int:
	return clampi(roundi(get_time() / get_frame_duration()), 0, get_frame_count() - 1)


## Show frame `frame` of the current take, paused, without a pose fade.
func seek_frame(frame: int) -> void:
	seek(clampi(frame, 0, get_frame_count() - 1) * get_frame_duration())


## Play; at the end of the take, restart from the beginning with a fade.
func play() -> void:
	if _player == null or _take == &"":
		return
	if get_time() >= get_length() - 1e-3:
		_fade_to(_take, 0.0, true)
	else:
		_player.play(_take)
		playing_changed.emit(true)


func pause() -> void:
	if _player == null:
		return
	_player.pause()
	playing_changed.emit(false)


func toggle() -> void:
	if is_playing():
		pause()
	else:
		play()


## Change take: start from the beginning, play/pause state kept, pose fade.
func set_take(take: StringName) -> void:
	if _player == null or not _takes.has(take) or take == _take:
		return
	var was_playing := is_playing()
	_take = take
	_fade_to(take, 0.0, was_playing)
	take_changed.emit(take)


## Place the current take at time `time`, paused (timeline, screenshots): exact pose,
## any fade in progress dropped.
func seek(time: float) -> void:
	if _fade != null:
		_fade.cancel()
	_show_frame(clampf(time, 0.0, get_length()))


## Sync the current take to an external clock, to be called every frame:
## `target` = desired position (s), within a loop of `cycle` seconds that starts
## at `start` in the take. Small offset: adjusted speed; large offset: fade.
func sync_to(target: float, cycle: float, start: float) -> void:
	if _player == null or not is_playing():
		return
	_synced = true
	var time := get_time()
	if time - start >= cycle - 0.02 or time >= get_length() - 0.02:
		_fade_to(_take, start + (target if target < cycle * 0.5 else 0.0), true)
		return
	# Take slightly shorter than the cycle: last second stretched, to end on the first beat.
	var end := get_length() - start
	var pace := 1.0
	var wanted := target
	if end < cycle and target > end - 1.0:
		pace = 1.0 / (1.0 + cycle - end)
		wanted = end - 1.0 + (target - end + 1.0) * pace
	var gap := wanted - (time - start)
	gap -= roundf(gap / cycle) * cycle
	if absf(gap) > 0.4:
		_fade_to(_take, clampf(start + target, 0.0, get_length()), true)
	else:
		_player.speed_scale = clampf(pace + gap, 0.85, 1.1)


## Restore the take to its normal speed.
func release_sync() -> void:
	if _player != null and _synced:
		_player.speed_scale = 1.0
	_synced = false


func _fade_to(take: StringName, time: float, playing: bool) -> void:
	if _fade != null:
		_fade.duration = fade_duration
		_fade.capture()
	_player.play(take)
	_player.seek(time, true)
	if not playing:
		_player.pause()
	playing_changed.emit(playing)


func _show_frame(time: float) -> void:
	if _player == null or _take == &"":
		return
	_player.play(_take)
	_player.seek(time, true)
	_player.pause()
	playing_changed.emit(false)


func _on_animation_finished(_name: StringName) -> void:
	if loop or _synced:
		_fade_to(_take, 0.0, true)
	else:
		# Stop on the last frame: the AnimationPlayer keeps the final pose.
		playing_changed.emit(false)


## Gather the animations of the model and of the extra takes into the
## default library of the model's AnimationPlayer.
func _collect_takes() -> void:
	var library := _player.get_animation_library(&"")
	if library == null:
		library = AnimationLibrary.new()
		_player.add_animation_library(&"", library)
	for name in _player.get_animation_list():
		_add_take(StringName(name))
	for scene in extra_take_scenes:
		if scene == null:
			continue
		var instance := scene.instantiate()
		var other := instance.find_child("AnimationPlayer", true, false) as AnimationPlayer
		if other == null:
			push_warning("[mannequin] prise sans AnimationPlayer : %s" % scene.resource_path)
		else:
			for name in other.get_animation_list():
				if _player.has_animation(name):
					continue
				library.add_animation(StringName(name), other.get_animation(name))
				_add_take(StringName(name))
		instance.free()
	# Extra take scenes released: their animations stay in the
	# library, their meshes and textures (dressed mannequin: up to 17 MB of
	# graphics memory per file) are no longer used.
	extra_take_scenes = []
	for take in _takes:
		_player.get_animation(take).loop_mode = Animation.LOOP_NONE
	var described: PackedStringArray = []
	for take in _takes:
		described.append("%s (%.2f s)" % [take, _player.get_animation(take).length])
	print("[mannequin] prises : %s" % ", ".join(described))


func _add_take(take: StringName) -> void:
	if take == &"RESET" or _takes.has(take):
		return
	_takes.append(take)


## Distance along a ray (unit direction) to the body in its current
## pose, or INF. Body approximated by an 11 cm sphere at each joint
## and at the middle of each bone.
func hit_distance(origin: Vector3, direction: Vector3) -> float:
	const RADIUS := 0.11
	var best := INF
	if _skeleton == null or not is_visible_in_tree():
		return best
	for bone in _skeleton.get_bone_count():
		var at := _skeleton.global_transform * _skeleton.get_bone_global_pose(bone).origin
		var parent := _skeleton.get_bone_parent(bone)
		var start := at if parent < 0 else _skeleton.global_transform * _skeleton.get_bone_global_pose(parent).origin
		for center: Vector3 in [at, (at + start) * 0.5]:
			var along := (center - origin).dot(direction)
			if along > RADIUS and along < best and (origin + direction * along).distance_to(center) < RADIUS:
				best = along
	return best


## Measure the height; with `auto_ground`, put the feet on y = 0.
func _measure_and_ground() -> void:
	var meshes := _find_skinned_meshes(_model)
	if _skeleton == null or meshes.is_empty():
		var aabb := _static_aabb(_model)
		height_rest = aabb.size.y
		if auto_ground:
			ground_offset = -aabb.position.y
			_model.position.y = ground_offset
		print("[mannequin] hauteur=%.3f m (AABB statique), décalage=%.3f m" % [height_rest, ground_offset])
		return

	var data := []
	for mi in meshes:
		data.append(_prepare_skin_data(mi, _skeleton))
	var rest_mats := _bind_matrices(_skeleton, data, true)
	var rest_box := AABB()
	var first := true
	for i in data.size():
		for p in _skin_points(data[i], rest_mats[i], null):
			if first:
				rest_box = AABB(p, Vector3.ZERO)
				first = false
			else:
				rest_box = rest_box.expand(p)
	height_rest = rest_box.size.y
	if not auto_ground:
		print("[mannequin] hauteur=%.3f m (repos), pieds au repos y=%.3f m, sans recalage" % [
			height_rest, rest_box.position.y])
		_check_height()
		return

	# Animation sampling: feet minimum per frame, median.
	var foot_limit := rest_box.position.y + foot_band
	for i in data.size():
		var feet := PackedInt32Array()
		var pts := _skin_points(data[i], rest_mats[i], null)
		for v in pts.size():
			if pts[v].y <= foot_limit:
				feet.append(v)
		data[i]["feet"] = feet
	var minima := PackedFloat32Array()
	if _player != null and _take_for_ground() != &"":
		var anim := _take_for_ground()
		var length := _player.get_animation(anim).length
		_player.play(anim)
		for s in ground_samples:
			_player.seek(length * float(s) / float(ground_samples), true)
			_skeleton.force_update_all_bone_transforms()
			var mats := _bind_matrices(_skeleton, data, false)
			var lowest := INF
			for i in data.size():
				for p in _skin_points(data[i], mats[i], data[i]["feet"]):
					lowest = minf(lowest, p.y)
			minima.append(lowest)
		_player.seek(0.0, true)
		_player.pause()
	if minima.is_empty():
		minima.append(rest_box.position.y)
	var sorted := minima.duplicate()
	sorted.sort()
	var median: float = sorted[floori(sorted.size() / 2.0)]
	ground_offset = -median
	_model.position.y = ground_offset
	print("[mannequin] hauteur=%.3f m (repos) ; min pieds par image : [%.3f, %.3f] m, médiane %.3f m ; décalage appliqué=%.3f m" % [
		height_rest, sorted[0], sorted[sorted.size() - 1], median, ground_offset])
	_check_height()


func _take_for_ground() -> StringName:
	return _takes[0] if not _takes.is_empty() else &""


func _check_height() -> void:
	if height_rest < 1.2 or height_rest > 2.2:
		push_warning("[mannequin] hauteur peu réaliste : %.2f m" % height_rest)


func _find_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node
	for c in node.get_children():
		var found := _find_skeleton(c)
		if found != null:
			return found
	return null


func _find_skinned_meshes(node: Node) -> Array:
	var out := []
	if node is MeshInstance3D and (node as MeshInstance3D).skin != null and (node as MeshInstance3D).mesh != null:
		out.append(node)
	for c in node.get_children():
		out.append_array(_find_skinned_meshes(c))
	return out


func _static_aabb(node: Node) -> AABB:
	var box := AABB()
	var first := true
	for mi in node.find_children("*", "MeshInstance3D", true, false):
		var b: AABB = global_transform.affine_inverse() * (mi as MeshInstance3D).global_transform * (mi as MeshInstance3D).get_aabb()
		box = b if first else box.merge(b)
		first = false
	return box


## Extract vertices, bones and weights from every surface of a skinned mesh.
func _prepare_skin_data(mi: MeshInstance3D, skeleton: Skeleton3D) -> Dictionary:
	var verts := PackedVector3Array()
	var bones := PackedInt32Array()
	var weights := PackedFloat32Array()
	var influences := 4
	for s in mi.mesh.get_surface_count():
		var arrays := mi.mesh.surface_get_arrays(s)
		var sv: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var sb: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var sw: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		if sv.is_empty() or sb.is_empty():
			continue
		influences = floori(float(sb.size()) / float(sv.size()))
		verts.append_array(sv)
		bones.append_array(sb)
		weights.append_array(sw)
	var bind_bones := PackedInt32Array()
	for b in mi.skin.get_bind_count():
		var bone := mi.skin.get_bind_bone(b)
		if bone < 0:
			bone = skeleton.find_bone(mi.skin.get_bind_name(b))
		bind_bones.append(bone)
	# Measurement frame: local space of this node, whose y = 0 plane is the ground.
	# Godot 4 applies the MeshInstance3D transform after skinning.
	var to_local := global_transform.affine_inverse() * mi.global_transform
	return {
		"skin": mi.skin, "verts": verts, "bones": bones, "weights": weights,
		"influences": influences, "bind_bones": bind_bones,
		"to_local": to_local, "feet": null,
	}


func _bind_matrices(skeleton: Skeleton3D, data: Array, rest: bool) -> Array:
	var out := []
	for d in data:
		var skin: Skin = d["skin"]
		var mats := []
		for b in skin.get_bind_count():
			var bone: int = d["bind_bones"][b]
			var pose := skeleton.get_bone_global_rest(bone) if rest else skeleton.get_bone_global_pose(bone)
			mats.append(pose * skin.get_bind_pose(b))
		out.append(mats)
	return out


func _skin_points(d: Dictionary, mats: Array, subset: Variant) -> PackedVector3Array:
	var verts: PackedVector3Array = d["verts"]
	var bones: PackedInt32Array = d["bones"]
	var weights: PackedFloat32Array = d["weights"]
	var k: int = d["influences"]
	var to_local: Transform3D = d["to_local"]
	var indices: PackedInt32Array
	if subset == null:
		indices = PackedInt32Array(range(verts.size()))
	else:
		indices = subset
	var out := PackedVector3Array()
	out.resize(indices.size())
	for n in indices.size():
		var v := indices[n]
		var src := verts[v]
		var p := Vector3.ZERO
		for j in k:
			var w := weights[v * k + j]
			if w > 0.0:
				p += w * ((mats[bones[v * k + j]] as Transform3D) * src)
		out[n] = to_local * p
	return out
