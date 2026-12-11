extends Node3D

## Scène de test : décor gaussian splatting, mannequin animé, ombre portée,
## interface lecture/pause et caméra orbitale.
##
## Alignement du décor (nœud Garden/Decor) :
## - base = rotation de 180° autour de Z : données 3DGS brutes (Y vers le bas)
##   vers le repère du visualiseur superspl.at (Y vers le haut) ;
## - origine = R·c + o, avec c = barycentre des positions brutes
##   (0.245456, -7.113723, -1.1529), retiré par l'import GDGS, et
##   o = (1.1761, -6.0622, 1.1628), décalage qui pose le sol en y = 0 ;
## - Garden porte une échelle uniforme de 0,6 : les unités de la
##   reconstruction ne sont pas métriques (estimation d'après la hauteur de la
##   caméra auteur et la taille des plantes). Les marqueurs de la caméra auteur
##   sont enfants de Garden et suivent cette échelle.
##
## Options de ligne de commande (après `--`, lues via l'instrumentation) :
##   --cam=author|default  pose de départ de la caméra ;
##   --play                lancer l'animation au démarrage ;
##   --hide-ui             masquer l'interface (captures de comparaison) ;
##   --spin=<deg/s>        orbite automatique (mesures en mouvement).

var _spin_speed := 0.0

@onready var _instrumentation: Instrumentation = $Instrumentation
@onready var _mannequin: Mannequin = $Mannequin
@onready var _camera: OrbitCamera = $OrbitCamera
@onready var _world_environment: WorldEnvironment = $WorldEnvironment
@onready var _ui: CanvasLayer = $UI
@onready var _play_button: PlayPauseButton = $UI/Root/PlayPause
@onready var _author_button: Button = $UI/Root/AuthorView
@onready var _help_label: Label = $UI/Root/Help


func _enter_tree() -> void:
	_align_backend_with_renderer()


func _ready() -> void:
	_configure_backend()

	_mannequin.playing_changed.connect(func(p: bool) -> void: _play_button.playing = p)
	_play_button.pressed.connect(_mannequin.toggle)
	_author_button.pressed.connect(_camera.go_to_author)
	_play_button.playing = _mannequin.is_playing()

	if DisplayServer.is_touchscreen_available():
		_help_label.text = "1 doigt : orbiter · 2 doigts : déplacer · pincer : zoomer"

	match str(_instrumentation.get_option("cam", "default")):
		"author":
			_camera.go_to_author()
		_:
			_camera.go_to_default()
	if _instrumentation.has_flag("play"):
		_mannequin.play()
	if _instrumentation.has_flag("hide-ui"):
		_ui.visible = false
	_spin_speed = deg_to_rad(float(_instrumentation.get_option("spin", 0.0)))


func _process(delta: float) -> void:
	if _spin_speed != 0.0:
		_camera.turn(_spin_speed * delta)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_SPACE:
				_mannequin.toggle()
				get_viewport().set_input_as_handled()
			KEY_C:
				_camera.go_to_author()
				get_viewport().set_input_as_handled()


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
