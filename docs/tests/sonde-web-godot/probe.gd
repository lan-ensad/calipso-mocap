extends Node3D

## Scène sonde pour l'export web de GDGS : décor splat, caméra en orbite lente
## (relance du tri à chaque image), Label FPS et lignes « [perf] » dans la
## console toutes les `period` secondes.
##
## Paramètres : requête d'URL sur le web (index.html?src=...&orbit=...), sinon
## arguments utilisateur en bureau (godot --path . -- src=... orbit=...).
##   src=<chemin>       GaussianResource à charger (.sog importé ou .res) ;
##   src=raw:<chemin>   .sog brut décodé à l'exécution (décodeur + builder GDGS) ;
##   src=blob:<chemin>  blob Zstd produit par make_variants.gd (decompress + bytes_to_var) ;
##   orbit=<deg/s>      vitesse d'orbite (défaut 6 : un tour par minute) ;
##   period=<s>         période des mesures (défaut 2) ;
##   lean=0|1           libérer point_data_float, inutile au backend Raster (défaut 1) ;
##   bench=0|1          chronométrer un tri complet sur le fil principal (défaut 1) ;
##   quit=<s>           quitter après ce délai (mesures automatisées en bureau) ;
##   shot=<fichier.png> capture du viewport au moment de quitter (bureau).

const SogDecoder := preload("res://addons/gdgs/importers/decoders/sog_decoder.gd")
const Builder := preload("res://addons/gdgs/importers/builders/gaussian_resource_builder.gd")
const Selector := preload("res://addons/gdgs/runtime/render/backend/gaussian_backend_selector.gd")
const Sorter := preload("res://addons/gdgs/runtime/render/raster/raster_sorter.gd")
const GaussianResourceScript := preload("res://addons/gdgs/runtime/resources/gaussian_resource.gd")

# Sources essayées dans l'ordre quand `src` est absent : la première présente
# dans l'export gagne (chaque préréglage d'export n'en embarque qu'une).
const DEFAULT_SOURCES := [
	"res://assets/decors/small-garden.sog",
	"res://probe_data/small-garden.lean.res",
	"res://probe_data/small-garden-h0.lean.res",
	"res://probe_data/small-garden-300k.lean.res",
	"blob:res://probe_data/small-garden.blob",
	"raw:res://probe_data/small-garden.sog",
	"raw:res://probe_data/small-garden-h0.sog",
	"raw:res://probe_data/small-garden-300k.sog",
]

# Repère aligné (sol à y = 0) : rotation de 180° autour de Z, puis translation.
const SPLAT_ORIGIN := Vector3(1.1761, -6.0622, 1.1628)
# Caméra de référence.
const CAM_POS := Vector3(3.998, 2.509, 3.741)
const CAM_TARGET := Vector3(0.955, 1.243, 0.502)
const CAM_FOV := 75.0

var _params := {}
var _camera: Camera3D
var _splat: Node3D
var _label: Label
var _vr_button: Button
var _xr_origin: XROrigin3D
var _xr_camera: XRCamera3D
var _webxr: Object = null
var _in_xr := false

var _orbit_speed := deg_to_rad(6.0)
var _orbit_angle := 0.0
var _orbit_radius := 0.0
var _orbit_height := 0.0

var _period := 2.0
var _win_time := 0.0
var _win_frames := 0
var _win_max := 0.0
var _win_sorts := 0
var _last_front := -1
var _first_sorted := false
var _bench_done := false
var _bench_at := -1.0
var _backend: RefCounted = null
var _source := ""
var _splat_count := 0
var _timings := ""
var _status := "chargement..."
var _quit_at := -1.0
var _elapsed := 0.0
var _last_tick := 0


