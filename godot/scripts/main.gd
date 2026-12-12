extends Node3D

## Scène d'intégration : cinq décors gaussian splatting au choix, mannequin
## MPFB animé par deux prises de mocap CALIPSO, ombre portée, caméra orbitale,
## interface souris, tactile et clavier.
##
## Données lues à l'exécution (aucune constante d'alignement dans le code) :
## - res://assets/decors/<id>.align.json : transformation du décor, caméra de
##   l'auteur, lumière, position du mannequin, crédits (DecorConfig) ;
## - res://assets/decors/<id>.sog : décor, décodé au chargement (SogLoader).
## Ces fichiers sont copiés par tools/sync_godot_assets.sh.
##
## Clavier : Espace lecture/pause · C vue auteur · 1 à 5 décors · T prise suivante.
##
## Options de ligne de commande (après `--`, lues via l'instrumentation) :
##   --decor=<id|1-5>      décor de départ (défaut : premier du menu) ;
##   --take=<nom>          prise de départ (trial1, trial2) ;
##   --time=<s>            instant de départ dans la prise (en pause) ;
##   --cam=author|default|close  pose de caméra ;
##   --play                lancer l'animation au démarrage ;
##   --loop                reprendre la prise au début à la fin ;
##   --hide-ui             masquer l'interface (captures) ;
##   --spin=<deg/s>        orbite automatique (mesures en mouvement) ;
##   --bench=<s>           parcourir tous les décors : chargement, stabilisation,
##                         mesure des fps pendant <s> s en orbite, puis arrêt ;
##   --cpu-decode          forcer le décodeur GDGS (voie de secours, lente).

const DECOR_DIR := "res://assets/decors"
## Menu des décors, dans l'ordre des touches 1 à 5 : identifiant (nom des
## fichiers .align.json et .sog) et libellé court du bouton.
const DECOR_MENU := [
	["capitoline-courtyard", "Capitole"],
	["small-garden", "Jardin"],
	["reading-room", "Salle de lecture"],
	["pantheon-interior", "Panthéon"],
	["apartment-07", "Appartement"],
]
## Libellés des prises (nom de l'animation -> bouton).
const TAKE_LABELS := {
	&"trial1": "Prise 1 · danse",
	&"trial2": "Prise 2 · sol",
}
const MANNEQUIN_CREDIT := "Mannequin MakeHuman/MPFB (CC0) · mouvement : données CALIPSO (Université Paris 8)"
const BENCH_SETTLE := 3.0
const BENCH_SPIN := 20.0

var _configs: Array[DecorConfig] = []
var _decor_buttons: Array[Button] = []
var _take_buttons: Dictionary = {}  # StringName -> Button
var _spin_speed := 0.0
var _initial_cam := "default"
var _bench_duration := 0.0
var _bench_index := -1
var _bench_phase := ""
var _bench_clock := 0.0
var _bench_frames := 0
var _bench_worst := 0.0
var _bench_last_tick := 0
var _bench_rows: Array[String] = []

@onready var _instrumentation: Instrumentation = $Instrumentation
@onready var _stage: DecorStage = $Decor
@onready var _mannequin: Mannequin = $Mannequin
@onready var _camera: OrbitCamera = $OrbitCamera
@onready var _sun: DirectionalLight3D = $Sun
@onready var _catcher: MeshInstance3D = $ShadowCatcher
@onready var _world_environment: WorldEnvironment = $WorldEnvironment
@onready var _ui: CanvasLayer = $UI
@onready var _ui_root: Control = $UI/Root
@onready var _decor_bar: HBoxContainer = $UI/Root/DecorBar
@onready var _take_bar: HBoxContainer = $UI/Root/TakeBar
@onready var _play_button: PlayPauseButton = $UI/Root/PlayPause
@onready var _time_label: Label = $UI/Root/Time
@onready var _author_button: Button = $UI/Root/AuthorView
@onready var _help_label: Label = $UI/Root/Help
@onready var _credit: RichTextLabel = $UI/Root/Credit
@onready var _loading: PanelContainer = $UI/Root/Loading
@onready var _loading_label: Label = $UI/Root/Loading/Label


func _enter_tree() -> void:
	_align_backend_with_renderer()


