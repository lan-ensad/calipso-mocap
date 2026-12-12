extends Node3D
class_name DecorStage

## Décor gaussian splatting actif : chargement asynchrone d'un .sog (SogLoader,
## sur un fil du WorkerThreadPool), puis nœud GaussianSplatNode placé selon le
## JSON d'alignement.
##
## Ce nœud porte l'échelle commune du décor (`echelle`) ; le nœud splat enfant
## porte la rotation R et l'origine position + R·centre.
##
## Étapes d'un changement de décor :
##   1. libération de l'ancien nœud splat (GDGS vide ses tampons) ;
##   2. décodage du .sog sur un fil secondaire (interface toujours animée) ;
##   3. attache du nœud splat ; GDGS l'enregistre à l'image suivante, crée ses
##      tampons GPU et y envoie les données (fil principal bloqué ≈ 2 à 4 s
##      pour 5 M de gaussiennes, code de l'addon) ;
##   4. signal decor_ready trois images après l'attache, une fois l'envoi fait.
## Un seul décor en mémoire à la fois.

signal decor_loading(config: DecorConfig)
signal decor_ready(config: DecorConfig, info: Dictionary)
signal decor_failed(config: DecorConfig, message: String)

## Images à attendre après l'attache avant de déclarer le décor prêt.
const SETTLE_FRAMES := 3

## Désactiver la voie GPU (test du décodeur GDGS de secours).
@export var allow_gpu_decode := true

var current: DecorConfig
var current_info: Dictionary = {}

var _splat: Node3D
var _task_id := -1
var _task_result: Dictionary = {}
var _loading_config: DecorConfig
var _pending_config: DecorConfig
var _settling: DecorConfig
var _settle_frames := 0
var _attach_tick := 0


## Vrai du début du chargement jusqu'au signal decor_ready.
func is_loading() -> bool:
	return _task_id >= 0 or _settling != null


## Demander l'affichage d'un décor. Pendant un chargement, la dernière demande
## est mémorisée et servie à la fin du chargement en cours.
func request(config: DecorConfig) -> void:
	if config == null:
		return
	if is_loading():
		_pending_config = config
		return
	if current != null and current.id == config.id and _splat != null:
		return
	_start(config)


func _start(config: DecorConfig) -> void:
	_free_splat()
	current = null
	current_info = {}
	_loading_config = config
	decor_loading.emit(config)
	print("[decor] chargement de %s (%s)" % [config.id, config.splat_path])
	var path := config.splat_path
	var allow_gpu := allow_gpu_decode
	_task_result = {}
	var result := _task_result
	_task_id = WorkerThreadPool.add_task(func() -> void:
		result.merge(SogLoader.load_sog(path, allow_gpu)), true, "sog_load")


func _process(_delta: float) -> void:
	if _settling != null:
		_settle_frames += 1
		if _settle_frames >= SETTLE_FRAMES:
			_finish_settling()
		return
	if _task_id < 0 or not WorkerThreadPool.is_task_completed(_task_id):
		return
	WorkerThreadPool.wait_for_task_completion(_task_id)
	_task_id = -1
	var config := _loading_config
	var result := _task_result
	_loading_config = null
	_task_result = {}

	if _take_pending(config):
		result.clear()
		return
	if not bool(result.get("ok", false)):
		var message := str(result.get("message", "erreur inconnue"))
		push_error("[decor] échec du chargement de %s : %s" % [config.id, message])
		decor_failed.emit(config, message)
		return
	_attach(config, result)


## Servir une demande arrivée pendant le chargement de `loaded` (autre décor).
func _take_pending(loaded: DecorConfig) -> bool:
	var next := _pending_config
	_pending_config = null
	if next == null or next.id == loaded.id:
		return false
	_start(next)
	return true


func _attach(config: DecorConfig, result: Dictionary) -> void:
	var t0 := Time.get_ticks_usec()
	scale = Vector3.ONE * config.scale
	var splat := GaussianSplatNode.new()
	splat.name = "Splat"
	var centre: Vector3 = result["centre"]
	# Transformation posée avant l'entrée dans l'arbre : base non identité,
	# GDGS n'applique donc pas sa propre correction d'orientation.
	splat.transform = config.get_splat_transform(centre)
	splat.gaussian = result["resource"]
	add_child(splat)
	_splat = splat

	var timings: Dictionary = result.get("timings", {})
	timings["attach_ms"] = (Time.get_ticks_usec() - t0) / 1000.0
	current = config
	current_info = {
		"count": int(result.get("count", 0)),
		"centre": centre,
		"sh_bands": int(result.get("sh_bands", -1)),
		"path_used": str(result.get("path_used", "")),
		"timings": timings,
	}
	_settling = config
	_settle_frames = 0
	_attach_tick = Time.get_ticks_usec()


func _finish_settling() -> void:
	var config := _settling
	_settling = null
	var timings: Dictionary = current_info["timings"]
	# Enregistrement GDGS (différé), création des tampons et premier envoi.
	timings["upload_ms"] = (Time.get_ticks_usec() - _attach_tick) / 1000.0
	var parts: PackedStringArray = []
	for key in timings:
		parts.append("%s=%.0f" % [key, float(timings[key])])
	print("[decor] %s prêt : %d gaussiennes, voie=%s, bandes SH=%d, centre=%s, échelle=%.3f ; %s" % [
		config.id, current_info["count"], current_info["path_used"], current_info["sh_bands"],
		str(current_info["centre"]), config.scale, " ".join(parts)])
	if not config.defaulted.is_empty():
		print("[decor] %s : valeurs par défaut pour %s" % [config.id, ", ".join(config.defaulted)])
	if _take_pending(config):
		return
	decor_ready.emit(config, current_info)


func _free_splat() -> void:
	if _splat == null:
		return
	# Libération immédiate : le désenregistrement GDGS vide son tampon fusionné
	# avant l'allocation du décor suivant.
	remove_child(_splat)
	_splat.free()
	_splat = null


func _exit_tree() -> void:
	if _task_id >= 0:
		WorkerThreadPool.wait_for_task_completion(_task_id)
		_task_id = -1
