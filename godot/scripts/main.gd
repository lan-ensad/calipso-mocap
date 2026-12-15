extends Node3D

## Integration scene: five gaussian splatting decors to choose from, MPFB
## mannequin animated by three CALIPSO mocap takes, cast shadow, orbit camera,
## mouse, touch and keyboard interface.
##
## Data read at runtime (no alignment constant in the code):
## - res://assets/decors/<id>.align.json: decor transform, author
##   camera, light, mannequin position, credits (DecorConfig);
## - res://assets/decors/<id>.sog: decor, decoded at load time (SogLoader);
##   res://assets/decors/basse|moyenne/<id>.sog: decimated copies for the
##   lower quality levels ("Qualité" menu, see Quality).
## These files are written by tools/sync_godot_assets.sh.
##
## Playback: takes looped and played from launch; play/pause button on the left of a
## frame by frame timeline (drag, or ← → once the timeline has been clicked).
## Waack dance and rave mode go together: choosing one selects the other, choosing
## another take leaves the rave.
##
## Keyboard: Space play/pause · C author view · 1 to 5 decors · T next take ·
## R rave party · M mute or unmute · P or F11 full screen (Escape to leave it) ·
## V headset or screen (relaunch). In the headset the window shows no interface:
## the keyboard drives the scene (C or F: visitor back in front of the mannequin).
##
## Command-line options (after `--`, read through the instrumentation):
##   --decor=<id|1-5>      starting decor (default: first in the menu);
##   --take=<name>         starting take (trial1, trial2, enchainement, saut, waack;
##                         waack = rave);
##   --time=<s>            starting time in the take (paused);
##   --cam=author|default|close  camera pose;
##   --nav=vol             start in free flight (default: orbit around the mannequin);
##   --pause               start paused on the first frame (played by default);
##   --arret               stop on the last frame instead of looping;
##   --hide-ui             hide the interface (screenshots);
##   --ombre=ecran|plan|aucune  mannequin shadow: cast onto the decor (default,
##                         ground plane if GDGS does not provide the depth),
##                         ground plane, or none;
##   --exposition=<EV>     scene exposure, from -3 to 3;
##   --teinte=<°>          scene hue (0 to 360), with --force=<0 to 100> in %;
##   --rave                rave party mode (Forward+), --calme: without pulsing,
##                         --muet: without music;
##   --qualite=auto|basse|moyenne|haute  quality level for this run (default:
##                         last choice in the menu, otherwise automatic, see Quality);
##   --echelle-3d=<0.25-1> 3D render scale, overriding the level's one;
##   --spin=<deg/s>        automatic orbit (measurements in motion);
##   --bench=<s>           go through every decor: loading, settling,
##                         fps measurement for <s> s while orbiting, then quit;
##   --cpu-decode          force the GDGS decoder (fallback path, slow);
##   --xr-simule           stereo rendering in the window, without a headset (VrRig).
## Headset (OpenXR: SteamVR with an HTC Vive or Valve Index, Quest through Link…):
## Godot option `--xr-mode on`, before `--`, or the "VR" button (relaunch).

const DECOR_DIR := "res://assets/decors"
## Decor menu, in the order of keys 1 to 5: identifier (name of the
## .align.json and .sog files) and short button label.
const DECOR_MENU := [
	["capitoline-courtyard", "Capitole"],
	["small-garden", "Jardin"],
	["reading-room", "Salle de lecture"],
	["pantheon-interior", "Panthéon"],
	["apartment-07", "Appartement"],
]
## Travel time to a requested view (s).
const VIEW_TRAVEL := 1.0
## Take labels (animation name -> "Mouvement" menu, numbered as on the web).
const TAKE_LABELS := {
	&"trial1": "calipso_trial1",
	&"trial2": "calipso_trial2",
	&"enchainement": "calipso_enchainement",
	&"saut": "qualisys_saut",
	&"waack": "aist_waack",
}
## Rave button colors, from left to right (same as on the web).
const RAINBOW: Array[Color] = [Color("#ff5e5e"), Color("#ffa64d"), Color("#ffe14d"), Color("#5ee07a"),
	Color("#4dd2ff"), Color("#7d7dff"), Color("#d07dff")]
## Motion origin per take (displayed credit), CALIPSO by default.
const TAKE_SOURCES := {
	&"saut": "données d'exemple Qualisys",
	&"waack": "AIST Dance Video Database",
}
## Takes danced to the rave music: number of beats and time (s) of the
## first beat in the take. The first available one becomes the rave mode dance.
const DANCE_TAKES := {
	&"waack": {"temps": 64, "premier_temps": 0.0},
}
const MANNEQUIN_CREDIT := "Mannequin et tenue MakeHuman/MPFB (CC0) · mouvement : %s"
const DEFAULT_SOURCE := "données CALIPSO (Université Paris 8)"
const BENCH_SETTLE := 3.0
const BENCH_SPIN := 20.0
## Measurement after a decor appears: wait, then average the frame rate and
## the GPU time per frame (GDGS compute passes included).
const SMOOTHNESS_WAIT := 2.0
const SMOOTHNESS_WINDOW := 4.0
## Automatic quality: one level up when the GPU time stays under
## AUTO_UPGRADE_GPU_MS, one level down under AUTO_MIN_FPS or over
## AUTO_MAX_GPU_MS (video memory overflow, weak card). Measured on an RTX 3080
## Laptop at 1280 x 720, whole frame: basse 4.0 to 4.3 ms, moyenne 8.0 to 9.4 ms
## (2.0 to 2.3 times more), haute 13.6 to 16 ms; from 10 ms at basse, moyenne is
## expected around 22 ms (45 fps).
const AUTO_UPGRADE_GPU_MS := 10.0
const AUTO_MAX_GPU_MS := 25.0
const AUTO_MIN_FPS := 30.0
## Quality chosen by hand: a lower level is suggested under this frame rate.
const SMOOTHNESS_MIN_FPS := 24.0
const HINT_DURATION := 8.0

var _configs: Array[DecorConfig] = []
var _decor_menu: OptionButton
var _take_menu: OptionButton
var _quality_menu: OptionButton
var _quality: StringName = &"basse"
## Headset mode (null on screen) and the button relaunching with or without it.
var _vr: VrRig
var _vr_button: Button
## Headset requested (--xr-mode on) but OpenXR did not start: told once a decor is shown.
var _vr_failed := false
## Automatic quality (no level chosen in the menu) and its ceiling on this
## machine (lowered when a level proves too heavy).
var _auto_quality := true
var _auto_ceiling: StringName = &"basse"
## Reason of an automatic level change, shown while the decor reloads.
var _auto_note := ""
## 3D render scale forced by --echelle-3d (negative: the level's scale).
var _forced_render_scale := -1.0
## Decor whose camera, light and mannequin placement are applied (a quality
## change reloads the same decor without moving the camera).
var _configured_decor_id := ""
## Smoothness check: elapsed time and frames since the decor appeared,
## levels already advised against, end time of the displayed hint (ms).
var _smooth_clock := -1.0
var _smooth_frames := 0
var _smooth_gpu_ms := 0.0
var _smooth_warned: Array[StringName] = []
var _hint_until := 0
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
## Fixed scene lighting, captured at the first decor.
var _fixed_light: Dictionary = {}
var _image_button: Button
var _rave_button: Button
var _image_panel: PanelContainer
var _sliders: Dictionary = {}  # setting -> [HSlider, Label]
var _reset_button: Button
var _sound_button: SpeakerButton
var _navigation_button: Button
var _fullscreen_button: FullscreenButton
var _window_mode_before_fullscreen := DisplayServer.WINDOW_MODE_WINDOWED
var _take_before_rave: StringName = &""
## Timeline being dragged, and playback to resume at the end of the drag.
var _scrubbing := false
var _resume_after_scrub := false