func _ready() -> void:
	_configure_backend()
	_instrumentation.hold()
	_ui_root.theme = _build_theme()

	for entry in DECOR_MENU:
		var config := DecorConfig.from_file(DECOR_DIR, entry[0], entry[1])
		if config != null:
			_configs.append(config)
	_build_decor_buttons()
	_build_take_buttons()

	_stage.decor_loading.connect(_on_decor_loading)
	_stage.decor_ready.connect(_on_decor_ready)
	_stage.decor_failed.connect(_on_decor_failed)
	_mannequin.playing_changed.connect(func(p: bool) -> void: _play_button.playing = p)
	_mannequin.take_changed.connect(_on_take_changed)
	_play_button.pressed.connect(_mannequin.toggle)
	_author_button.pressed.connect(_camera.go_to_author)
	_play_button.playing = _mannequin.is_playing()
	_on_take_changed(_mannequin.get_take())
	_camera.ui_hit_test = _is_over_ui
	_credit.meta_clicked.connect(func(meta: Variant) -> void: OS.shell_open(str(meta)))

	if DisplayServer.is_touchscreen_available():
		_help_label.text = "1 doigt : orbiter · 2 doigts : déplacer · pincer : zoomer"

	# Options de ligne de commande.
	_stage.allow_gpu_decode = not _instrumentation.has_flag("cpu-decode")
	_mannequin.loop = _instrumentation.has_flag("loop")
	_initial_cam = str(_instrumentation.get_option("cam", "default"))
	var take := StringName(str(_instrumentation.get_option("take", "")))
	if take != &"" and _mannequin.get_takes().has(take):
		_mannequin.set_take(take)
	if _instrumentation.has_flag("time"):
		_mannequin.seek(float(_instrumentation.get_option("time", 0.0)))
	if _instrumentation.has_flag("play"):
		_mannequin.play()
	if _instrumentation.has_flag("hide-ui"):
		_ui.visible = false
	_spin_speed = deg_to_rad(float(_instrumentation.get_option("spin", 0.0)))
	_bench_duration = float(_instrumentation.get_option("bench", 0.0))

	if _configs.is_empty():
		_show_loading("Aucun décor : lancer tools/sync_godot_assets.sh")
		push_error("[main] aucun décor lisible dans %s" % DECOR_DIR)
		return
	if _bench_duration > 0.0:
		_spin_speed = deg_to_rad(BENCH_SPIN)
		_bench_next()
	else:
		_select_decor(_initial_decor_index())


func _process(delta: float) -> void:
	if _spin_speed != 0.0 and not _stage.is_loading():
		_camera.turn(_spin_speed * delta)
	var length := _mannequin.get_length()
	_time_label.text = "%s / %s s" % [_format_time(_mannequin.get_time()), _format_time(length)]
	if _bench_duration > 0.0:
		_bench_step()


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	var key: Key = event.keycode
	match key:
		KEY_SPACE:
			_mannequin.toggle()
		KEY_C:
			_camera.go_to_author()
		KEY_T:
			_mannequin.next_take()
		KEY_1, KEY_2, KEY_3, KEY_4, KEY_5:
			_select_decor(key - KEY_1)
		KEY_KP_1, KEY_KP_2, KEY_KP_3, KEY_KP_4, KEY_KP_5:
			_select_decor(key - KEY_KP_1)
		_:
			return
	get_viewport().set_input_as_handled()


# --- Décors --------------------------------------------------------------------

func _initial_decor_index() -> int:
	var wanted := str(_instrumentation.get_option("decor", ""))
	if wanted.is_valid_int():
		return clampi(int(wanted) - 1, 0, _configs.size() - 1)
	for i in _configs.size():
		if _configs[i].id == wanted:
			return i
	return 0


func _select_decor(index: int) -> void:
	if index < 0 or index >= _configs.size():
		return
	for i in _decor_buttons.size():
		_decor_buttons[i].set_pressed_no_signal(i == index)
	_stage.request(_configs[index])


## Appliquer les réglages du décor dès le début du chargement : mannequin,
## lumière, attrapeur d'ombre, caméra et crédits sont prêts avant les splats.
func _on_decor_loading(config: DecorConfig) -> void:
	_instrumentation.hold()
	_show_loading("Chargement du décor « %s »…" % config.title)

	_mannequin.position = config.mannequin_position
	_mannequin.rotation = Vector3(0.0, deg_to_rad(config.mannequin_yaw), 0.0)
	_catcher.position = config.mannequin_position + Vector3(0.0, 0.003, 0.0)
	(_catcher.material_override as ShaderMaterial).set_shader_parameter("shadow_strength", config.shadow_strength)

	var to_light := config.get_light_direction()
	var up := Vector3.UP if absf(to_light.y) < 0.999 else Vector3.FORWARD
	_sun.basis = Basis.looking_at(-to_light, up)
	_sun.position = config.mannequin_position + to_light * 6.0

	_camera.configure(config.get_author_position_world(), config.get_author_target_world(),
		config.author_fov, config.mannequin_position, config.mannequin_yaw)
	match _initial_cam:
		"author":
			_camera.go_to_author()
		"close":
			_camera.go_to_close()
		_:
			_camera.go_to_default()

	var source_label := config.source.trim_prefix("https://").trim_prefix("http://")
	_credit.text = "[right]Décor : %s · [url=%s]%s[/url]\n%s[/right]" % [
		_escape_bbcode(config.get_credit()), config.source, source_label, MANNEQUIN_CREDIT]
	_instrumentation.context = "decor=%s" % config.id


