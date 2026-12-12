extends Camera3D
class_name OrbitCamera

## Caméra orbitale autour d'une cible.
##
## Souris : clic gauche pour orbiter, clic droit ou molette appuyée pour le
## déplacement latéral (pan), molette pour le zoom.
## Tactile : un doigt pour orbiter, deux doigts pour le pan, pincer pour zoomer.
## Pavé tactile : geste de pincement pour zoomer, défilement à deux doigts pour orbiter.
## Contraintes : distance bornée, caméra toujours au-dessus du sol (y = 0).
##
## Poses prédéfinies, renseignées par décor (configure()) :
## - auteur : position et visée de la caméra de l'auteur du décor (superspl.at) ;
## - défaut : position de l'auteur, regard vers le mannequin ;
## - rapprochée : à 3 m du mannequin, du côté de la caméra auteur, à hauteur de buste.

## Cible de l'orbite.
@export var target := Vector3(0.0, 0.9, 0.0)
@export var min_distance := 0.6
@export var max_distance := 40.0
## Hauteur minimale de la caméra au-dessus du sol.
@export var min_height := 0.12
## Hauteur minimale de la cible (le pan ne l'enfonce pas sous le sol).
@export var min_target_height := 0.0
@export_range(1.0, 89.0) var max_pitch_degrees := 85.0
## Vitesse d'orbite, en radians par pixel.
@export var orbit_speed := 0.006
## Facteur de zoom par cran de molette.
@export var wheel_zoom_step := 1.12
## Champ vertical maximal des vues tournées vers le mannequin (les caméras
## d'auteur vont jusqu'à 100°, ce qui rapetisse le sujet).
@export var focus_max_fov := 70.0
## Hauteur du point visé sur le mannequin, au-dessus de ses pieds.
@export var focus_height := 0.9

## Test de recouvrement de l'interface (position écran -> bool) : un toucher qui
## commence sur un bouton ne pilote pas la caméra.
var ui_hit_test: Callable

var yaw := 0.0
var pitch := 0.0
var distance := 5.0

var author_position := Vector3(0.0, 1.6, 4.0)
var author_target := Vector3(0.0, 0.9, 0.0)
var author_fov := 75.0
## Position au sol du mannequin et direction de son regard (unitaire, horizontale).
var subject_position := Vector3.ZERO
var subject_forward := Vector3.BACK

var _orbiting := false
var _panning := false
var _touches: Dictionary = {}  # index -> position
var _ignored_touches: Dictionary = {}  # index -> true (toucher commencé sur l'interface)
var _pinch_distance := 0.0
var _pinch_center := Vector2.ZERO


func _ready() -> void:
	go_to_default()


## Renseigner les poses d'un décor (coordonnées monde).
func configure(p_author_position: Vector3, p_author_target: Vector3, p_author_fov: float,
		p_subject_position: Vector3, p_subject_yaw_deg: float) -> void:
	author_position = p_author_position
	author_target = p_author_target
	author_fov = p_author_fov
	subject_position = p_subject_position
	subject_forward = Basis(Vector3.UP, deg_to_rad(p_subject_yaw_deg)) * Vector3.BACK


func get_focus() -> Vector3:
	return subject_position + Vector3.UP * focus_height


## Pose initiale : position de la caméra auteur, regard vers le mannequin.
func go_to_default() -> void:
	fov = minf(author_fov, focus_max_fov)
	set_from_position(author_position, get_focus())


## Pose exacte de la caméra auteur. Le pivot d'orbite est placé sur l'axe de
## visée, à la distance du mannequin (la cible de l'auteur peut être lointaine).
func go_to_author() -> void:
	fov = author_fov
	var dir := author_target - author_position
	if dir.length() < 1e-4:
		dir = get_focus() - author_position
	dir = dir.normalized()
	var depth := clampf((get_focus() - author_position).dot(dir), min_distance, max_distance)
	set_from_position(author_position, author_position + dir * depth)


## Vue rapprochée : à `dist` mètres du mannequin, du côté de la caméra auteur
## (zone dégagée par construction : l'auteur a filmé depuis cette zone, alors
## que le devant du mannequin peut être un mur). Caméra auteur trop proche :
## repli sur l'axe du regard du mannequin.
func go_to_close(dist := 3.0, height := 1.35) -> void:
	fov = minf(author_fov, 55.0)
	var side := author_position - subject_position
	side.y = 0.0
	var reach := side.length()
	var dir := subject_forward
	var d := dist
	if reach > 0.5:
		dir = side / reach
		d = minf(dist, 0.8 * reach)
	var pos := subject_position + dir * maxf(d, min_distance) + Vector3.UP * height
	set_from_position(pos, get_focus())