@onready var _instrumentation: Instrumentation = $Instrumentation
@onready var _stage: DecorStage = $Decor
@onready var _mannequin: Mannequin = $Mannequin
@onready var _camera: OrbitCamera = $OrbitCamera
@onready var _sun: DirectionalLight3D = $Sun
@onready var _catcher: MeshInstance3D = $ShadowCatcher
@onready var _screen_shadow: ScreenShadow = $ScreenShadow
@onready var _ambiance: Ambiance = $Ambiance
@onready var _music: Musique = $Musique
@onready var _world_environment: WorldEnvironment = $WorldEnvironment
@onready var _ui: CanvasLayer = $UI
@onready var _ui_root: Control = $UI/Root
@onready var _menus: HBoxContainer = $UI/Root/Menus
@onready var _transport: PanelContainer = $UI/Root/Transport
@onready var _play_button: PlayPauseButton = $UI/Root/Transport/Bar/PlayPause
@onready var _timeline: HSlider = $UI/Root/Transport/Bar/Timeline
@onready var _time_label: Label = $UI/Root/Transport/Bar/Time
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
	# Headset: OpenXR started with the application, or stereo simulation.
	if VrRig.is_openxr_active() or (_instrumentation.has_flag("xr-simule") and VrRig.start_simulation()):
		_enter_vr()
	else:
		_vr_failed = VrRig.was_requested()
	var quality := Quality.resolve(str(_instrumentation.get_option("qualite", "")))
	if _vr != null and not _instrumentation.has_flag("qualite"):
		# Two views at the headset's rate: lowest level, not adapted (the
		# measurement thresholds are set for one view on a screen).
		quality = {"level": Quality.ORDER[0], "auto": false, "source": "casque"}
	if _instrumentation.has_flag("echelle-3d"):
		_forced_render_scale = clampf(float(_instrumentation.get_option("echelle-3d", 1.0)), 0.25, 1.0)
	_auto_quality = quality["auto"]
	_auto_ceiling = Quality.auto_ceiling()
	_build_menus()
	_set_quality(_available_quality(quality["level"]))
	# GPU time per frame, read by the automatic quality.
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
	print("[qualite] niveau=%s mode=%s source=%s plafond_auto=%s ram_go=%.1f gpu=%s echelle_3d=%.2f" % [
		_quality, "auto" if _auto_quality else "choisi", quality["source"], _auto_ceiling,
		Quality.get_ram_gb(),
		["autre", "integre", "dedie", "virtuel", "cpu"][clampi(RenderingServer.get_video_adapter_type(), 0, 4)],
		get_viewport().scaling_3d_scale])
	_ambiance.setup(_world_environment.environment, _sun, _screen_shadow)
	_ambiance.music = _music
	_build_image_controls()
	_build_transport()

	_stage.decor_loading.connect(_on_decor_loading)
	_stage.decor_ready.connect(_on_decor_ready)
	_stage.decor_failed.connect(_on_decor_failed)
	_mannequin.playing_changed.connect(func(p: bool) -> void: _play_button.playing = p)
	_mannequin.take_changed.connect(_on_take_changed)
	_play_button.pressed.connect(_mannequin.toggle)
	_author_button.pressed.connect(func() -> void: _camera.go_to_author(VIEW_TRAVEL))
	_play_button.playing = _mannequin.is_playing()
	_on_take_changed(_mannequin.get_take())
	_camera.ui_hit_test = _is_over_ui
	_camera.pick_point = _pick_point
	_camera.mode_changed.connect(func(_orbiting: bool) -> void: _refresh_navigation())
	_credit.meta_clicked.connect(func(meta: Variant) -> void: OS.shell_open(str(meta)))
	# The loading panel also carries short hints: never in the way of a click.
	_loading.mouse_filter = Control.MOUSE_FILTER_IGNORE

	_refresh_navigation()

	# Command-line options.
	_stage.allow_gpu_decode = not _instrumentation.has_flag("cpu-decode")
	_mannequin.loop = not _instrumentation.has_flag("arret")
	_initial_cam = str(_instrumentation.get_option("cam", "default"))
	_screen_shadow.mode = str(_instrumentation.get_option("ombre", "ecran"))
	_ambiance.exposure = clampf(float(_instrumentation.get_option("exposition", 0.0)), -3.0, 3.0)
	_ambiance.hue = clampf(float(_instrumentation.get_option("teinte", 0.0)), 0.0, 360.0)
	_ambiance.strength = clampf(float(_instrumentation.get_option("force", 0.0)) / 100.0, 0.0, 1.0)
	_ambiance.calm = _instrumentation.has_flag("calme")
	_music.muted = _instrumentation.has_flag("muet")
	var take := StringName(str(_instrumentation.get_option("take", "")))
	if take != &"" and _mannequin.get_takes().has(take):
		_choose_take(take)
	if _instrumentation.has_flag("rave"):
		_set_rave(true)
	_refresh_image_controls()
	# Takes played in a loop from launch, except for a still frame (screenshots).
	if _instrumentation.has_flag("time"):
		_mannequin.seek(float(_instrumentation.get_option("time", 0.0)))
	elif _instrumentation.has_flag("pause"):
		_mannequin.pause()
	else:
		_mannequin.play()
	if _instrumentation.has_flag("hide-ui"):
		_ui.visible = false
	_spin_speed = deg_to_rad(float(_instrumentation.get_option("spin", 0.0)))
	if str(_instrumentation.get_option("nav", "orbite")) == "vol":
		_camera.set_orbiting(false)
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
	_refresh_timeline()
	if _bench_duration > 0.0:
		_bench_step()
	_sync_dance()
	_check_smoothness(delta)


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	var key: Key = event.keycode
	# Digits read by physical position: reachable without Shift on an AZERTY keyboard.
	if event.physical_keycode >= KEY_1 and event.physical_keycode <= KEY_9:
		key = event.physical_keycode
	match key:
		KEY_SPACE:
			_mannequin.toggle()
		KEY_C, KEY_F when _vr != null:
			_vr.recenter()
		KEY_C:
			_camera.go_to_author(VIEW_TRAVEL)
		KEY_F:
			_camera.go_to_default(VIEW_TRAVEL)
		KEY_O:
			_camera.toggle_mode()
		KEY_T:
			_choose_take(_next_take())
		KEY_R:
			_toggle_rave()
		KEY_M:
			if _ambiance.rave:
				_toggle_sound()
		KEY_P, KEY_F11:
			_toggle_fullscreen()
		KEY_V when _vr_button.visible:
			_relaunch(_vr == null)
		KEY_ESCAPE:
			if not _is_fullscreen():
				return
			_toggle_fullscreen()
		KEY_1, KEY_2, KEY_3, KEY_4, KEY_5:
			_select_decor(key - KEY_1)
		KEY_KP_1, KEY_KP_2, KEY_KP_3, KEY_KP_4, KEY_KP_5:
			_select_decor(key - KEY_KP_1)
		_:
			return
	get_viewport().set_input_as_handled()


