extends RefCounted
class_name SogLoader

## Chargement d'un décor SOG v2 regroupé (.sog : zip sans compression) en
## GaussianResource GDGS, à l'exécution, sans passer par l'import GDGS.
##
## Pourquoi : la ressource importée par GDGS pèse ≈ 490 octets par gaussienne
## (2,4 Go pour 5 M, import de plusieurs minutes), alors que le .sog en pèse ≈ 15.
## Le .sog est donc embarqué tel quel (importeur « keep ») et décodé au lancement.
##
## Voie GPU (Forward+, Mobile : RenderingDevice disponible) :
##   1. lecture du zip et décodage des textures WebP sans perte (C++, en parallèle) ;
##   2. shader de calcul shaders/sog_decode.glsl sur un RenderingDevice local :
##      positions, covariances, opacités, harmoniques sphériques, dans la
##      disposition GDGS (60 flottants par gaussienne) ;
##   3. relecture des tampons : point_data_byte et xyz. point_data_float
##      (copie flottante, utile seulement à l'outil de collision GDGS) n'est
##      pas rempli, d'où la moitié de la mémoire de la ressource importée.
## Les positions ne sont pas recentrées : centre = (0, 0, 0).
##
## Voie de secours (Compatibility : pas de RenderingDevice) : décodeur et
## constructeur GDGS en GDScript, lents (de l'ordre de la minute pour 5 M).
## Le constructeur recentre les positions sur leur barycentre ; celui-ci est
## retrouvé exactement (premier point brut moins premier point recentré) et
## renvoyé dans « centre », pour corriger l'origine du nœud.
##
## Appel prévu depuis un fil secondaire (WorkerThreadPool) : aucune dépendance
## à l'arbre de scène.

# Préchargé avec le script (fil principal) : un load() depuis un fil du
# WorkerThreadPool laisse un objet orphelin à la sortie (Godot 4.8).
const DECODE_SHADER: RDShaderFile = preload("res://shaders/sog_decode.glsl")
const GaussianResourceScript := preload("res://addons/gdgs/runtime/resources/gaussian_resource.gd")
const GdgsSogDecoder := preload("res://addons/gdgs/importers/decoders/sog_decoder.gd")
const GdgsBuilder := preload("res://addons/gdgs/importers/builders/gaussian_resource_builder.gd")

const FLOATS_PER_SPLAT := 60
const WORKGROUP := 256
const MAX_GROUPS := 65535
const SH_COEFFS_PER_BAND := {0: 0, 1: 3, 2: 8, 3: 15}
const PIXEL_KEYS := ["means_l", "means_u", "quats", "scales", "sh0", "labels", "centroids"]


## Charger un .sog. Résultat : {ok, message, resource, count, centre (Vector3),
## sh_bands, path_used ("gpu" ou "gdgs"), timings (Dictionary, ms)}.
static func load_sog(path: String, allow_gpu := true) -> Dictionary:
	var t0 := Time.get_ticks_usec()
	var result := {}
	if allow_gpu and _gpu_available():
		result = _load_gpu(path)
		if not bool(result.get("ok", false)):
			push_warning("[sog] voie GPU en échec (%s), repli sur le décodeur GDGS" % str(result.get("message", "")))
			result = _load_gdgs(path)
	else:
		result = _load_gdgs(path)
	if bool(result.get("ok", false)):
		(result["timings"] as Dictionary)["total_ms"] = (Time.get_ticks_usec() - t0) / 1000.0
	return result


## RenderingDevice disponible : vrai en Forward+ et Mobile, faux en Compatibility.
static func _gpu_available() -> bool:
	return RenderingServer.get_rendering_device() != null


# --- Voie GPU -----------------------------------------------------------------

