extends Node3D
class_name Mannequin

## Mannequin animé : utilise l'enfant « Model » (ou instancie `model_scene`),
## mesure sa hauteur, pose ses pieds sur le plan y = 0 du nœud parent et pilote
## l'AnimationPlayer (lecture en boucle, pause, retour à la première image).
##
## La mise au sol repose sur un skinning CPU des sommets du bas du corps,
## échantillonné sur toute l'animation : le décalage vertical retenu est la
## médiane des minima par image, ce qui garde le contact du pied d'appui à
## quelques centimètres près sur tout le cycle, sans dépendre du renderer.

signal playing_changed(playing: bool)

## Scène du modèle (glTF importé en scène), utilisée en l'absence d'enfant « Model ».
@export var model_scene: PackedScene
## Animation à jouer ; vide = première animation trouvée.
@export var animation_name: StringName = &""
## Nombre d'images échantillonnées pour la mise au sol.
@export_range(4, 256) var ground_samples := 48
## Hauteur, au-dessus du point le plus bas au repos, sous laquelle un sommet
## est considéré comme appartenant aux pieds.
@export var foot_band := 0.15

var height_rest := 0.0
var height_first_frame := 0.0
var ground_offset := 0.0

var _model: Node3D
var _player: AnimationPlayer
var _anim: StringName = &""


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
	if _player == null:
		push_warning("[mannequin] aucun AnimationPlayer dans le modèle")
	else:
		_anim = animation_name
		if _anim == &"" or not _player.has_animation(_anim):
			var names := _player.get_animation_list()
			_anim = StringName(names[0]) if names.size() > 0 else &""
		if _anim != &"":
			_player.get_animation(_anim).loop_mode = Animation.LOOP_LINEAR
	_ground_model()
	# Démarrer en pause sur la première image.
	stop_at_start()


func is_playing() -> bool:
	return _player != null and _player.is_playing()


func play() -> void:
	if _player == null or _anim == &"":
		return
	_player.play(_anim)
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


## Placer l'animation sur sa première image, en pause.
func stop_at_start() -> void:
	if _player == null or _anim == &"":
		return
	_player.play(_anim)
	_player.seek(0.0, true)
	_player.pause()
	playing_changed.emit(false)


## Mesurer la hauteur et calculer le décalage vertical qui pose les pieds au sol.
func _ground_model() -> void:
	var skeleton := _find_skeleton(_model)
	var meshes := _find_skinned_meshes(_model)
	if skeleton == null or meshes.is_empty():
		# Repli sans squelette : AABB statique des maillages.
		var aabb := _static_aabb(_model)
		height_rest = aabb.size.y
		ground_offset = -aabb.position.y
		_model.position.y = ground_offset
		print("[mannequin] hauteur=%.3f m (AABB statique), décalage=%.3f m" % [height_rest, ground_offset])
		return

	var data := []
	for mi in meshes:
		data.append(_prepare_skin_data(mi, skeleton))

	# Pose de repos : hauteur et sélection des sommets des pieds.
	var rest_mats := _bind_matrices(skeleton, data, true)
	var rest_box := AABB()
	var first := true
	for i in data.size():
		var pts := _skin_points(data[i], rest_mats[i], null)
		for p in pts:
			if first:
				rest_box = AABB(p, Vector3.ZERO)
				first = false
			else:
				rest_box = rest_box.expand(p)
	height_rest = rest_box.size.y
	var foot_limit := rest_box.position.y + foot_band
	for i in data.size():
		var feet := PackedInt32Array()
		var pts := _skin_points(data[i], rest_mats[i], null)
		for v in pts.size():
			if pts[v].y <= foot_limit:
				feet.append(v)
		data[i]["feet"] = feet

	# Échantillonnage de l'animation : minimum des pieds par image.
	var minima := PackedFloat32Array()
	if _player != null and _anim != &"":
		var length := _player.get_animation(_anim).length
		_player.play(_anim)
		for s in ground_samples:
			var t := length * float(s) / float(ground_samples)
			_player.seek(t, true)
			skeleton.force_update_all_bone_transforms()
			var mats := _bind_matrices(skeleton, data, false)
			var lowest := INF
			for i in data.size():
				for p in _skin_points(data[i], mats[i], data[i]["feet"]):
					lowest = minf(lowest, p.y)
			minima.append(lowest)
			if s == 0:
				height_first_frame = _full_height(data, mats)
		_player.seek(0.0, true)
		_player.pause()
	if minima.is_empty():
		minima.append(rest_box.position.y)

	var sorted := minima.duplicate()
	sorted.sort()
	var median: float = sorted[floori(sorted.size() / 2.0)]
	ground_offset = -median
	_model.position.y = ground_offset
	print("[mannequin] hauteur=%.3f m (repos), %.3f m (image 0) ; min pieds par image : [%.3f, %.3f] m, médiane %.3f m ; décalage appliqué=%.3f m" % [
		height_rest, height_first_frame, sorted[0], sorted[sorted.size() - 1], median, ground_offset
	])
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


## Extraire sommets, os et poids de toutes les surfaces d'un maillage skinné.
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
	# Repère de mesure : espace local de ce nœud, dont le plan y = 0 est le sol.
	# Godot 4 applique la transformation du MeshInstance3D après le skinning.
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


func _full_height(data: Array, mats: Array) -> float:
	var lo := INF
	var hi := -INF
	for i in data.size():
		for p in _skin_points(data[i], mats[i], null):
			lo = minf(lo, p.y)
			hi = maxf(hi, p.y)
	return hi - lo