# --- Decors --------------------------------------------------------------------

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
	_decor_menu.select(index)
	_stage.request(_configs[index])


## Apply the decor settings as soon as loading starts: mannequin,
## light, shadow catcher, camera and credits are ready before the splats.
func _on_decor_loading(config: DecorConfig) -> void:
	_instrumentation.hold()
	_smooth_clock = -1.0
	if _auto_note.is_empty():
		_show_loading("Chargement du décor « %s » (%s)…" % [config.title, Quality.label(_quality).to_lower()])
	else:
		_show_loading("%s : chargement en %s…" % [_auto_note, Quality.label(_quality).to_lower()])
		_auto_note = ""
	_screen_shadow.detach()
	_instrumentation.context = "decor=%s qualite=%s" % [config.id, _quality]
	if _vr != null:
		_vr.show_status("Chargement : %s…" % config.title)
	if config.id == _configured_decor_id:
		return
	_configured_decor_id = config.id
	if _vr != null:
		_vr.place(_vr_spot(config), config.mannequin_position + Vector3(0.0, 1.0, 0.0))

	_mannequin.position = config.mannequin_position
	_mannequin.rotation = Vector3(0.0, deg_to_rad(config.mannequin_yaw), 0.0)
	_catcher.position = config.mannequin_position + Vector3(0.0, 0.003, 0.0)
	(_catcher.material_override as ShaderMaterial).set_shader_parameter("shadow_strength", config.shadow_strength)

	var to_light := config.get_light_direction()
	var up := Vector3.UP if absf(to_light.y) < 0.999 else Vector3.FORWARD
	_sun.basis = Basis.looking_at(-to_light, up)
	_sun.position = config.mannequin_position + to_light * 6.0
	_screen_shadow.configure(config.mannequin_position, to_light, config.shadow_strength)
	_apply_lighting(config)

	_camera.configure(config.get_author_position_world(), config.get_author_target_world(),
		config.author_fov, config.mannequin_position, config.mannequin_yaw)
	match _initial_cam:
		"author":
			_camera.go_to_author()
		"close":
			_camera.go_to_close()
		_:
			_camera.go_to_default()

	_refresh_credit(config)


## Light the mannequin with the decor lighting: measured direct source, and
## the decor panorama seen from the mannequin's spot as ambient light (never
## shown as background). Decor without measurement: fixed scene lighting.
func _apply_lighting(config: DecorConfig) -> void:
	var environment := _world_environment.environment
	if _fixed_light.is_empty():
		_fixed_light = {"color": _sun.light_color, "energy": _sun.light_energy,
			"ambient": environment.ambient_light_source, "ambient_energy": environment.ambient_light_energy}
	if config.has_measured_light():
		var linear := config.direct_light
		var peak := maxf(maxf(linear.x, linear.y), maxf(linear.z, 0.001))
		linear /= peak
		_sun.light_color = Color(linear.x, linear.y, linear.z).linear_to_srgb()
		_sun.light_energy = peak
	else:
		_sun.light_color = _fixed_light["color"]
		_sun.light_energy = _fixed_light["energy"]
	var panorama: Texture2D = null
	if not config.environment_path.is_empty() and ResourceLoader.exists(config.environment_path):
		panorama = load(config.environment_path)
	if panorama != null:
		var material := PanoramaSkyMaterial.new()
		material.panorama = panorama
		material.energy_multiplier = config.environment_gain
		var sky := Sky.new()
		sky.radiance_size = Sky.RADIANCE_SIZE_128
		sky.sky_material = material
		environment.sky = sky
		environment.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
		environment.ambient_light_sky_contribution = 1.0
		environment.ambient_light_energy = 1.0
		environment.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	else:
		environment.sky = null
		environment.ambient_light_source = _fixed_light["ambient"]
		environment.ambient_light_energy = _fixed_light["ambient_energy"]
		environment.reflected_light_source = Environment.REFLECTION_SOURCE_BG
	_ambiance.configure(config.mannequin_position, environment.ambient_light_energy)


func _on_decor_ready(config: DecorConfig, info: Dictionary) -> void:
	_loading.visible = false
	_instrumentation.context = "decor=%s qualite=%s splats=%d" % [config.id, _quality, int(info.get("count", 0))]
	_instrumentation.release()
	_restart_measure()
	if _vr != null:
		_vr.show_status("Décor : %s" % config.title)
	if _vr_failed:
		_vr_failed = false
		_show_loading("Casque non détecté : démarrer SteamVR (ou le runtime OpenXR du casque), brancher le casque, puis cliquer sur « VR ».")
		_hint_until = Time.get_ticks_msec() + int(2.0 * HINT_DURATION * 1000.0)


func _on_decor_failed(config: DecorConfig, message: String) -> void:
	_show_loading("Échec du chargement de « %s » : %s" % [config.title, message])
	_instrumentation.release()


func _show_loading(text: String) -> void:
	_loading_label.text = text
	_loading.visible = true


# --- Interface -------------------------------------------------------------------