static func _load_gpu(path: String) -> Dictionary:
	var timings := {}
	var t := Time.get_ticks_usec()

	var zip := ZIPReader.new()
	if zip.open(path) != OK:
		return _error("ouverture impossible : %s" % path)
	var meta: Variant = JSON.parse_string(zip.read_file("meta.json").get_string_from_utf8())
	if typeof(meta) != TYPE_DICTIONARY or int(meta.get("version", -1)) != 2:
		zip.close()
		return _error("meta.json absent ou version SOG différente de 2")
	var count := int(meta.get("count", 0))
	if count <= 0:
		zip.close()
		return _error("nombre de gaussiennes invalide")

	var shn: Dictionary = meta.get("shN", {})
	var bands := int(shn.get("bands", 0)) if not shn.is_empty() else 0
	if not SH_COEFFS_PER_BAND.has(bands):
		zip.close()
		return _error("nombre de bandes SH non pris en charge : %d" % bands)
	var shn_coeffs: int = SH_COEFFS_PER_BAND[bands]

	# Fichiers WebP par rôle.
	var files := {
		"means_l": String(meta["means"]["files"][0]),
		"means_u": String(meta["means"]["files"][1]),
		"quats": String(meta["quats"]["files"][0]),
		"scales": String(meta["scales"]["files"][0]),
		"sh0": String(meta["sh0"]["files"][0]),
	}
	if shn_coeffs > 0:
		files["centroids"] = String(shn["files"][0])
		files["labels"] = String(shn["files"][1])
	var compressed := {}
	for key in files:
		compressed[key] = zip.read_file(files[key])
		if (compressed[key] as PackedByteArray).is_empty():
			zip.close()
			return _error("entrée absente du zip : %s" % files[key])
	zip.close()
	timings["zip_ms"] = _ms_since(t)

	# Décodage WebP en parallèle (libwebp, C++), un fil par texture.
	t = Time.get_ticks_usec()
	var keys: Array = compressed.keys()
	var images: Array = []
	images.resize(keys.size())
	var decode := func(index: int) -> void:
		var image := Image.new()
		if image.load_webp_from_buffer(compressed[keys[index]]) != OK:
			return
		if image.get_format() != Image.FORMAT_RGBA8:
			image.convert(Image.FORMAT_RGBA8)
		images[index] = image
	var group := WorkerThreadPool.add_group_task(decode, keys.size(), -1, true, "sog_webp")
	WorkerThreadPool.wait_for_group_task_completion(group)
	compressed.clear()
	var pixels := {}
	var centroid_width := 1
	for i in keys.size():
		var image: Image = images[i]
		if image == null:
			return _error("décodage WebP impossible : %s" % files[keys[i]])
		if keys[i] == "centroids":
			centroid_width = image.get_width()
		elif image.get_width() * image.get_height() < count:
			return _error("texture %s trop petite pour %d gaussiennes" % [keys[i], count])
		pixels[keys[i]] = image.get_data()
	images.clear()
	timings["webp_ms"] = _ms_since(t)

	# Dictionnaires : échelles, SH0, SH d'ordre supérieur (768 flottants).
	var codebooks := PackedFloat32Array()
	codebooks.resize(768)
	_copy_codebook(meta["scales"].get("codebook", []), codebooks, 0)
	_copy_codebook(meta["sh0"].get("codebook", []), codebooks, 256)
	if shn_coeffs > 0:
		_copy_codebook(shn.get("codebook", []), codebooks, 512)

	var mins: Array = meta["means"].get("mins", [0, 0, 0])
	var maxs: Array = meta["means"].get("maxs", [0, 0, 0])

	# Calcul sur un RenderingDevice local (indépendant du rendu de la scène).
	t = Time.get_ticks_usec()
	var rd := RenderingServer.create_local_rendering_device()
	if rd == null:
		return _error("RenderingDevice local indisponible")
	var spirv := DECODE_SHADER.get_spirv()
	if not spirv.compile_error_compute.is_empty():
		rd.free()
		return _error("compilation du shader : %s" % spirv.compile_error_compute)
	var shader := rd.shader_create_from_spirv(spirv)
	var pipeline := rd.compute_pipeline_create(shader)

	var buffers: Array[RID] = []
	var uniforms: Array[RDUniform] = []
	var binding := 0
	for key in PIXEL_KEYS:
		var data: PackedByteArray = pixels.get(key, PackedByteArray([0, 0, 0, 0]))
		var buffer := rd.storage_buffer_create(data.size(), data)
		buffers.append(buffer)
		uniforms.append(_storage_uniform(binding, buffer))
		binding += 1
	pixels.clear()
	var codebook_bytes := codebooks.to_byte_array()
	var codebook_buffer := rd.storage_buffer_create(codebook_bytes.size(), codebook_bytes)
	buffers.append(codebook_buffer)
	uniforms.append(_storage_uniform(binding, codebook_buffer))
	binding += 1
	var points_size := count * FLOATS_PER_SPLAT * 4
	var points_buffer := rd.storage_buffer_create(points_size)
	buffers.append(points_buffer)
	uniforms.append(_storage_uniform(binding, points_buffer))
	binding += 1
	var xyz_size := count * 3 * 4
	var xyz_buffer := rd.storage_buffer_create(xyz_size)
	buffers.append(xyz_buffer)
	uniforms.append(_storage_uniform(binding, xyz_buffer))
	var uniform_set := rd.uniform_set_create(uniforms, shader, 0)

	var first := 0
	while first < count:
		var groups := mini(MAX_GROUPS, ceili(float(count - first) / WORKGROUP))
		var push := PackedFloat32Array([
			float(mins[0]), float(mins[1]), float(mins[2]), 0.0,
			float(maxs[0]), float(maxs[1]), float(maxs[2]), 0.0,
		]).to_byte_array()
		push.append_array(PackedInt32Array([count, shn_coeffs, centroid_width, first]).to_byte_array())
		var list := rd.compute_list_begin()
		rd.compute_list_bind_compute_pipeline(list, pipeline)
		rd.compute_list_bind_uniform_set(list, uniform_set, 0)
		rd.compute_list_set_push_constant(list, push, push.size())
		rd.compute_list_dispatch(list, groups, 1, 1)
		rd.compute_list_end()
		first += groups * WORKGROUP
	rd.submit()
	rd.sync()
	timings["gpu_ms"] = _ms_since(t)

	t = Time.get_ticks_usec()
	var points := rd.buffer_get_data(points_buffer)
	var xyz_bytes := rd.buffer_get_data(xyz_buffer)
	for rid in buffers:
		rd.free_rid(rid)
	rd.free_rid(pipeline)
	rd.free_rid(shader)
	rd.free()
	timings["readback_ms"] = _ms_since(t)
	if points.size() != points_size or xyz_bytes.size() != xyz_size:
		return _error("relecture GPU incomplète (%d / %d octets)" % [points.size(), points_size])

	t = Time.get_ticks_usec()
	var resource: Resource = GaussianResourceScript.new()
	resource.set("point_count", count)
	resource.set("point_data_byte", points)
	resource.set("xyz", _bytes_to_vector3_array(xyz_bytes, count))
	# Boîte englobante exacte : bornes quantifiées, ramenées en mètres
	# (la décompression logarithmique est croissante).
	var lo := Vector3(_unlog(float(mins[0])), _unlog(float(mins[1])), _unlog(float(mins[2])))
	var hi := Vector3(_unlog(float(maxs[0])), _unlog(float(maxs[1])), _unlog(float(maxs[2])))
	resource.set("aabb", AABB(lo, hi - lo))
	timings["pack_ms"] = _ms_since(t)

	return {
		"ok": true, "resource": resource, "count": count, "centre": Vector3.ZERO,
		"sh_bands": bands, "path_used": "gpu", "timings": timings,
	}


