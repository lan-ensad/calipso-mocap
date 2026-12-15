extends Node
class_name Instrumentation

## Reusable instrumentation: performance measurement, screenshot and
## parsing of the arguments passed after `--` on the command line.
##
## Recognized arguments (after `--`):
##   --shot=<path.png>     capture the viewport then quit;
##   --shot-frames=<n>     number of frames to wait before the capture (120);
##   --quit-after=<s>      quit after <s> seconds (performance measurements);
##   --<key>=<value>       free option, read by get_option();
##   --<flag>              boolean option, read by has_flag().
##
## Waiting for a ready state: while hold() is active (decor loading),
## no capture and no scheduled quit; the counters (frames before capture, delay
## before quit, measurement window) restart from zero at release().
##
## Every `perf_interval` seconds, one line is written to stdout:
##   [perf] fps=<n> ms_max=<ms> backend=<name> renderer=<rendering_method>
##          vram_mb=<MB> ram_mb=<MB> <context>
## (durations measured on the wall clock; vram = memory tracked by the
## RenderingDevice, staging buffers included; ram = see get_ram_mb();
## context: free text, see `context`).

const SELECTOR_PATH := "res://addons/gdgs/runtime/render/backend/gaussian_backend_selector.gd"
const DEFAULT_SHOT_FRAMES := 120

## Output period of the [perf] line, in seconds.
@export var perf_interval := 2.0

## Text appended to each [perf] line (decor, take...).
var context := ""

var _options: Dictionary = {}
var _perf_frames := 0
var _perf_time := 0.0
var _frame_count := 0
var _shot_path := ""
var _shot_frames := DEFAULT_SHOT_FRAMES
var _shot_pending := false
var _elapsed := 0.0
var _quit_after := 0.0
var _held := false
var _last_tick := 0
var _perf_max := 0.0


func _init() -> void:
	# Read the arguments as early as possible, before the _ready() of sibling nodes.
	_parse_arguments(OS.get_cmdline_user_args())


func _ready() -> void:
	# Keep measuring even if the tree is paused.
	process_mode = Node.PROCESS_MODE_ALWAYS
	_shot_path = str(get_option("shot", ""))
	_shot_frames = maxi(1, int(get_option("shot-frames", DEFAULT_SHOT_FRAMES)))
	_shot_pending = not _shot_path.is_empty()
	_quit_after = float(get_option("quit-after", 0.0))
	if _shot_pending or _quit_after > 0.0:
		# Reproducible measurement: ignore the real mouse and keyboard while waiting.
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
	# Frame duration on the wall clock (Godot's delta is capped).
	var now := Time.get_ticks_usec()
	var dt := delta if _last_tick == 0 else (now - _last_tick) / 1000000.0
	_last_tick = now
	_perf_frames += 1
	_perf_time += dt
	_perf_max = maxf(_perf_max, dt)
	if _perf_time >= perf_interval:
		var fps := float(_perf_frames) / _perf_time
		print("[perf] fps=%d ms_max=%.1f backend=%s renderer=%s vram_mb=%.0f ram_mb=%.0f%s%s" % [
			roundi(fps), _perf_max * 1000.0, get_backend_name(), get_renderer_name(),
			Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0,
			get_ram_mb(),
			" " if not context.is_empty() else "", context,
		])
		_perf_frames = 0
		_perf_time = 0.0
		_perf_max = 0.0
	if _held:
		return
	_frame_count += 1
	_elapsed += dt
	if _shot_pending and _frame_count >= _shot_frames:
		_shot_pending = false
		_capture_and_quit()
	elif _quit_after > 0.0 and _elapsed >= _quit_after and not _shot_pending:
		print("[info] arrêt après %.1f s (%d images)" % [_elapsed, _frame_count])
		get_tree().quit()


## Suspend capture and scheduled quit (loading in progress).
func hold() -> void:
	_held = true


## Resume: capture, quit and measurement counters reset to zero.
func release() -> void:
	_held = false
	_frame_count = 0
	_elapsed = 0.0
	_perf_frames = 0
	_perf_time = 0.0
	_perf_max = 0.0


## Value of a `--key=value` option, or `default` if absent.
func get_option(key: String, default: Variant = null) -> Variant:
	return _options.get(key, default)


## Presence of an option, with or without a value.
func has_flag(key: String) -> bool:
	return _options.has(key)


## RAM in MB: static engine memory (debug builds), otherwise
## (release export, where it is not tracked) resident memory read from /proc.
func get_ram_mb() -> float:
	var static_mb := OS.get_static_memory_usage() / 1048576.0
	if static_mb > 0.0:
		return static_mb
	# File reported as zero-sized by the system: streamed read, not get_file_as_string().
	var file := FileAccess.open("/proc/self/status", FileAccess.READ)
	if file == null:
		return 0.0
	var status := file.get_buffer(16384).get_string_from_utf8()
	for line in status.split("\n"):
		if line.begins_with("VmRSS:"):
			return float(line.split(":")[1].strip_edges().split(" ")[0]) / 1024.0
	return 0.0


## Name of the effective renderer (forward_plus, mobile, gl_compatibility).
func get_renderer_name() -> String:
	return RenderingServer.get_current_rendering_method()


## Name of the active GDGS backend (Compute, Raster) or "none".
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
	# Wait for the current frame to finish rendering before reading the viewport.
	await RenderingServer.frame_post_draw
	var image := get_viewport().get_texture().get_image()
	var path := _shot_path
	if path.is_relative_path() and not path.begins_with("res://") and not path.begins_with("user://"):
		path = OS.get_environment("PWD").path_join(path)
	DirAccess.make_dir_recursive_absolute(path.get_base_dir())
	var err := image.save_png(path)
	if err == OK and get_viewport().use_xr:
		# Headset: the viewport texture is the first view (left eye); the second
		# one is written next to it, <name>_droite.png.
		var right := RenderingServer.texture_2d_layer_get(get_viewport().get_texture().get_rid(), 1)
		if right != null:
			right.save_png(path.get_basename() + "_droite.png")
	if err == OK:
		print("[shot] %s (%dx%d, image %d)" % [path, image.get_width(), image.get_height(), _frame_count])
	else:
		push_error("[shot] échec de l'écriture de %s (code %d)" % [path, err])
	get_tree().quit(0 if err == OK else 1)