## "Décor" and "Mouvement" drop-down menus, top left.
func _build_menus() -> void:
	_decor_menu = _make_menu("Décor (touches 1 à %d)" % _configs.size())
	for i in _configs.size():
		_decor_menu.add_item("%d. %s" % [i + 1, _configs[i].label], i)
	_decor_menu.item_selected.connect(_select_decor)
	_menus.add_child(_decor_menu)

	_take_menu = _make_menu("Mouvement (touche T)")
	var takes := _mannequin.get_takes()
	for i in takes.size():
		_take_menu.add_item("%d. %s" % [i + 1, TAKE_LABELS.get(takes[i], String(takes[i]))], i)
		_take_menu.set_item_metadata(i, takes[i])
	_take_menu.item_selected.connect(
		func(index: int) -> void: _choose_take(_take_menu.get_item_metadata(index)))
	_menus.add_child(_take_menu)

	_quality_menu = _make_menu("Qualité des décors : automatique par défaut, adaptée à la machine")
	_quality_menu.add_item("Qualité auto", 0)
	_quality_menu.set_item_metadata(0, &"auto")
	_quality_menu.set_item_tooltip(0, "Départ en qualité basse, puis niveau ajusté à la machine d'après la fluidité mesurée")
	for i in Quality.ORDER.size():
		var level := Quality.ORDER[i]
		_quality_menu.add_item(Quality.label(level), i + 1)
		_quality_menu.set_item_metadata(i + 1, level)
		var available := _is_quality_available(level)
		var missing := "Décors d'origine absents de la version light : télécharger la version full" \
			if Quality.folder(level).is_empty() else "Décors réduits absents de cette version (tools/sync_godot_assets.sh)"
		_quality_menu.set_item_disabled(i + 1, not available)
		_quality_menu.set_item_tooltip(i + 1, Quality.detail(level) if available else missing)
	_quality_menu.item_selected.connect(_on_quality_menu)
	_menus.add_child(_quality_menu)


# --- Headset --------------------------------------------------------------------------

## Switch the scene to the headset: XR viewport, VR rig instead of the orbit
## camera, controllers wired to the usual actions, screen-space effects off
## (one depth for two eyes). The window keeps the interface for an operator.
func _enter_vr() -> void:
	# Frames paced by the headset, not by the monitor of the window.
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	get_viewport().use_xr = true
	_camera.current = false
	_camera.process_mode = Node.PROCESS_MODE_DISABLED
	_spin_speed = 0.0
	_screen_shadow.stereo = true
	_vr = VrRig.new()
	_vr.name = "VR"
	add_child(_vr)
	_vr.camera.current = true
	_vr.play_pause_requested.connect(_mannequin.toggle)
	_vr.next_take_requested.connect(func() -> void: _choose_take(_next_take()))
	_vr.next_decor_requested.connect(
		func() -> void: _select_decor((_decor_menu.selected + 1) % _configs.size()))
	_vr.rave_requested.connect(func() -> void:
		_toggle_rave()
		_vr.show_status("Rave" if _ambiance.rave else "Fin de la rave"))
	_mannequin.playing_changed.connect(
		func(playing: bool) -> void: _vr.show_status("Lecture" if playing else "Pause"))
	print("[vr] casque : %s (%s)" % [XRServer.primary_interface.get_name(),
		"OpenXR" if VrRig.is_openxr_active() else "simulation"])


## Where the visitor stands for a decor: on the floor, VrRig.VIEW_DISTANCE from
## the mannequin, on the side of the author camera (framing chosen per decor).
func _vr_spot(config: DecorConfig) -> Vector3:
	var subject := config.mannequin_position
	var side := config.get_author_position_world() - subject
	side.y = 0.0
	if side.length() < 0.1:
		side = Basis(Vector3.UP, deg_to_rad(config.mannequin_yaw)) * Vector3.BACK
	var spot := subject + side.normalized() * VrRig.VIEW_DISTANCE
	spot.y = subject.y
	return spot


## Relaunch the application with or without the headset (OpenXR only starts
## with the application), on the same decor and take.
func _relaunch(xr: bool) -> void:
	var args := PackedStringArray()
	if xr:
		args.append_array(["--xr-mode", "on"])
	args.append_array(["--", "--decor=%d" % (_decor_menu.selected + 1), "--take=%s" % _mannequin.get_take()])
	print("[vr] relance : %s" % " ".join(args))
	OS.create_instance(args)
	get_tree().quit()


# --- Quality -----------------------------------------------------------------------

## Apply a quality level: render scale, decor files (the displayed decor is
## reloaded), menu.
func _set_quality(level: StringName) -> void:
	_quality = level
	_refresh_quality_menu()
	Quality.apply_render_scale(get_viewport(),
		_forced_render_scale if _forced_render_scale > 0.0 else Quality.render_scale(level))
	_stage.set_quality_folder(Quality.folder(level))


## "Qualité" menu: automatic mode (shows the current level), or a level chosen
## by hand, saved for the next launches.
func _refresh_quality_menu() -> void:
	_quality_menu.set_item_text(0, "Qualité auto : %s" % String(_quality) if _auto_quality else "Qualité auto")
	for i in _quality_menu.item_count:
		if _quality_menu.get_item_metadata(i) == (&"auto" if _auto_quality else _quality):
			_quality_menu.select(i)


func _on_quality_menu(index: int) -> void:
	var choice: StringName = _quality_menu.get_item_metadata(index)
	if choice == &"auto":
		# Fresh adaptation: the limit left by an earlier overload is forgotten.
		_auto_quality = true
		Quality.clear_choice()
		Quality.save_auto_limit(&"")
		_auto_ceiling = Quality.auto_ceiling()
		print("[qualite] mode automatique (menu)")
		_refresh_quality_menu()
		if not _stage.is_loading() and _stage.current != null:
			_restart_measure()
		return
	_auto_quality = false
	Quality.save_choice(choice)
	print("[qualite] niveau=%s (menu, enregistré)" % choice)
	_set_quality(choice)


## True if the build holds the files of this level: every original decor for
## haute (missing from the light builds), at least one decimated copy otherwise.
func _is_quality_available(level: StringName) -> bool:
	var level_folder := Quality.folder(level)
	for config in _configs:
		if level_folder.is_empty() and not config.has_original():
			return false
		if not level_folder.is_empty() and config.has_level(level_folder):
			return true
	return level_folder.is_empty()


## The wanted level if the build holds it, otherwise the nearest one: above
## first (a missing copy level), then below (haute in a light build).
func _available_quality(level: StringName) -> StringName:
	var wanted := Quality.ORDER.find(level)
	var candidates := range(wanted, Quality.ORDER.size()) + range(wanted - 1, -1, -1)
	for i in candidates:
		if _is_quality_available(Quality.ORDER[i]):
			if Quality.ORDER[i] != level:
				push_warning("[qualite] niveau %s absent de cette version, %s à la place" % [level, Quality.ORDER[i]])
			return Quality.ORDER[i]
	return level


func _restart_measure() -> void:
	_smooth_clock = 0.0
	_smooth_frames = 0
	_smooth_gpu_ms = 0.0


