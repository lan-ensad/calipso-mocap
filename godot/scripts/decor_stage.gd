extends Node3D
class_name DecorStage

## Active gaussian splatting decor: asynchronous loading of a .sog (SogLoader,
## on a WorkerThreadPool thread), then a GaussianSplatNode placed according to the
## alignment JSON.
##
## This node carries the common decor scale (`echelle`); the child splat node
## carries the rotation R and the origin position + R·centre.
##
## Steps of a decor change:
##   1. release of the previous splat node (GDGS empties its buffers);
##   2. decoding of the .sog on a secondary thread (interface still animated);
##   3. attachment of the splat node; GDGS registers it on the next frame, creates its
##      GPU buffers and uploads the data (main thread blocked ≈ 2 to 4 s
##      for 5 M gaussians, addon code);
##   4. decor_ready signal three frames after attachment, once the upload is done.
## Only one decor in memory at a time. The file depends on the quality level
## (quality_folder, see Quality and DecorConfig.get_splat_path): changing the
## level reloads the displayed decor from the matching file.

signal decor_loading(config: DecorConfig)
signal decor_ready(config: DecorConfig, info: Dictionary)
signal decor_failed(config: DecorConfig, message: String)

## Frames to wait after attachment before declaring the decor ready.
const SETTLE_FRAMES := 3

## Disable the GPU path (test of the GDGS fallback decoder).
@export var allow_gpu_decode := true

var current: DecorConfig
var current_info: Dictionary = {}
## File of the displayed decor.
var current_path := ""
## Folder of the decimated copies of the quality level ("" = original decors).
var quality_folder := ""

var _splat: Node3D
var _task_id := -1
var _task_result: Dictionary = {}
var _loading_config: DecorConfig
var _loading_path := ""
var _pending_config: DecorConfig
var _settling: DecorConfig
var _settle_frames := 0
var _attach_tick := 0


## True from the start of loading until the decor_ready signal.
func is_loading() -> bool:
	return _task_id >= 0 or _settling != null


## Request the display of a decor. During a load, the last request
## is stored and served at the end of the current load.
func request(config: DecorConfig) -> void:
	if config == null:
		return
	if is_loading():
		_pending_config = config
		return
	if current != null and current.id == config.id and current_path == _path_for(config) and _splat != null:
		return
	_start(config)


## Change the quality level; the displayed (or requested) decor is reloaded
## from the file of the new level if it differs.
func set_quality_folder(folder: String) -> void:
	if folder == quality_folder:
		return
	quality_folder = folder
	var shown := _pending_config
	for candidate in [_loading_config, _settling, current]:
		if shown == null:
			shown = candidate
	if shown != null:
		request(shown)


func _path_for(config: DecorConfig) -> String:
	return config.get_splat_path(quality_folder)


func _start(config: DecorConfig) -> void:
	_free_splat()
	current = null
	current_info = {}
	current_path = ""
	var path := _path_for(config)
	_loading_config = config
	_loading_path = path
	decor_loading.emit(config)
	print("[decor] chargement de %s (%s)" % [config.id, path])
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
	var path := _loading_path
	var result := _task_result
	_loading_config = null
	_loading_path = ""
	_task_result = {}

	if _take_pending(config, path):
		result.clear()
		return
	if not bool(result.get("ok", false)):
		var message := str(result.get("message", "erreur inconnue"))
		push_error("[decor] échec du chargement de %s : %s" % [config.id, message])
		decor_failed.emit(config, message)
		return
	_attach(config, result, path)


## Serve a request received while `loaded` was loading from `loaded_path`
## (another decor, or the same one at another quality level).
func _take_pending(loaded: DecorConfig, loaded_path: String) -> bool:
	var next := _pending_config
	_pending_config = null
	if next == null or (next.id == loaded.id and _path_for(next) == loaded_path):
		return false
	_start(next)
	return true


func _attach(config: DecorConfig, result: Dictionary, path: String) -> void:
	var t0 := Time.get_ticks_usec()
	scale = Vector3.ONE * config.scale
	var splat := GaussianSplatNode.new()
	splat.name = "Splat"
	var centre: Vector3 = result["centre"]
	# Transform set before entering the tree: non-identity basis,
	# so GDGS does not apply its own orientation correction.
	splat.transform = config.get_splat_transform(centre)
	splat.gaussian = result["resource"]
	add_child(splat)
	_splat = splat

	var timings: Dictionary = result.get("timings", {})
	timings["attach_ms"] = (Time.get_ticks_usec() - t0) / 1000.0
	current = config
	current_path = path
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
	# GDGS registration (deferred), buffer creation and first upload.
	timings["upload_ms"] = (Time.get_ticks_usec() - _attach_tick) / 1000.0
	var parts: PackedStringArray = []
	for key in timings:
		parts.append("%s=%.0f" % [key, float(timings[key])])
	print("[decor] %s prêt : %d gaussiennes, voie=%s, bandes SH=%d, centre=%s, échelle=%.3f ; %s" % [
		config.id, current_info["count"], current_info["path_used"], current_info["sh_bands"],
		str(current_info["centre"]), config.scale, " ".join(parts)])
	if not config.defaulted.is_empty():
		print("[decor] %s : valeurs par défaut pour %s" % [config.id, ", ".join(config.defaulted)])
	if _take_pending(config, current_path):
		return
	decor_ready.emit(config, current_info)


func _free_splat() -> void:
	if _splat == null:
		return
	# Immediate release: the GDGS unregistration empties its merged buffer
	# before the next decor is allocated.
	remove_child(_splat)
	_splat.free()
	_splat = null


func _exit_tree() -> void:
	if _task_id >= 0:
		WorkerThreadPool.wait_for_task_completion(_task_id)
		_task_id = -1
