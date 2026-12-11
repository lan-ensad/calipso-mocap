extends Camera3D
class_name OrbitCamera

## Caméra orbitale autour d'une cible.
##
## Souris : clic gauche pour orbiter, clic droit ou molette appuyée pour le
## déplacement latéral (pan), molette pour le zoom.
## Tactile : un doigt pour orbiter, deux doigts pour le pan, pincer pour zoomer.
## Pavé tactile : geste de pincement pour zoomer, défilement à deux doigts pour orbiter.
## Contraintes : distance bornée, caméra toujours au-dessus du sol (y = 0).

## Cible de l'orbite.
@export var target := Vector3(0.0, 0.9, 0.0)
@export var min_distance := 0.6
@export var max_distance := 30.0
## Hauteur minimale de la caméra au-dessus du sol.
@export var min_height := 0.12
## Hauteur minimale de la cible (le pan ne l'enfonce pas sous le sol).
@export var min_target_height := 0.0
@export_range(1.0, 89.0) var max_pitch_degrees := 85.0
## Vitesse d'orbite, en radians par pixel.
@export var orbit_speed := 0.006
## Facteur de zoom par cran de molette.
@export var wheel_zoom_step := 1.12

@export_group("Caméra auteur")
## Marqueurs de la caméra de l'auteur (superspl.at), placés dans le repère du
## décor : la pose suit ainsi l'échelle appliquée au décor.
@export var author_camera: Node3D
@export var author_target: Node3D
@export var author_fov := 75.0
## Cible de la pose initiale (mannequin), vue depuis la position auteur.
@export var default_target := Vector3(0.0, 0.9, 0.0)

var yaw := 0.0
var pitch := 0.0
var distance := 5.0

var _orbiting := false
var _panning := false
var _touches: Dictionary = {}  # index -> position
var _pinch_distance := 0.0
var _pinch_center := Vector2.ZERO


func _ready() -> void:
	go_to_default()


## Pose initiale : position de la caméra auteur, regard vers le mannequin.
func go_to_default() -> void:
	fov = author_fov
	set_from_position(_author_position(), default_target)


## Pose exacte de la caméra auteur.
func go_to_author() -> void:
	fov = author_fov
	var tgt := author_target.global_position if author_target != null else default_target
	set_from_position(_author_position(), tgt)


func _author_position() -> Vector3:
	if author_camera != null:
		return author_camera.global_position
	return global_position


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
		_touches[event.index] = event.position
	else:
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