## Once a decor is shown, average the frame rate and the GPU time for a few
## seconds, then adapt the automatic quality, or suggest a lower level to a
## hand-picked one. Not during measurements (bench, capture, hidden
## interface); restarted while the window is minimized (frames not drawn).
func _check_smoothness(delta: float) -> void:
	if _hint_until > 0 and Time.get_ticks_msec() > _hint_until:
		_hint_until = 0
		if not _stage.is_loading():
			_loading.visible = false
	if _smooth_clock < 0.0 or _bench_duration > 0.0 or not _ui.visible:
		return
	if get_window().mode == Window.MODE_MINIMIZED:
		_restart_measure()
		return
	_smooth_clock += delta
	if _smooth_clock < SMOOTHNESS_WAIT:
		return
	_smooth_frames += 1
	_smooth_gpu_ms += RenderingServer.viewport_get_measured_render_time_gpu(get_viewport().get_viewport_rid())
	if _smooth_clock < SMOOTHNESS_WAIT + SMOOTHNESS_WINDOW:
		return
	var fps := _smooth_frames / (_smooth_clock - SMOOTHNESS_WAIT)
	var gpu_ms := _smooth_gpu_ms / maxi(_smooth_frames, 1)
	_smooth_clock = -1.0
	print("[qualite] mesure : %.0f i/s, GPU %.1f ms par image (%s, %s)" % [
		fps, gpu_ms, _quality, "auto" if _auto_quality else "choisi"])
	if _auto_quality:
		_adapt_quality(fps, gpu_ms)
	else:
		_suggest_lower_quality(fps)


## Automatic quality: one level down when the image is not smooth (that level
## then becomes out of reach, on later launches too), one level up when the
## GPU has room, never above the machine's ceiling; the level reached is saved
## for the next launches.
func _adapt_quality(fps: float, gpu_ms: float) -> void:
	# A decor without decimated copies (Jardin) costs the same at every level:
	# its measurement says nothing about the other decors.
	if _stage.current == null or not _stage.current.has_level(Quality.folder(Quality.ORDER[0])):
		return
	var index := Quality.ORDER.find(_quality)
	var heavy := fps < AUTO_MIN_FPS or gpu_ms > AUTO_MAX_GPU_MS
	if heavy and index > 0 and _is_quality_available(Quality.ORDER[index - 1]):
		_auto_ceiling = Quality.ORDER[index - 1]
		Quality.save_auto_limit(_auto_ceiling)
		_auto_step(_auto_ceiling, "Image peu fluide (%d i/s)" % roundi(fps))
		return
	var next: StringName = Quality.ORDER[mini(index + 1, Quality.ORDER.size() - 1)]
	if not heavy and gpu_ms <= AUTO_UPGRADE_GPU_MS and index < Quality.ORDER.find(_auto_ceiling) \
			and _is_quality_available(next):
		_auto_step(next, "Marge disponible")
		return
	Quality.save_auto(_quality)


func _auto_step(level: StringName, reason: String) -> void:
	print("[qualite] auto : %s -> %s (%s)" % [_quality, level, reason])
	Quality.save_auto(level)
	_auto_note = "Qualité adaptée à la machine (%s)" % reason.to_lower()
	_set_quality(level)


## Level chosen by hand: suggest a lower level available (once per level).
func _suggest_lower_quality(fps: float) -> void:
	if fps >= SMOOTHNESS_MIN_FPS or _smooth_warned.has(_quality):
		return
	var index := Quality.ORDER.find(_quality)
	for i in range(index - 1, -1, -1):
		if _is_quality_available(Quality.ORDER[i]):
			_smooth_warned.append(_quality)
			_show_loading("Image peu fluide (%d i/s) : choisir « %s » ou « Qualité auto » dans le menu en haut à gauche." % [
				roundi(fps), Quality.label(Quality.ORDER[i])])
			_hint_until = Time.get_ticks_msec() + int(HINT_DURATION * 1000.0)
			return


## "Image" and "Rave" buttons below the author view, and settings panel:
## exposure, hue, hue strength.
func _build_image_controls() -> void:
	var bar := HBoxContainer.new()
	bar.add_theme_constant_override("separation", 6)
	bar.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT)
	bar.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	bar.offset_left = -16.0
	bar.offset_right = -16.0
	bar.offset_top = 72.0
	_ui_root.add_child(bar)
	_image_button = _make_button("Image")
	_image_button.toggle_mode = true
	_image_button.tooltip_text = "Exposition et teinte de la scène"
	bar.add_child(_image_button)
	_rave_button = _make_button("Rave")
	_rave_button.toggle_mode = true
	_rave_button.tooltip_text = "Rave party : projecteurs mobiles, pulsation douce (touche R)"
	if not Ambiance.is_rave_available():
		_rave_button.disabled = true
		_rave_button.tooltip_text = "Rave party : réservée au renderer Forward+"
	_rave_button.pressed.connect(_toggle_rave)
	_style_rave_button()
	bar.add_child(_rave_button)
	_sound_button = SpeakerButton.new()
	_sound_button.visible = false
	_sound_button.pressed.connect(_toggle_sound)
	bar.add_child(_sound_button)
	_fullscreen_button = FullscreenButton.new()
	_fullscreen_button.pressed.connect(_toggle_fullscreen)
	bar.add_child(_fullscreen_button)
	# Full screen also left through the window manager: icon kept up to date.
	get_window().size_changed.connect(func() -> void: _fullscreen_button.fullscreen = _is_fullscreen())
	_fullscreen_button.fullscreen = _is_fullscreen()
	_navigation_button = _make_button("Vol")
	_navigation_button.toggle_mode = true
	_navigation_button.pressed.connect(_camera.toggle_mode)
	bar.add_child(_navigation_button)
	bar.move_child(_navigation_button, 0)
	_vr_button = _make_button("Écran" if _vr != null else "VR")
	_vr_button.tooltip_text = "Revenir à l'écran (relance l'application)" if _vr != null \
		else "Relancer dans un casque de réalité virtuelle : SteamVR ou autre runtime OpenXR (HTC Vive, Valve Index, Quest par Link…)"
	_vr_button.pressed.connect(func() -> void: _relaunch(_vr == null))
	# OpenXR on the PC: Windows and Linux (no runtime on macOS).
	_vr_button.visible = OS.get_name() in ["Windows", "Linux"]
	bar.add_child(_vr_button)
	if _vr != null:
		_navigation_button.visible = false

	_image_panel = PanelContainer.new()
	_image_panel.visible = false
	_image_panel.custom_minimum_size = Vector2(320, 0)
	_image_panel.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT)
	_image_panel.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	_image_panel.offset_left = -336.0
	_image_panel.offset_right = -16.0
	_image_panel.offset_top = 128.0
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0, 0, 0, 0.68)
	style.border_color = Color(1, 1, 1, 0.3)
	style.set_border_width_all(1)
	style.set_corner_radius_all(12)
	style.set_content_margin_all(14.0)
	_image_panel.add_theme_stylebox_override("panel", style)
	_ui_root.add_child(_image_panel)
	var column := VBoxContainer.new()
	_image_panel.add_child(column)
	_add_slider(column, "exposition", "Exposition", -3.0, 3.0, 0.1)
	_add_slider(column, "teinte", "Teinte", 0.0, 360.0, 1.0)
	_add_slider(column, "force", "Force de la teinte", 0.0, 100.0, 1.0)
	_reset_button = _make_button("Réinitialiser")
	_reset_button.pressed.connect(func() -> void:
		_ambiance.exposure = 0.0
		_ambiance.hue = 0.0
		_ambiance.strength = 0.0
		_ambiance.apply()
		_refresh_image_controls())
	column.add_child(_reset_button)
	_image_button.toggled.connect(func(open: bool) -> void: _image_panel.visible = open)


