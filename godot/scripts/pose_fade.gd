extends SkeletonModifier3D
class_name PoseFade

## Pose fade: freezes a snapshot of the bones then progressively releases it
## toward the animated pose, to hide any discontinuity in the animation
## (take change, restart from the beginning). Also works with the animation paused:
## only the modifier weight changes.
##
## The skeleton blends the output of this modifier with the animated pose according to
## `influence` (1 = snapshot, 0 = animation): the fade curve is therefore
## carried by `influence`, updated every frame.

## Fade duration, in seconds.
@export var duration := 0.5

var _positions := PackedVector3Array()
var _rotations: Array[Quaternion] = []
var _scales := PackedVector3Array()
var _elapsed := 0.0


func _ready() -> void:
	active = false


func is_fading() -> bool:
	return active


## Drop the snapshot at once: the animated pose is shown as is (frame by frame display).
func cancel() -> void:
	active = false
	influence = 0.0


## Store the displayed pose (animation possibly already blended with a
## snapshot being faded out) and start a fade.
func capture() -> void:
	var skeleton := get_skeleton()
	if skeleton == null:
		return
	var n := skeleton.get_bone_count()
	var blending := active and _positions.size() == n
	var weight := influence if blending else 0.0
	var positions := PackedVector3Array()
	var scales := PackedVector3Array()
	var rotations: Array[Quaternion] = []
	positions.resize(n)
	scales.resize(n)
	rotations.resize(n)
	for b in n:
		var p := skeleton.get_bone_pose_position(b)
		var r := skeleton.get_bone_pose_rotation(b)
		var s := skeleton.get_bone_pose_scale(b)
		if blending:
			p = p.lerp(_positions[b], weight)
			r = r.slerp(_rotations[b], weight)
			s = s.lerp(_scales[b], weight)
		positions[b] = p
		rotations[b] = r
		scales[b] = s
	_positions = positions
	_rotations = rotations
	_scales = scales
	_elapsed = 0.0
	influence = 1.0
	active = true


func _process(delta: float) -> void:
	if not active:
		return
	_elapsed += delta
	var k := clampf(_elapsed / maxf(duration, 1e-3), 0.0, 1.0)
	if k >= 1.0:
		active = false
		influence = 0.0
		return
	# Smooth curve at both ends.
	influence = 1.0 - smoothstep(0.0, 1.0, k)


func _process_modification_with_delta(_delta: float) -> void:
	var skeleton := get_skeleton()
	if skeleton == null or _positions.size() != skeleton.get_bone_count():
		return
	for b in _positions.size():
		skeleton.set_bone_pose_position(b, _positions[b])
		skeleton.set_bone_pose_rotation(b, _rotations[b])
		skeleton.set_bone_pose_scale(b, _scales[b])
