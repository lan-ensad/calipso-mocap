extends RefCounted
class_name DecorConfig

## Decor settings, read at runtime from assets/decors/<id>.align.json
## (copy of assets/splats/<id>.align.json made by tools/sync_godot_assets.sh).
##
## `moteurs` section (Y up):
##   world = echelle × (R × raw + position), R = rotation_deg (Euler, degrees);
##   camera_auteur {position, cible, fov_vertical_deg}: aligned frame, before
##   scaling;
##   lumiere {elevation_deg, azimut_deg, force_ombre}: azimuth 0 = light
##   coming from +Z, 90 = coming from +X; optional: directe (linear RGB of the
##   direct source) and environnement (decor panorama, ambient light of the
##   mannequin), measured by tools/echelle/eclairage.py;
##   mannequin {position (world, [x, 0, z]), yaw_deg}: the mannequin faces +Z
##   at yaw 0.
## Any missing field takes a default value (see DEFAULT_*).

const DEFAULT_ROTATION_DEG := Vector3(0.0, 0.0, 180.0)
const DEFAULT_LIGHT_ELEVATION := 55.0
const DEFAULT_LIGHT_AZIMUTH := -40.0
const DEFAULT_SHADOW_STRENGTH := 0.7
const DEFAULT_FOV := 75.0

var id := ""
var label := ""
var title := ""
var author := ""
var license := ""
var source := ""
var splat_path := ""
var gaussian_count := 0

var rotation_deg := DEFAULT_ROTATION_DEG
var position := Vector3.ZERO
var scale := 1.0
var scale_note := ""

var author_position := Vector3(0.0, 1.6, 4.0)
var author_target := Vector3(0.0, 0.9, 0.0)
var author_fov := DEFAULT_FOV

var light_elevation := DEFAULT_LIGHT_ELEVATION
var light_azimuth := DEFAULT_LIGHT_AZIMUTH
var shadow_strength := DEFAULT_SHADOW_STRENGTH
## Measured direct source (linear RGB); negative = not measured, fixed lighting.
var direct_light := Vector3(-1.0, -1.0, -1.0)
## Decor panorama seen from the mannequin, or empty string.
var environment_path := ""
## Intensity represented by the white of this panorama.
var environment_gain := 1.0

var mannequin_position := Vector3.ZERO
var mannequin_yaw := 0.0

## Fields missing from the JSON (default value applied), for the log.
var defaulted: PackedStringArray = []


## Read the configuration of decor `decor_id` from `directory`.
## Returns null if the file is missing or unreadable.
static func from_file(directory: String, decor_id: String, display_label := "") -> DecorConfig:
	var path := directory.path_join(decor_id + ".align.json")
	if not FileAccess.file_exists(path):
		push_error("[decor] alignement introuvable : %s" % path)
		return null
	var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if typeof(data) != TYPE_DICTIONARY:
		push_error("[decor] JSON illisible : %s" % path)
		return null
	var config := DecorConfig.new()
	config.id = decor_id
	config.label = display_label if not display_label.is_empty() else decor_id
	config.splat_path = directory.path_join(decor_id + ".sog")
	config._parse(data, directory)
	return config