func _add_slider(column: VBoxContainer, key: String, title: String, low: float, high: float, step: float) -> void:
	var line := HBoxContainer.new()
	var label := Label.new()
	label.text = title
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var value := Label.new()
	line.add_child(label)
	line.add_child(value)
	column.add_child(line)
	var slider := HSlider.new()
	slider.min_value = low
	slider.max_value = high
	slider.step = step
	slider.custom_minimum_size = Vector2(0, 36)
	slider.focus_mode = Control.FOCUS_NONE
	column.add_child(slider)
	if key == "teinte":
		# Rainbow track.
		var gradient := Gradient.new()
		gradient.offsets = PackedFloat32Array([0.0, 1.0 / 6, 2.0 / 6, 0.5, 4.0 / 6, 5.0 / 6, 1.0])
		gradient.colors = PackedColorArray([Color.RED, Color.YELLOW, Color.GREEN, Color.CYAN, Color.BLUE, Color.MAGENTA, Color.RED])
		var texture := GradientTexture2D.new()
		texture.gradient = gradient
		texture.width = 256
		texture.height = 6
		var track := StyleBoxTexture.new()
		track.texture = texture
		track.content_margin_top = 3.0
		track.content_margin_bottom = 3.0
		slider.add_theme_stylebox_override("slider", track)
		slider.add_theme_stylebox_override("grabber_area", StyleBoxEmpty.new())
		slider.add_theme_stylebox_override("grabber_area_highlight", StyleBoxEmpty.new())
	slider.value_changed.connect(_on_image_slider.bind(key))
	_sliders[key] = [slider, value]


func _on_image_slider(value: float, key: String) -> void:
	match key:
		"exposition":
			_ambiance.exposure = value
		"teinte":
			_ambiance.hue = value
			# A hue without strength would show nothing: start from a medium strength.
			if is_zero_approx(_ambiance.strength):
				_ambiance.strength = 0.5
		"force":
			_ambiance.strength = value / 100.0
	_ambiance.apply()
	_refresh_image_controls()


func _refresh_image_controls() -> void:
	var values := {"exposition": _ambiance.exposure, "teinte": _ambiance.hue, "force": _ambiance.strength * 100.0}
	for key in values:
		(_sliders[key][0] as HSlider).set_value_no_signal(values[key])
	(_sliders["exposition"][1] as Label).text = (("+" if _ambiance.exposure > 0.0 else "") + "%.1f EV" % _ambiance.exposure).replace(".", ",")
	(_sliders["teinte"][1] as Label).text = "%d°" % roundi(_ambiance.hue)
	(_sliders["force"][1] as Label).text = "%d %%" % roundi(_ambiance.strength * 100.0)
	_reset_button.disabled = is_zero_approx(_ambiance.exposure) and is_zero_approx(_ambiance.strength)
	_rave_button.set_pressed_no_signal(_ambiance.rave)
	_sound_button.visible = _ambiance.rave
	_sound_button.muted = _music.muted
	_sound_button.tooltip_text = "%s le son (touche M) : %s" % ["Remettre" if _music.muted else "Couper", _music.title]


func _toggle_sound() -> void:
	_music.muted = not _music.muted
	_refresh_image_controls()


func _toggle_rave() -> void:
	if Ambiance.is_rave_available():
		_set_rave(not _ambiance.rave)


## The rave and its dance go together. Entering the rave: lights, music, and `take`
## (by default the first dance available) played. Leaving it: `take`, by default the
## take played before the rave, or the first take without music.
func _set_rave(active: bool, take: StringName = &"") -> void:
	_ambiance.rave = active
	_ambiance.apply()
	if _ambiance.rave:
		_music.start()
		var dance := take if take != &"" else _dance_take()
		if dance != &"" and _mannequin.get_take() != dance:
			_take_before_rave = _mannequin.get_take()
			_mannequin.set_take(dance)
		_mannequin.play()
	else:
		_music.stop()
		_mannequin.release_sync()
		if take == &"" and DANCE_TAKES.has(_mannequin.get_take()):
			take = _take_before_rave if _take_before_rave != &"" else _first_plain_take()
		_take_before_rave = &""
		if take != &"":
			_mannequin.set_take(take)
	_refresh_image_controls()


## Choose a take (menu, T key, command line): a dance starts the rave, any other take
## during the rave ends it.
func _choose_take(take: StringName) -> void:
	if DANCE_TAKES.has(take) and not _ambiance.rave and Ambiance.is_rave_available():
		_set_rave(true, take)
	elif not DANCE_TAKES.has(take) and _ambiance.rave:
		_set_rave(false, take)
	else:
		_mannequin.set_take(take)


func _next_take() -> StringName:
	var takes := _mannequin.get_takes()
	if takes.is_empty():
		return &""
	return takes[(takes.find(_mannequin.get_take()) + 1) % takes.size()]


## First take of DANCE_TAKES present in the mannequin, or empty.
func _dance_take() -> StringName:
	for take: StringName in DANCE_TAKES:
		if _mannequin.get_takes().has(take):
			return take
	return &""


## First take danced without music, or empty.
func _first_plain_take() -> StringName:
	for take in _mannequin.get_takes():
		if not DANCE_TAKES.has(take):
			return take
	return &""


# --- Playback bar ---------------------------------------------------------------

## Playback bar at the bottom: play/pause on the left of a frame by frame timeline
## and a frame counter. Same look as the web bar.
func _build_transport() -> void:
	var panel := StyleBoxFlat.new()
	panel.bg_color = Color(0.0, 0.0, 0.0, 0.5)
	panel.border_color = Color(1, 1, 1, 0.25)
	panel.set_border_width_all(1)
	panel.set_corner_radius_all(32)
	panel.content_margin_left = 6.0
	panel.content_margin_right = 20.0
	panel.content_margin_top = 6.0
	panel.content_margin_bottom = 6.0
	panel.anti_aliasing = true
	_transport.add_theme_stylebox_override("panel", panel)
	# Rail, played part in white, round grabber (larger when hovered).
	var rail := StyleBoxFlat.new()
	rail.bg_color = Color(1, 1, 1, 0.28)
	rail.set_corner_radius_all(3)
	rail.content_margin_top = 3.0
	rail.content_margin_bottom = 3.0
	var played := rail.duplicate() as StyleBoxFlat
	played.bg_color = Color(1, 1, 1, 0.95)
	_timeline.add_theme_stylebox_override("slider", rail)
	_timeline.add_theme_stylebox_override("grabber_area", played)
	_timeline.add_theme_stylebox_override("grabber_area_highlight", played)
	_timeline.add_theme_icon_override("grabber", _disc(20))
	_timeline.add_theme_icon_override("grabber_highlight", _disc(24))
	# Focus (arrows step through the frames): discreet ring.
	var ring := StyleBoxFlat.new()
	ring.draw_center = false
	ring.border_color = Color(1, 1, 1, 0.35)
	ring.set_border_width_all(1)
	ring.set_corner_radius_all(10)
	ring.set_expand_margin_all(2.0)
	_timeline.add_theme_stylebox_override("focus", ring)
	_timeline.tooltip_text = "Glisser pour parcourir la prise image par image ; " \
		+ "après un clic sur la barre, ← et → : image précédente, suivante"
	# The press is seen before the slider moves the frame: playback state still known.
	_timeline.gui_input.connect(func(event: InputEvent) -> void:
		if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and event.pressed \
				and not _scrubbing:
			_scrubbing = true
			_resume_after_scrub = _mannequin.is_playing())
	_timeline.drag_ended.connect(func(_changed: bool) -> void:
		_scrubbing = false
		if _resume_after_scrub:
			_mannequin.play())
	_timeline.value_changed.connect(func(frame: float) -> void: _mannequin.seek_frame(roundi(frame)))
	# Tabular digits: the counter does not jitter.
	var digits := FontVariation.new()
	digits.base_font = ThemeDB.fallback_font
	digits.opentype_features = {"tnum": 1}
	_time_label.add_theme_font_override("font", digits)


