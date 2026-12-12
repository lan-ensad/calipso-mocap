extends SkeletonModifier3D
class_name PoseFade

## Fondu de pose : fige un instantané des os puis le relâche progressivement
## vers la pose animée, pour masquer toute discontinuité de l'animation
## (changement de prise, reprise au début). Fonctionne aussi animation en pause :
## seul le poids du modificateur évolue.
##
## Le squelette mélange la sortie de ce modificateur avec la pose animée selon
## `influence` (1 = instantané, 0 = animation) : la courbe de fondu est donc
## portée par `influence`, mise à jour à chaque image.

## Durée du fondu, en secondes.
@export var duration := 0.5

var _positions := PackedVector3Array()
var _rotations: Array[Quaternion] = []
var _scales := PackedVector3Array()
var _elapsed := 0.0


func _ready() -> void:
	active = false


func is_fading() -> bool:
	return active


## Mémoriser la pose affichée (animation éventuellement déjà mêlée à un
## instantané en cours de fondu) et démarrer un fondu.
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
	# Courbe douce aux deux extrémités.
	influence = 1.0 - smoothstep(0.0, 1.0, k)


func _process_modification_with_delta(_delta: float) -> void:
	var skeleton := get_skeleton()
	if skeleton == null or _positions.size() != skeleton.get_bone_count():
		return
	for b in _positions.size():
		skeleton.set_bone_pose_position(b, _positions[b])
		skeleton.set_bone_pose_rotation(b, _rotations[b])
		skeleton.set_bone_pose_scale(b, _scales[b])