func _on_decor_ready(config: DecorConfig, info: Dictionary) -> void:
	_loading.visible = false
	_instrumentation.context = "decor=%s splats=%d" % [config.id, int(info.get("count", 0))]
	_instrumentation.release()


func _on_decor_failed(config: DecorConfig, message: String) -> void:
	_show_loading("Échec du chargement de « %s » : %s" % [config.title, message])
	_instrumentation.release()


func _show_loading(text: String) -> void:
	_loading_label.text = text
	_loading.visible = true


# --- Interface -------------------------------------------------------------------

func _build_decor_buttons() -> void:
	var group := ButtonGroup.new()
	for i in _configs.size():
		var config := _configs[i]
		var button := _make_button("%d  %s" % [i + 1, config.label])
		button.toggle_mode = true
		button.button_group = group
		button.tooltip_text = "%s (touche %d)" % [config.title, i + 1]
		button.pressed.connect(_select_decor.bind(i))
		_decor_bar.add_child(button)
		_decor_buttons.append(button)


func _build_take_buttons() -> void:
	var group := ButtonGroup.new()
	for take in _mannequin.get_takes():
		var button := _make_button(TAKE_LABELS.get(take, String(take)))
		button.toggle_mode = true
		button.button_group = group
		button.tooltip_text = "Changer de prise (T)"
		button.pressed.connect(_mannequin.set_take.bind(take))
		_take_bar.add_child(button)
		_take_buttons[take] = button


## Thème des boutons : fond sombre translucide, bouton actif clair (lisible
## sur tous les décors), coins arrondis, cibles d'au moins 48 px (tactile).
func _build_theme() -> Theme:
	var theme := Theme.new()
	var states := {
		"normal": [Color(0.0, 0.0, 0.0, 0.5), Color(1, 1, 1, 0.25)],
		"hover": [Color(0.12, 0.12, 0.12, 0.65), Color(1, 1, 1, 0.45)],
		"pressed": [Color(0.95, 0.95, 0.92, 0.92), Color(1, 1, 1, 1)],
		"hover_pressed": [Color(1.0, 1.0, 0.97, 0.95), Color(1, 1, 1, 1)],
		"disabled": [Color(0.0, 0.0, 0.0, 0.3), Color(1, 1, 1, 0.1)],
	}
	for state in states:
		var box := StyleBoxFlat.new()
		box.bg_color = states[state][0]
		box.border_color = states[state][1]
		box.set_border_width_all(1)
		box.set_corner_radius_all(8)
		box.content_margin_left = 14.0
		box.content_margin_right = 14.0
		box.content_margin_top = 6.0
		box.content_margin_bottom = 6.0
		box.anti_aliasing = true
		theme.set_stylebox(state, "Button", box)
	theme.set_stylebox("focus", "Button", StyleBoxEmpty.new())
	theme.set_color("font_color", "Button", Color(1, 1, 1, 0.95))
	theme.set_color("font_hover_color", "Button", Color(1, 1, 1, 1))
	theme.set_color("font_pressed_color", "Button", Color(0.08, 0.08, 0.08, 1))
	theme.set_color("font_hover_pressed_color", "Button", Color(0.0, 0.0, 0.0, 1))
	theme.set_font_size("font_size", "Button", 17)
	return theme


func _make_button(text: String) -> Button:
	var button := Button.new()
	button.text = text
	button.custom_minimum_size = Vector2(0, 48)
	# Pas de focus : Espace et les chiffres restent des raccourcis de la scène.
	button.focus_mode = Control.FOCUS_NONE
	return button


func _on_take_changed(take: StringName) -> void:
	for t in _take_buttons:
		(_take_buttons[t] as Button).set_pressed_no_signal(t == take)