func _ready() -> void:
	_parse_params()
	_orbit_speed = deg_to_rad(float(_params.get("orbit", "6")))
	_period = maxf(0.25, float(_params.get("period", "2")))
	if _params.has("quit"):
		_quit_at = float(_params["quit"])
	print("[probe] start t_ms=%d params=%s" % [Time.get_ticks_msec(), str(_params)])
	print("[probe] renderer=%s driver=%s adapter=%s threads=%s" % [
		RenderingServer.get_current_rendering_method(),
		RenderingServer.get_current_rendering_driver_name(),
		RenderingServer.get_video_adapter_name(),
		OS.has_feature("threads"),
	])
	_build_camera()
	_build_ui()
	if OS.has_feature("web"):
		_probe_webxr()

	# Afficher une image « chargement » avant le décodage bloquant.
	await get_tree().process_frame
	await get_tree().process_frame

	_source = _pick_source()
	if _source.is_empty():
		_status = "aucune source splat trouvée"
		push_error("[probe] aucune source splat trouvée")
		return
	var gaussian := _load_gaussian(_source)
	if gaussian == null:
		_status = "échec du chargement : " + _source
		return
	_splat_count = int(gaussian.get("point_count"))

	var t0 := Time.get_ticks_usec()
	_splat = GaussianSplatNode.new()
	_splat.name = "Decor"
	# Basis non identité : GDGS ne réapplique pas sa correction d'orientation.
	_splat.transform = Transform3D(Basis(Vector3.BACK, PI), SPLAT_ORIGIN)
	_splat.set("gaussian", gaussian)
	add_child(_splat)
	# L'enregistrement auprès du backend (textures de données) est différé :
	# attendre deux images pour le chronométrer.
	await get_tree().process_frame
	await get_tree().process_frame
	var setup_ms := (Time.get_ticks_usec() - t0) / 1000.0
	_backend = Selector.get_backend(self)
	var backend_name: String = _backend.get_display_name() if _backend != null else "aucun"
	_timings += " setup=%.0fms" % setup_ms
	print("[perf] setup_ms=%.0f backend=%s t_ms=%d" % [setup_ms, backend_name, Time.get_ticks_msec()])
	_status = ""


func _parse_params() -> void:
	var pairs: PackedStringArray = []
	if OS.has_feature("web"):
		var search = JavaScriptBridge.eval("window.location.search", true)
		if typeof(search) == TYPE_STRING and String(search).length() > 1:
			pairs = String(search).substr(1).split("&", false)
	else:
		pairs = OS.get_cmdline_user_args()
	for pair in pairs:
		var kv := pair.split("=", true, 1)
		var key := kv[0].lstrip("-").uri_decode()
		_params[key] = kv[1].uri_decode() if kv.size() > 1 else "1"


func _pick_source() -> String:
	if _params.has("src"):
		return String(_params["src"])
	for candidate in DEFAULT_SOURCES:
		var colon: int = String(candidate).find(":")
		if candidate.begins_with("raw:") or candidate.begins_with("blob:"):
			if FileAccess.file_exists(candidate.substr(colon + 1)):
				return candidate
		elif ResourceLoader.exists(candidate):
			return candidate
	return ""


func _load_gaussian(src: String) -> Resource:
	var t0 := Time.get_ticks_usec()
	var res: Resource = null
	if src.begins_with("raw:"):
		var path := src.substr(4)
		var decoded: Dictionary = SogDecoder.decode(path)
		var t1 := Time.get_ticks_usec()
		if not bool(decoded.get("ok", false)):
			push_error("[probe] décodage SOG impossible : %s" % str(decoded.get("message", "")))
			return null
		var built: Dictionary = Builder.build(decoded["canonical"])
		var t2 := Time.get_ticks_usec()
		if not bool(built.get("ok", false)):
			push_error("[probe] construction impossible : %s" % str(built.get("message", "")))
			return null
		res = built["resource"]
		var decode_ms := (t1 - t0) / 1000.0
		var build_ms := (t2 - t1) / 1000.0
		_timings = "decode=%.0fms build=%.0fms" % [decode_ms, build_ms]
		print("[perf] source=%s decode_ms=%.0f build_ms=%.0f t_ms=%d" % [src, decode_ms, build_ms, Time.get_ticks_msec()])
	elif src.begins_with("blob:"):
		res = _load_blob(src.substr(5))
		if res == null:
			return null
	else:
		res = ResourceLoader.load(src)
		var load_ms := (Time.get_ticks_usec() - t0) / 1000.0
		_timings = "load=%.0fms" % load_ms
		print("[perf] source=%s load_ms=%.0f t_ms=%d" % [src, load_ms, Time.get_ticks_msec()])
	if res != null and _params.get("lean", "1") != "0":
		# Le backend Raster lit seulement point_data_byte et xyz.
		res.set("point_data_float", PackedFloat32Array())
	return res