## Timeline and counter follow the playback; the timeline is left alone while dragged.
func _refresh_timeline() -> void:
	var last := _mannequin.get_frame_count() - 1
	var frame := _mannequin.get_frame()
	if not _scrubbing:
		_timeline.set_block_signals(true)
		_timeline.max_value = maxi(last, 1)
		_timeline.value = frame
		_timeline.set_block_signals(false)
	_time_label.text = "image %d / %d · %s s" % [frame, last, _format_time(frame * _mannequin.get_frame_duration())]


## Round grabber: white disc with a dark outline, smoothed edges.
func _disc(diameter: int) -> ImageTexture:
	var image := Image.create_empty(diameter, diameter, false, Image.FORMAT_RGBA8)
	var radius := diameter * 0.5
	for x in diameter:
		for y in diameter:
			var d := Vector2(x + 0.5 - radius, y + 0.5 - radius).length()
			var inside := clampf(radius - 2.0 - d + 0.5, 0.0, 1.0)
			var shade := lerpf(0.1, 1.0, inside)
			image.set_pixel(x, y, Color(shade, shade, shade, clampf(radius - d + 0.5, 0.0, 1.0)))
	return ImageTexture.create_from_image(image)


func _input(event: InputEvent) -> void:
	# Click outside the timeline: the arrows go back to the navigation.
	if event is InputEventMouseButton and event.pressed and _timeline.has_focus() \
			and not _timeline.get_global_rect().has_point(event.position):
		_timeline.release_focus()


# --- Full screen ---------------------------------------------------------------------

func _is_fullscreen() -> bool:
	var mode := DisplayServer.window_get_mode()
	return mode == DisplayServer.WINDOW_MODE_FULLSCREEN or mode == DisplayServer.WINDOW_MODE_EXCLUSIVE_FULLSCREEN


## Full screen, then back to the previous window (windowed or maximized).
func _toggle_fullscreen() -> void:
	if _is_fullscreen():
		DisplayServer.window_set_mode(_window_mode_before_fullscreen)
	else:
		_window_mode_before_fullscreen = DisplayServer.window_get_mode()
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	_fullscreen_button.fullscreen = _is_fullscreen()


## Sync the dance to the music, every frame.
func _sync_dance() -> void:
	var dance: Variant = DANCE_TAKES.get(_mannequin.get_take())
	if dance == null or not _ambiance.rave or not _music.is_playing():
		_mannequin.release_sync()
		return
	var cycle: float = dance["temps"] * Musique.BEAT
	_mannequin.sync_to(fposmod(_music.get_time(), cycle), cycle, dance["premier_temps"])


## Button theme: dark translucent background, light active button (readable
## on every decor), rounded corners, targets of at least 48 px (touch).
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
	# Drop-down menu list: dark background, light hovered item, tall rows (touch).
	var panel := StyleBoxFlat.new()
	panel.bg_color = Color(0.0, 0.0, 0.0, 0.85)
	panel.border_color = Color(1, 1, 1, 0.25)
	panel.set_border_width_all(1)
	panel.set_corner_radius_all(8)
	panel.set_content_margin_all(6.0)
	theme.set_stylebox("panel", "PopupMenu", panel)
	var hover := StyleBoxFlat.new()
	hover.bg_color = Color(0.95, 0.95, 0.92, 0.92)
	hover.set_corner_radius_all(6)
	theme.set_stylebox("hover", "PopupMenu", hover)
	theme.set_color("font_color", "PopupMenu", Color(1, 1, 1, 0.95))
	theme.set_color("font_hover_color", "PopupMenu", Color(0.0, 0.0, 0.0, 1))
	theme.set_font_size("font_size", "PopupMenu", 17)
	theme.set_constant("v_separation", "PopupMenu", 14)
	theme.set_constant("item_start_padding", "PopupMenu", 12)
	theme.set_constant("item_end_padding", "PopupMenu", 12)
	return theme


## Rainbow Rave button: bright border on a darkened background, solid background when the rave
## is active (same look as on the web).
func _style_rave_button() -> void:
	var states := {"normal": [0.45, 1.0], "hover": [0.6, 1.0], "pressed": [1.0, 1.0],
		"hover_pressed": [1.0, 1.0], "disabled": [0.25, 0.4]}
	for state: String in states:
		_rave_button.add_theme_stylebox_override(state, _rainbow_style(states[state][0], states[state][1]))
	_rave_button.add_theme_color_override("font_disabled_color", Color(1, 1, 1, 0.5))


## Horizontal rainbow gradient with rounded corners, stretched as a 9-slice. inner: brightness of
## the inside (1 = full colors); 2 px border at full brightness; fade: opacity.
func _rainbow_style(inner: float, fade: float) -> StyleBoxTexture:
	const W := 128
	const H := 48
	const RADIUS := 8.0
	const BORDER := 2.0
	var gradient := Gradient.new()
	var offsets := PackedFloat32Array()
	for i in RAINBOW.size():
		offsets.append(float(i) / (RAINBOW.size() - 1))
	gradient.offsets = offsets
	gradient.colors = PackedColorArray(RAINBOW)
	var image := Image.create_empty(W, H, false, Image.FORMAT_RGBA8)
	var half := Vector2(W, H) * 0.5
	for x in W:
		var color := gradient.sample((x + 0.5) / W)
		for y in H:
			# Signed distance to the rounded rectangle (negative inside), smoothed over 1 px.
			var q := (Vector2(x + 0.5, y + 0.5) - half).abs() - (half - Vector2(RADIUS, RADIUS))
			var d := Vector2(maxf(q.x, 0.0), maxf(q.y, 0.0)).length() + minf(maxf(q.x, q.y), 0.0) - RADIUS
			var cover := clampf(0.5 - d, 0.0, 1.0)
			var edge := clampf(d + BORDER + 0.5, 0.0, 1.0)
			var k := lerpf(inner, 1.0, edge)
			image.set_pixel(x, y, Color(color.r * k, color.g * k, color.b * k, cover * fade))
	var box := StyleBoxTexture.new()
	box.texture = ImageTexture.create_from_image(image)
	box.set_texture_margin_all(RADIUS + BORDER)
	box.content_margin_left = 14.0
	box.content_margin_right = 14.0
	box.content_margin_top = 6.0
	box.content_margin_bottom = 6.0
	return box


