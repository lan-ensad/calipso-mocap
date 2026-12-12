extends RefCounted
class_name DecorConfig

## Réglages d'un décor, lus à l'exécution dans assets/decors/<id>.align.json
## (copie de assets/splats/<id>.align.json par tools/sync_godot_assets.sh).
##
## Section `moteurs` (Y vers le haut) :
##   monde = echelle × (R × brut + position), R = rotation_deg (Euler, degrés) ;
##   camera_auteur {position, cible, fov_vertical_deg} : repère aligné, avant
##   mise à l'échelle ;
##   lumiere {elevation_deg, azimut_deg, force_ombre} : azimut 0 = lumière
##   venant de +Z, 90 = venant de +X ;
##   mannequin {position (monde, [x, 0, z]), yaw_deg} : le mannequin regarde +Z
##   à yaw 0.
## Tout champ absent prend une valeur par défaut (voir DEFAULT_*).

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

var mannequin_position := Vector3.ZERO
var mannequin_yaw := 0.0

## Champs absents du JSON (valeur par défaut appliquée), pour le journal.
var defaulted: PackedStringArray = []


## Lire la configuration du décor `decor_id` dans `directory`.
## Renvoie null si le fichier est absent ou illisible.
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
	config._parse(data)
	return config


func _parse(data: Dictionary) -> void:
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

	var body := _dict(engines, "mannequin")
	# Garder y : sol local mesuré sous le mannequin (quelques cm), comme la version web
	mannequin_position = _vec3(body, "position", Vector3.ZERO, "moteurs.mannequin.position")
	mannequin_yaw = _num(body, "yaw_deg", 0.0, "moteurs.mannequin.yaw_deg")


## Rotation brut -> repère aligné (R).
func get_basis() -> Basis:
	return Basis.from_euler(Vector3(
		deg_to_rad(rotation_deg.x), deg_to_rad(rotation_deg.y), deg_to_rad(rotation_deg.z)))


## Transformation locale du nœud splat sous un parent mis à l'échelle `scale` :
## origine = position + R·centre, avec `centre` le décalage retiré des
## positions par le chargeur (zéro en voie GPU, barycentre en voie GDGS).
func get_splat_transform(centre: Vector3) -> Transform3D:
	var basis := get_basis()
	return Transform3D(basis, position + basis * centre)


## Pose de la caméra auteur en coordonnées monde (après mise à l'échelle).
func get_author_position_world() -> Vector3:
	return author_position * scale


func get_author_target_world() -> Vector3:
	return author_target * scale


## Direction vers la lumière (vecteur unitaire, du sol vers la source).
func get_light_direction() -> Vector3:
	var el := deg_to_rad(light_elevation)
	var az := deg_to_rad(light_azimuth)
	return Vector3(sin(az) * cos(el), sin(el), cos(az) * cos(el))


## Crédit du décor actif (une ligne).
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
