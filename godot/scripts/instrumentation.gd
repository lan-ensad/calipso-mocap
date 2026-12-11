extends Node
class_name Instrumentation

## Instrumentation réutilisable : mesure de performance, capture d'écran et
## lecture des arguments passés après `--` sur la ligne de commande.
##
## Arguments reconnus (après `--`) :
##   --shot=<chemin.png>   capturer le viewport puis quitter ;
##   --shot-frames=<n>     nombre d'images à attendre avant la capture (120) ;
##   --quit-after=<s>      quitter après <s> secondes (mesures de performance) ;
##   --<clé>=<valeur>      option libre, lue par get_option() ;
##   --<drapeau>           option booléenne, lue par has_flag().
##
## Toutes les `perf_interval` secondes, une ligne est écrite sur stdout :
##   [perf] fps=<n> backend=<nom> renderer=<rendering_method>

const SELECTOR_PATH := "res://addons/gdgs/runtime/render/backend/gaussian_backend_selector.gd"
const DEFAULT_SHOT_FRAMES := 120

## Période d'affichage de la ligne [perf], en secondes.
@export var perf_interval := 2.0

var _options: Dictionary = {}
var _perf_frames := 0
var _perf_time := 0.0
var _frame_count := 0
var _shot_path := ""
var _shot_frames := DEFAULT_SHOT_FRAMES
var _shot_pending := false
var _elapsed := 0.0
var _quit_after := 0.0


func _init() -> void:
	# Lire les arguments au plus tôt, avant les _ready() des nœuds frères.
	_parse_arguments(OS.get_cmdline_user_args())


func _ready() -> void:
	# Continuer à mesurer même si l'arbre est mis en pause.
	process_mode = Node.PROCESS_MODE_ALWAYS
	_shot_path = str(get_option("shot", ""))
	_shot_frames = maxi(1, int(get_option("shot-frames", DEFAULT_SHOT_FRAMES)))
	_shot_pending = not _shot_path.is_empty()
	_quit_after = float(get_option("quit-after", 0.0))
	if _shot_pending or _quit_after > 0.0:
		# Mesure reproductible : ignorer souris et clavier réels pendant l'attente.
		get_viewport().gui_disable_input = true
		get_viewport().set_disable_input(true)
	print("[info] renderer=%s driver=%s adapter=%s window=%s args=%s" % [
		get_renderer_name(),
		RenderingServer.get_current_rendering_driver_name(),
		RenderingServer.get_video_adapter_name(),
		str(DisplayServer.window_get_size()),
		str(OS.get_cmdline_user_args()),
	])


func _process(delta: float) -> void:
	_frame_count += 1
	_perf_frames += 1
	_perf_time += delta
	if _perf_time >= perf_interval:
		var fps := float(_perf_frames) / _perf_time
		print("[perf] fps=%d backend=%s renderer=%s" % [
			roundi(fps), get_backend_name(), get_renderer_name()
		])
		_perf_frames = 0
		_perf_time = 0.0
	_elapsed += delta
	if _shot_pending and _frame_count >= _shot_frames:
		_shot_pending = false
		_capture_and_quit()
	elif _quit_after > 0.0 and _elapsed >= _quit_after and not _shot_pending:
		print("[info] arrêt après %.1f s (%d images)" % [_elapsed, _frame_count])
		get_tree().quit()


## Valeur d'une option `--clé=valeur`, ou `default` si absente.
func get_option(key: String, default: Variant = null) -> Variant:
	return _options.get(key, default)


## Présence d'une option, avec ou sans valeur.
func has_flag(key: String) -> bool:
	return _options.has(key)


## Nom du renderer effectif (forward_plus, mobile, gl_compatibility).
func get_renderer_name() -> String:
	return RenderingServer.get_current_rendering_method()


## Nom du backend GDGS actif (Compute, Raster) ou « none ».
func get_backend_name() -> String:
	if not ResourceLoader.exists(SELECTOR_PATH, "Script"):
		return "none"
	var selector: Variant = load(SELECTOR_PATH)
	if selector == null:
		return "none"
	var backend: Variant = selector.get_backend(self)
	if backend == null:
		return "none"
	return str(backend.get_display_name())


func _parse_arguments(args: PackedStringArray) -> void:
	for arg in args:
		if not arg.begins_with("--"):
			continue
		var body := arg.substr(2)
		var eq := body.find("=")
		if eq < 0:
			_options[body] = true
		else:
			_options[body.substr(0, eq)] = body.substr(eq + 1)


func _capture_and_quit() -> void:
	# Attendre la fin du rendu de l'image courante avant de lire le viewport.
	await RenderingServer.frame_post_draw
	var image := get_viewport().get_texture().get_image()
	var path := _shot_path
	if path.is_relative_path() and not path.begins_with("res://") and not path.begins_with("user://"):
		path = OS.get_environment("PWD").path_join(path)
	DirAccess.make_dir_recursive_absolute(path.get_base_dir())
	var err := image.save_png(path)
	if err == OK:
		print("[shot] %s (%dx%d, image %d)" % [path, image.get_width(), image.get_height(), _frame_count])
	else:
		push_error("[shot] échec de l'écriture de %s (code %d)" % [path, err])
	get_tree().quit(0 if err == OK else 1)