static func _storage_uniform(binding: int, buffer: RID) -> RDUniform:
	var uniform := RDUniform.new()
	uniform.uniform_type = RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER
	uniform.binding = binding
	uniform.add_id(buffer)
	return uniform


static func _copy_codebook(values: Array, dst: PackedFloat32Array, offset: int) -> void:
	for i in mini(values.size(), 256):
		dst[offset + i] = float(values[i])


## Octets bruts (3 flottants par point) vers PackedVector3Array, sans boucle
## GDScript : en-tête de sérialisation Variant + données, puis bytes_to_var().
static func _bytes_to_vector3_array(bytes: PackedByteArray, count: int) -> PackedVector3Array:
	var header := var_to_bytes(PackedVector3Array([Vector3.ZERO])).slice(0, 8)
	header.encode_u32(4, count)
	header.append_array(bytes)
	return bytes_to_var(header)


static func _unlog(value: float) -> float:
	return signf(value) * (exp(absf(value)) - 1.0)


# --- Voie de secours : décodeur et constructeur GDGS ------------------------------

static func _load_gdgs(path: String) -> Dictionary:
	var timings := {}
	var t := Time.get_ticks_usec()
	var decoded: Dictionary = GdgsSogDecoder.decode(path)
	if not bool(decoded.get("ok", false)):
		return _error("décodeur GDGS : %s" % str(decoded.get("message", "")))
	timings["decode_ms"] = _ms_since(t)
	t = Time.get_ticks_usec()
	var canonical: Dictionary = decoded["canonical"]
	var built: Dictionary = GdgsBuilder.build(canonical)
	if not bool(built.get("ok", false)):
		return _error("constructeur GDGS : %s" % str(built.get("message", "")))
	timings["build_ms"] = _ms_since(t)
	var resource: Resource = built["resource"]
	var count := int(resource.get("point_count"))
	# Barycentre retiré par le constructeur (xyz[i] = brut[i] - centre).
	var centre := Vector3.ZERO
	if count > 0:
		centre = (canonical["positions"] as PackedVector3Array)[0] - (resource.get("xyz") as PackedVector3Array)[0]
	# Copie flottante inutile au rendu (Compute et Raster lisent point_data_byte).
	resource.set("point_data_float", PackedFloat32Array())
	return {
		"ok": true, "resource": resource, "count": count, "centre": centre,
		"sh_bands": -1, "path_used": "gdgs", "timings": timings,
	}


static func _ms_since(t: int) -> float:
	return (Time.get_ticks_usec() - t) / 1000.0


static func _error(message: String) -> Dictionary:
	return {"ok": false, "message": message}