## Vrai si une position écran tombe sur un contrôle interactif visible.
func _is_over_ui(pos: Vector2) -> bool:
	if not _ui.visible:
		return false
	var controls: Array[Control] = [_play_button, _author_button, _credit]
	controls.append_array(_decor_buttons)
	for b in _take_buttons.values():
		controls.append(b)
	for c in controls:
		if c.is_visible_in_tree() and c.get_global_rect().has_point(pos):
			return true
	return false


func _format_time(t: float) -> String:
	return ("%.1f" % t).replace(".", ",")


func _escape_bbcode(text: String) -> String:
	return text.replace("[", "[lb]")


# --- Mesure de tous les décors (--bench) ------------------------------------------------

func _bench_next() -> void:
	_bench_index += 1
	if _bench_index >= _configs.size():
		print("[bench] résumé (orbite %d°/s, fenêtre %dx%d, %.0f s par décor) :" % [
			BENCH_SPIN, get_viewport().get_visible_rect().size.x,
			get_viewport().get_visible_rect().size.y, _bench_duration])
		for row in _bench_rows:
			print("[bench]   " + row)
		get_tree().quit()
		return
	_bench_phase = "load"
	_select_decor(_bench_index)


func _bench_step() -> void:
	match _bench_phase:
		"load":
			if not _stage.is_loading() and _stage.current != null and _stage.current.id == _configs[_bench_index].id:
				_bench_phase = "settle"
				_bench_clock = 0.0
				_camera.go_to_default()
		"settle":
			_bench_clock += get_process_delta_time()
			if _bench_clock >= BENCH_SETTLE:
				_bench_phase = "measure"
				_bench_clock = 0.0
				_bench_frames = 0
				_bench_worst = 0.0
				_bench_last_tick = Time.get_ticks_usec()
		"measure":
			var now := Time.get_ticks_usec()
			var dt := (now - _bench_last_tick) / 1000000.0
			_bench_last_tick = now
			_bench_clock += dt
			_bench_frames += 1
			_bench_worst = maxf(_bench_worst, dt)
			if _bench_clock >= _bench_duration:
				var info := _stage.current_info
				var timings: Dictionary = info.get("timings", {})
				var row := "%s splats=%d fps_moy=%.1f ms_max=%.1f chargement_ms=%.0f (zip %.0f, webp %.0f, gpu %.0f, relecture %.0f) envoi_gdgs_ms=%.0f vram_mb=%.0f ram_mb=%.0f" % [
					_stage.current.id, int(info.get("count", 0)),
					_bench_frames / _bench_clock, _bench_worst * 1000.0,
					float(timings.get("total_ms", 0.0)), float(timings.get("zip_ms", 0.0)),
					float(timings.get("webp_ms", 0.0)), float(timings.get("gpu_ms", 0.0)),
					float(timings.get("readback_ms", 0.0)), float(timings.get("upload_ms", 0.0)),
					Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0,
					_instrumentation.get_ram_mb()]
				print("[bench] " + row)
				_bench_rows.append(row)
				_bench_next()


# --- Backend GDGS ------------------------------------------------------------------

## Le mode Auto de GDGS choisit son backend d'après le réglage projet
## `rendering/renderer/rendering_method`, et non d'après le renderer effectif :
## avec `--rendering-method mobile` en ligne de commande, Compute serait retenu
## sur le renderer Mobile (erreurs de composition). Forcer Raster dès que le
## renderer effectif n'est pas Forward+, avant la résolution (différée) du
## backend par le nœud splat. Réglage modifié en mémoire uniquement.
func _align_backend_with_renderer() -> void:
	const KEY := "gdgs/rendering/backend"
	var setting := str(ProjectSettings.get_setting(KEY, "Auto"))
	if setting == "Auto" and RenderingServer.get_current_rendering_method() != "forward_plus":
		ProjectSettings.set_setting(KEY, "Raster")


## Adapter le rendu au backend GDGS actif.
## - Compute : le compositeur GDGS est requis ; le MSAA casse sa composition,
##   d'où un anti-crénelage FXAA (post-traitement appliqué après composition).
## - Raster : le compositeur est retiré (passes inutiles, résolution de
##   profondeur sur Mobile) ; les splats passent par le pipeline de maillages
##   standard, compatible avec le MSAA.
func _configure_backend() -> void:
	var viewport := get_viewport()
	if _instrumentation.get_backend_name() == "Compute":
		viewport.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
	else:
		_world_environment.compositor = null
		viewport.msaa_3d = Viewport.MSAA_2X
