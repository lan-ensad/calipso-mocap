# Vérification sans interface du GLB importé : animation, durée, os, hauteur, poses échantillonnées.
extends SceneTree

func _initialize() -> void:
	var path := "res://mpfb_trial1.glb"
	var ps: PackedScene = load(path)
	if ps == null:
		print("ECHEC chargement ", path)
		quit(1)
		return
	var inst := ps.instantiate()
	root.add_child.call_deferred(inst)
	await process_frame
	await process_frame
	var players := inst.find_children("*", "AnimationPlayer", true, false)
	var ap: AnimationPlayer = players[0]
	var names := ap.get_animation_list()
	print("animations: ", names)
	var anim := ap.get_animation(names[0])
	print("duree_s: ", anim.length, " pistes: ", anim.get_track_count(), " boucle: ", anim.loop_mode)
	var sk: Skeleton3D = inst.find_children("*", "Skeleton3D", true, false)[0]
	print("os: ", sk.get_bone_count(), " racine: ", sk.get_bone_name(0))
	var mi: MeshInstance3D = inst.find_children("*", "MeshInstance3D", true, false)[0]
	var aabb := mi.get_aabb()
	print("maillage: ", mi.name, " sommets_surface0: ", mi.mesh.surface_get_array_len(0), " aabb: ", aabb, " hauteur_m: ", aabb.size.y)
	print("materiau: ", mi.mesh.surface_get_material(0).resource_name if mi.mesh.surface_get_material(0) else "aucun")
	ap.play(names[0])
	for t in [0.0, 2.8, 4.24, 7.08, 9.92]:
		ap.seek(t, true)
		await process_frame
		var g := sk.global_transform
		var head := (g * sk.get_bone_global_pose(sk.find_bone("head"))).origin
		var hand_l := (g * sk.get_bone_global_pose(sk.find_bone("hand_l"))).origin
		var foot_l := (g * sk.get_bone_global_pose(sk.find_bone("foot_l"))).origin
		var ball_l := (g * sk.get_bone_global_pose(sk.find_bone("ball_l"))).origin
		var fwd := Vector3(ball_l.x - foot_l.x, 0.0, ball_l.z - foot_l.z).normalized()
		print("t=%.2f tete_y=%.3f main_g_y=%.3f cheville_g_y=%.3f avant_pied_g=(%.2f, %.2f)" % [t, head.y, hand_l.y, foot_l.y, fwd.x, fwd.z])
	quit(0)