## Définir l'orbite à partir d'une position et d'une cible.
func set_from_position(pos: Vector3, tgt: Vector3) -> void:
	target = tgt
	var offset := pos - tgt
	distance = clampf(offset.length(), min_distance, max_distance)
	yaw = atan2(offset.x, offset.z)
	pitch = asin(clampf(offset.y / maxf(offset.length(), 1e-6), -1.0, 1.0))
	_apply()


func _apply() -> void:
	target.y = maxf(target.y, min_target_height)
	distance = clampf(distance, min_distance, max_distance)
	var limit := deg_to_rad(max_pitch_degrees)
	pitch = clampf(pitch, -limit, limit)
	# Interdire de passer sous le sol : borne basse de l'élévation.
	var lowest_sin := (min_height - target.y) / distance
	if lowest_sin > -1.0:
		pitch = maxf(pitch, asin(clampf(lowest_sin, -1.0, 1.0)))
	var dir := Vector3(cos(pitch) * sin(yaw), sin(pitch), cos(pitch) * cos(yaw))
	var pos := target + dir * distance
	look_at_from_position(pos, target, Vector3.UP)


func orbit(delta_pixels: Vector2) -> void:
	yaw -= delta_pixels.x * orbit_speed
	pitch += delta_pixels.y * orbit_speed
	_apply()


## Tourner autour de la cible d'un angle donné (radians).
func turn(yaw_delta: float) -> void:
	yaw += yaw_delta
	_apply()


## Déplacer la cible dans le plan de l'image ; le point visé suit le pointeur.
func pan(delta_pixels: Vector2) -> void:
	var viewport_height := maxf(1.0, get_viewport().get_visible_rect().size.y)
	var world_per_pixel := 2.0 * distance * tan(deg_to_rad(fov) * 0.5) / viewport_height
	var b := global_transform.basis
	target += (-b.x * delta_pixels.x + b.y * delta_pixels.y) * world_per_pixel
	_apply()


func zoom(factor: float) -> void:
	distance *= factor
	_apply()


func _unhandled_input(event: InputEvent) -> void:
	# Les clics émulés depuis le tactile sont traités par les gestes tactiles.
	if event is InputEventMouse and event.device == InputEvent.DEVICE_ID_EMULATION:
		return
	if event is InputEventMouseButton:
		_on_mouse_button(event)
	elif event is InputEventMouseMotion:
		if _orbiting:
			orbit(event.relative)
			get_viewport().set_input_as_handled()
		elif _panning:
			pan(event.relative)
			get_viewport().set_input_as_handled()
	elif event is InputEventScreenTouch:
		_on_touch(event)
	elif event is InputEventScreenDrag:
		_on_drag(event)
	elif event is InputEventMagnifyGesture:
		zoom(1.0 / maxf(event.factor, 0.01))
	elif event is InputEventPanGesture:
		orbit(event.delta * 8.0)


func _on_mouse_button(event: InputEventMouseButton) -> void:
	match event.button_index:
		MOUSE_BUTTON_LEFT:
			_orbiting = event.pressed
		MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE:
			_panning = event.pressed
		MOUSE_BUTTON_WHEEL_UP:
			if event.pressed:
				zoom(1.0 / wheel_zoom_step)
		MOUSE_BUTTON_WHEEL_DOWN:
			if event.pressed:
				zoom(wheel_zoom_step)
		_:
			return
	get_viewport().set_input_as_handled()


func _on_touch(event: InputEventScreenTouch) -> void:
	if event.pressed:
		if ui_hit_test.is_valid() and bool(ui_hit_test.call(event.position)):
			_ignored_touches[event.index] = true
			return
		_touches[event.index] = event.position
	else:
		_ignored_touches.erase(event.index)
		_touches.erase(event.index)
	_reset_pinch()


func _on_drag(event: InputEventScreenDrag) -> void:
	if not _touches.has(event.index):
		return
	_touches[event.index] = event.position
	if _touches.size() == 1:
		orbit(event.relative)
	elif _touches.size() >= 2:
		var pts := _first_two_touches()
		var center := (pts[0] + pts[1]) * 0.5
		var spread := pts[0].distance_to(pts[1])
		if _pinch_distance > 1.0 and spread > 1.0:
			zoom(_pinch_distance / spread)
		pan(center - _pinch_center)
		_pinch_distance = spread
		_pinch_center = center
	get_viewport().set_input_as_handled()


func _reset_pinch() -> void:
	if _touches.size() >= 2:
		var pts := _first_two_touches()
		_pinch_center = (pts[0] + pts[1]) * 0.5
		_pinch_distance = pts[0].distance_to(pts[1])
	else:
		_pinch_distance = 0.0


func _first_two_touches() -> Array[Vector2]:
	var keys := _touches.keys()
	keys.sort()
	return [_touches[keys[0]], _touches[keys[1]]]