func _make_menu(tooltip: String) -> OptionButton:
	var menu := OptionButton.new()
	menu.custom_minimum_size = Vector2(0, 48)
	menu.tooltip_text = tooltip
	# No focus: Space and the digits remain scene shortcuts.
	menu.focus_mode = Control.FOCUS_NONE
	return menu


func _make_button(text: String) -> Button:
	var button := Button.new()
	button.text = text
	button.custom_minimum_size = Vector2(0, 48)
	# No focus: Space and the digits remain scene shortcuts.
	button.focus_mode = Control.FOCUS_NONE
	return button


func _on_take_changed(take: StringName) -> void:
	for i in _take_menu.item_count:
		if _take_menu.get_item_metadata(i) == take:
			_take_menu.select(i)
	if _vr != null:
		_vr.show_status("Mouvement : %s" % TAKE_LABELS.get(take, String(take)))
	_refresh_credit(_stage.current)


## Credits of the displayed decor and of the played motion.
func _refresh_credit(config: DecorConfig) -> void:
	if config == null:
		return
	var source_label := config.source.trim_prefix("https://").trim_prefix("http://")
	_credit.text = "[right]Décor : %s · [url=%s]%s[/url]\n%s[/right]" % [
		_escape_bbcode(config.get_credit()), config.source, source_label,
		MANNEQUIN_CREDIT % TAKE_SOURCES.get(_mannequin.get_take(), DEFAULT_SOURCE)]


## True if a screen position falls on a visible interactive control.
func _is_over_ui(pos: Vector2) -> bool:
	if not _ui.visible:
		return false
	var controls: Array[Control] = [_transport, _author_button, _credit, _image_button, _rave_button, _sound_button,
		_fullscreen_button, _navigation_button, _image_panel, _decor_menu, _take_menu, _quality_menu, _vr_button]
	for c in controls:
		if c.is_visible_in_tree() and c.get_global_rect().has_point(pos):
			return true
	return false


## Scene point under a screen position: mannequin, decor (GDGS depth)
## or, if that depth is not available, ground plane. Answer: Vector3 or null.
func _pick_point(pos: Vector2, answer: Callable) -> void:
	var origin := _camera.project_ray_origin(pos)
	var ray := _camera.project_ray_normal(pos)
	var axis := ray.dot(-_camera.global_transform.basis.z)
	var body := _mannequin.hit_distance(origin, ray)
	var ground := INF
	if ray.y < -1e-3:
		ground = (_mannequin.position.y - origin.y) / ray.y
	_screen_shadow.read_depth(pos / get_viewport().get_visible_rect().size, func(z: float) -> void:
		var reach := z / axis if is_finite(z) else ground
		reach = minf(reach, body)
		answer.call(origin + ray * reach if reach < 200.0 else null))


## "Vol" / "Orbite" button and reminder of the gestures of the current mode.
func _refresh_navigation() -> void:
	var orbiting := _camera.orbiting
	_navigation_button.text = "Orbite" if orbiting else "Vol"
	_navigation_button.set_pressed_no_signal(orbiting)
	_navigation_button.tooltip_text = "Navigation : vol libre, ou orbite autour du mannequin (touche O)"
	if DisplayServer.is_touchscreen_available():
		_help_label.text = "Glisser : tourner · Pincer : zoomer · Toucher : changer de point" if orbiting \
			else "Glisser : regarder · Toucher : avancer · Deux doigts : se décaler · Double toucher : tourner autour"
		return
	var keys := ""
	for key: Key in [KEY_W, KEY_A, KEY_S, KEY_D]:
		keys += OS.get_keycode_string(DisplayServer.keyboard_get_label_from_physical(key))
	if keys.length() != 4:
		keys = "ZQSD"
	var moves := "Glisser : tourner · Molette : zoomer · Clic : changer de point · %s : repartir en vol" if orbiting \
		else "Glisser : regarder · %s : se déplacer · Clic : avancer · Double-clic : tourner autour"
	_help_label.text = moves % keys + "\nEspace : lecture · 1–5 : décor · T : prise · C : vue auteur · F : mannequin · O : vol / orbite · R : rave · M : son · P : plein écran" \
		+ (" · V : casque VR" if _vr_button != null and _vr_button.visible else "")


func _format_time(t: float) -> String:
	return ("%.2f" % t).replace(".", ",")


func _escape_bbcode(text: String) -> String:
	return text.replace("[", "[lb]")


# --- Measurement of every decor (--bench) ------------------------------------------------

func _bench_next() -> void:
	_bench_index += 1
	if _bench_index >= _configs.size():
		print("[bench] résumé (qualité %s, échelle 3D %.2f, orbite %d°/s, fenêtre %dx%d, %.0f s par décor) :" % [
			_quality, get_viewport().scaling_3d_scale, BENCH_SPIN, get_viewport().get_visible_rect().size.x,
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


# --- GDGS backend ------------------------------------------------------------------

## The GDGS Auto mode picks its backend from the project setting
## `rendering/renderer/rendering_method`, not from the effective renderer:
## with `--rendering-method mobile` on the command line, Compute would be selected
## on the Mobile renderer (compositing errors). Force Raster as soon as the
## effective renderer is not Forward+, before the (deferred) backend resolution
## by the splat node. Setting changed in memory only.
func _align_backend_with_renderer() -> void:
	const KEY := "gdgs/rendering/backend"
	var setting := str(ProjectSettings.get_setting(KEY, "Auto"))
	if setting == "Auto" and RenderingServer.get_current_rendering_method() != "forward_plus":
		ProjectSettings.set_setting(KEY, "Raster")


## Adapt the rendering to the active GDGS backend.
## - Compute: the GDGS compositor is required; MSAA breaks its compositing,
##   hence FXAA anti-aliasing (post-processing applied after compositing).
## - Raster: the compositor is removed (unneeded passes, depth resolve
##   on Mobile); the splats go through the standard mesh pipeline,
##   compatible with MSAA.
func _configure_backend() -> void:
	var viewport := get_viewport()
	if _instrumentation.get_backend_name() == "Compute":
		viewport.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
	else:
		_world_environment.compositor = null
		viewport.msaa_3d = Viewport.MSAA_2X