## Charger un blob « GSB1 » : lecture, décompression Zstd et désérialisation,
## sans boucle par splat (tout en C++).
func _load_blob(path: String) -> Resource:
	var t0 := Time.get_ticks_usec()
	var bytes := FileAccess.get_file_as_bytes(path)
	if bytes.size() < 12 or bytes.slice(0, 4).get_string_from_ascii() != "GSB1":
		push_error("[probe] blob invalide : %s" % path)
		return null
	var raw_size := bytes.decode_u64(4)
	var t1 := Time.get_ticks_usec()
	var payload := bytes.slice(12).decompress(raw_size, FileAccess.COMPRESSION_ZSTD)
	bytes = PackedByteArray()
	var t2 := Time.get_ticks_usec()
	var data: Dictionary = bytes_to_var(payload)
	payload = PackedByteArray()
	var res: Resource = GaussianResourceScript.new()
	res.set("point_count", int(data["point_count"]))
	res.set("aabb", data["aabb"])
	res.set("point_data_byte", data["point_data_byte"])
	res.set("xyz", data["xyz"])
	var t3 := Time.get_ticks_usec()
	var read_ms := (t1 - t0) / 1000.0
	var unzstd_ms := (t2 - t1) / 1000.0
	var unpack_ms := (t3 - t2) / 1000.0
	_timings = "lecture=%.0fms zstd=%.0fms unpack=%.0fms" % [read_ms, unzstd_ms, unpack_ms]
	print("[perf] source=blob:%s load_ms=%.0f read_ms=%.0f zstd_ms=%.0f unpack_ms=%.0f t_ms=%d" % [
		path, (t3 - t0) / 1000.0, read_ms, unzstd_ms, unpack_ms, Time.get_ticks_msec()])
	return res


func _build_camera() -> void:
	_camera = Camera3D.new()
	_camera.fov = CAM_FOV
	_camera.near = 0.05
	_camera.far = 200.0
	add_child(_camera)
	_camera.current = true
	var offset := CAM_POS - CAM_TARGET
	_orbit_radius = Vector2(offset.x, offset.z).length()
	_orbit_height = offset.y
	_orbit_angle = atan2(offset.z, offset.x)
	_place_camera()

	# Origine XR au sol, sous la caméra de référence, tournée vers la cible.
	_xr_origin = XROrigin3D.new()
	add_child(_xr_origin)
	_xr_origin.global_position = Vector3(CAM_POS.x, 0.0, CAM_POS.z)
	var flat_target := Vector3(CAM_TARGET.x, 0.0, CAM_TARGET.z)
	_xr_origin.look_at(flat_target, Vector3.UP)
	_xr_camera = XRCamera3D.new()
	_xr_origin.add_child(_xr_camera)


func _place_camera() -> void:
	_camera.global_position = CAM_TARGET + Vector3(
		cos(_orbit_angle) * _orbit_radius, _orbit_height, sin(_orbit_angle) * _orbit_radius)
	_camera.look_at(CAM_TARGET, Vector3.UP)


func _build_ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var panel := PanelContainer.new()
	panel.position = Vector2(8, 8)
	layer.add_child(panel)
	var box := VBoxContainer.new()
	panel.add_child(box)
	_label = Label.new()
	_label.add_theme_font_size_override("font_size", 16)
	box.add_child(_label)
	_vr_button = Button.new()
	_vr_button.text = "Entrer en VR"
	_vr_button.visible = false
	_vr_button.pressed.connect(_on_vr_pressed)
	box.add_child(_vr_button)


func _process(delta: float) -> void:
	# Durée d'image en horloge murale : le `delta` de Godot est plafonné
	# (150 ms observés), ce qui surestimerait les fps des images lentes.
	var now := Time.get_ticks_usec()
	var dt := delta if _last_tick == 0 else (now - _last_tick) / 1000000.0
	_last_tick = now
	_elapsed += dt
	if not _in_xr and _orbit_speed != 0.0:
		_orbit_angle += _orbit_speed * dt
		_place_camera()
	_track_sorts()

	_win_time += dt
	_win_frames += 1
	_win_max = maxf(_win_max, dt)
	if _win_time >= _period:
		_report()

	if _bench_at > 0.0 and _elapsed >= _bench_at and not _bench_done:
		_run_sort_bench()

	if _quit_at > 0.0 and _elapsed >= _quit_at:
		if _params.has("shot"):
			get_viewport().get_texture().get_image().save_png(String(_params["shot"]))
		print("[probe] quit t_ms=%d" % Time.get_ticks_msec())
		get_tree().quit()