func _parse(data: Dictionary, directory: String) -> void:
	title = str(data.get("titre", id))
	author = str(data.get("auteur", ""))
	license = str(data.get("licence", ""))
	source = str(data.get("source", ""))
	gaussian_count = int(data.get("gaussiennes", 0))

	var engines: Dictionary = _dict(data, "moteurs")
	rotation_deg = _vec3(engines, "rotation_deg", DEFAULT_ROTATION_DEG, "moteurs.rotation_deg")
	position = _vec3(engines, "position", Vector3.ZERO, "moteurs.position")
	scale = _num(engines, "echelle", 1.0, "moteurs.echelle")
	if scale <= 0.0:
		scale = 1.0
	scale_note = str(engines.get("echelle_note", ""))

	var cam := _dict(engines, "camera_auteur")
	author_position = _vec3(cam, "position", author_position, "moteurs.camera_auteur.position")
	author_target = _vec3(cam, "cible", author_target, "moteurs.camera_auteur.cible")
	author_fov = _num(cam, "fov_vertical_deg", DEFAULT_FOV, "moteurs.camera_auteur.fov_vertical_deg")

	var light := _dict(engines, "lumiere")
	light_elevation = _num(light, "elevation_deg", DEFAULT_LIGHT_ELEVATION, "moteurs.lumiere.elevation_deg")
	light_azimuth = _num(light, "azimut_deg", DEFAULT_LIGHT_AZIMUTH, "moteurs.lumiere.azimut_deg")
	shadow_strength = clampf(_num(light, "force_ombre", DEFAULT_SHADOW_STRENGTH, "moteurs.lumiere.force_ombre"), 0.0, 1.0)

	if light.has("directe"):
		direct_light = _vec3(light, "directe", direct_light, "moteurs.lumiere.directe")
	if light.has("environnement"):
		environment_path = directory.path_join(str(light["environnement"]))
		environment_gain = _num(light, "environnement_gain", 1.0, "moteurs.lumiere.environnement_gain")

	var body := _dict(engines, "mannequin")
	# Keep y: local ground measured under the mannequin (a few cm), like the web version
	mannequin_position = _vec3(body, "position", Vector3.ZERO, "moteurs.mannequin.position")
	mannequin_yaw = _num(body, "yaw_deg", 0.0, "moteurs.mannequin.yaw_deg")


## Rotation raw -> aligned frame (R).
## Decor file for a quality level: decimated copy <dir>/<folder>/<id>.sog
## (tools/sync_godot_assets.sh, same frame as the original), or the original
## when `folder` is empty or when the decor has no copy (already under the
## level's count).
func get_splat_path(folder: String) -> String:
	return get_level_path(folder) if has_level(folder) else splat_path


func get_level_path(folder: String) -> String:
	return splat_path.get_base_dir().path_join(folder).path_join(id + ".sog")


## True if a decimated copy exists for this level folder.
func has_level(folder: String) -> bool:
	return not folder.is_empty() and FileAccess.file_exists(get_level_path(folder))


## True if the original decor is bundled (absent from the light builds, which
## keep only the decimated copies, except for decors without copies).
func has_original() -> bool:
	return FileAccess.file_exists(splat_path)


func get_basis() -> Basis:
	return Basis.from_euler(Vector3(
		deg_to_rad(rotation_deg.x), deg_to_rad(rotation_deg.y), deg_to_rad(rotation_deg.z)))


## Local transform of the splat node under a parent scaled by `scale`:
## origin = position + R·centre, with `centre` the offset removed from the
## positions by the loader (zero on the GPU path, barycenter on the GDGS path).
func get_splat_transform(centre: Vector3) -> Transform3D:
	var basis := get_basis()
	return Transform3D(basis, position + basis * centre)


func has_measured_light() -> bool:
	return direct_light.x >= 0.0


## Author camera pose in world coordinates (after scaling).
func get_author_position_world() -> Vector3:
	return author_position * scale


func get_author_target_world() -> Vector3:
	return author_target * scale


## Direction toward the light (unit vector, from the ground to the source).
func get_light_direction() -> Vector3:
	var el := deg_to_rad(light_elevation)
	var az := deg_to_rad(light_azimuth)
	return Vector3(sin(az) * cos(el), sin(el), cos(az) * cos(el))


## Credit of the active decor (one line).
func get_credit() -> String:
	var parts: PackedStringArray = [title]
	if not author.is_empty():
		parts.append(author)
	var text := " — ".join(parts)
	if not license.is_empty():
		text += ", " + license
	return text


func _dict(parent: Dictionary, key: String) -> Dictionary:
	var value: Variant = parent.get(key, {})
	return value if typeof(value) == TYPE_DICTIONARY else {}


func _num(parent: Dictionary, key: String, default: float, full_key: String) -> float:
	var value: Variant = parent.get(key, null)
	if typeof(value) == TYPE_INT or typeof(value) == TYPE_FLOAT:
		return float(value)
	defaulted.append(full_key)
	return default


func _vec3(parent: Dictionary, key: String, default: Vector3, full_key: String) -> Vector3:
	var value: Variant = parent.get(key, null)
	if typeof(value) == TYPE_ARRAY and (value as Array).size() >= 3:
		return Vector3(float(value[0]), float(value[1]), float(value[2]))
	defaulted.append(full_key)
	return default