## Compter les tris terminés : le double tampon du job GDGS bascule à chaque tri.
func _track_sorts() -> void:
	if _backend == null:
		return
	var entries = _backend.get("_entries")
	if not (entries is Dictionary):
		return
	for entry in entries.values():
		var job = entry.get("job")
		if job == null:
			continue
		var front := int(job.get("_front"))
		if _last_front != -1 and front != _last_front:
			_win_sorts += 1
		_last_front = front
		if not _first_sorted and bool(entry.get("order_live")):
			_first_sorted = true
			print("[perf] first_sorted_frame t_ms=%d" % Time.get_ticks_msec())
			if _params.get("bench", "1") != "0":
				_bench_at = _elapsed + 3.0


func _report() -> void:
	var fps := _win_frames / _win_time
	var ms_avg := 1000.0 * _win_time / maxf(1.0, _win_frames)
	var sorts_ps := _win_sorts / _win_time
	var backend_name: String = _backend.get_display_name() if _backend != null else "aucun"
	var vmem := Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0
	var static_mem := OS.get_static_memory_usage() / 1048576.0
	print("[perf] fps=%.1f backend=%s ms_avg=%.1f ms_max=%.1f sorts_per_s=%.2f splats=%d vmem_mb=%.0f static_mb=%.0f xr=%s t_ms=%d" % [
		fps, backend_name, ms_avg, _win_max * 1000.0, sorts_ps, _splat_count, vmem, static_mem,
		_in_xr, Time.get_ticks_msec()])
	var size := get_viewport().get_visible_rect().size
	_label.text = "%s\nFPS %.0f  (moy. %.1f ms, max %.0f ms)\ntris/s %.1f   backend %s\n%s  %d splats\n%dx%d  vmem %.0f Mo\n%s" % [
		_status, fps, ms_avg, _win_max * 1000.0, sorts_ps, backend_name,
		RenderingServer.get_current_rendering_method(), _splat_count,
		int(size.x), int(size.y), vmem, _timings]
	_win_time = 0.0
	_win_frames = 0
	_win_max = 0.0
	_win_sorts = 0


## Chronométrer un tri complet de GDGS sur le fil principal (coût brut du tri
## GDScript, hors parallélisme du WorkerThreadPool).
func _run_sort_bench() -> void:
	_bench_done = true
	if _splat == null:
		return
	var gaussian: Resource = _splat.get("gaussian")
	var xyz: PackedVector3Array = gaussian.get("xyz")
	var buffer := PackedFloat32Array()
	var t0 := Time.get_ticks_usec()
	Sorter.sort_into(xyz, Vector3(0.3, -0.2, -0.93).normalized(), buffer, -1)
	var sort_ms := (Time.get_ticks_usec() - t0) / 1000.0
	_timings += " tri=%.0fms" % sort_ms
	print("[perf] sort_bench_ms=%.0f splats=%d" % [sort_ms, xyz.size()])


# --- WebXR -------------------------------------------------------------------

func _probe_webxr() -> void:
	_webxr = XRServer.find_interface("WebXR")
	if _webxr == null:
		print("[xr] interface WebXR absente")
		return
	print("[xr] interface=%s" % _webxr.get_name())
	_webxr.connect("session_supported", _on_session_supported)
	_webxr.connect("session_started", _on_session_started)
	_webxr.connect("session_ended", _on_session_ended)
	_webxr.connect("session_failed", _on_session_failed)
	for mode in ["immersive-vr", "immersive-ar", "inline"]:
		_webxr.call("is_session_supported", mode)


func _on_session_supported(mode: String, supported: bool) -> void:
	print("[xr] session_supported mode=%s supported=%s" % [mode, supported])
	if mode == "immersive-vr" and supported:
		_vr_button.visible = true


func _on_vr_pressed() -> void:
	# Appel obligatoirement issu d'un geste utilisateur (exigence WebXR).
	_webxr.set("session_mode", "immersive-vr")
	_webxr.set("requested_reference_space_types", "local-floor, local")
	_webxr.set("required_features", "local")
	_webxr.set("optional_features", "local-floor")
	if not _webxr.call("initialize"):
		print("[xr] initialize() a échoué")


func _on_session_started() -> void:
	print("[xr] session_started reference_space=%s" % _webxr.get("reference_space_type"))
	get_viewport().use_xr = true
	_xr_camera.current = true
	_in_xr = true


func _on_session_ended() -> void:
	print("[xr] session_ended")
	get_viewport().use_xr = false
	_camera.current = true
	_in_xr = false


func _on_session_failed(message: String) -> void:
	print("[xr] session_failed %s" % message)
