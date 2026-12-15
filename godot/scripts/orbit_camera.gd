extends Camera3D
class_name OrbitCamera

## Navigation camera, modeled on the superspl.at viewer: orbit around the
## mannequin by default, free flight on demand. Same gestures as the web version
## (navigation.mjs).
##
## Flight: drag = look around in place, ZQSD or arrows = move,
##         A / E = down / up, wheel = move forward or backward,
##         click = go to the targeted point, double-click = orbit around that point.
## Orbit:  drag = rotate, wheel = zoom, click = change point,
##         ZQSD = back to flight.
## Right click or pressed wheel: lateral movement. Shift: faster.
## Touch: one finger = drag, two fingers = lateral, pinch = wheel,
## tap = click, double tap = double-click.
##
## Keys read by physical position: ZQSD on AZERTY, WASD on QWERTY.
## Constraint: camera always above the ground.
##
## Predefined poses, set per decor (configure()):
## - author: position and aim of the decor author's camera (superspl.at);
## - default: author position, looking at the mannequin;
## - close: 3 m from the mannequin, on the author camera side, at chest height.

## Switch from flight to orbit and back.
signal mode_changed(orbiting: bool)
## First user gesture, then every following one.
signal user_moved

const KEYS := {
	KEY_W: Vector3.FORWARD, KEY_UP: Vector3.FORWARD, KEY_S: Vector3.BACK, KEY_DOWN: Vector3.BACK,
	KEY_D: Vector3.RIGHT, KEY_RIGHT: Vector3.RIGHT, KEY_A: Vector3.LEFT, KEY_LEFT: Vector3.LEFT,
	KEY_E: Vector3.UP, KEY_Q: Vector3.DOWN,
}
## Maximum drift of a click, in pixels.
const CLICK_SLOP := 6.0
## Height reached when going to a ground point.
const EYE_HEIGHT := 1.5

## Point in front of the camera: rotation center in orbit.
@export var target := Vector3(0.0, 0.9, 0.0)
@export var min_distance := 0.4
@export var max_distance := 60.0
## Maximum distance from the mannequin (m).
@export var max_range := 80.0
## Minimum camera height above the ground.
@export var min_height := 0.15
@export_range(1.0, 89.0) var max_pitch_degrees := 89.0
## Orbit speed, in radians per pixel.
@export var orbit_speed := 0.0045
## Look speed in flight, in radians per pixel, at a 75° field of view.
@export var look_speed := 0.0021
@export var touch_look_speed := 0.0035
## Keyboard movement (m/s) and multiplier with Shift.
@export var fly_speed := 2.5
@export var fly_boost := 3.0
## Forward step per wheel notch in flight (m).
@export var wheel_step := 0.35
## Zoom factor per wheel notch in orbit.
@export var wheel_zoom_step := 1.12
## Maximum vertical field of view of the views facing the mannequin (author
## cameras go up to 100°, which makes the subject look small).
@export var focus_max_fov := 70.0
## Height of the targeted point on the mannequin, above its feet.
@export var focus_height := 0.9

## Interface hit test (screen position -> bool): a touch that
## starts on a button does not drive the camera.
var ui_hit_test: Callable
## Targeted point query: (screen position, callback(Variant)); null = nothing at that spot.
var pick_point: Callable

## True: rotation around `target` (default, as on the web); false: free flight.
var orbiting := true
## Pose requested by the gestures; the displayed image catches up smoothly (_shown_*).
var yaw := 0.0
var pitch := 0.0
var distance := 5.0

var author_position := Vector3(0.0, 1.6, 4.0)
var author_target := Vector3(0.0, 0.9, 0.0)
var author_fov := 75.0
## Ground position of the mannequin and direction it faces (unit, horizontal).
var subject_position := Vector3.ZERO
var subject_forward := Vector3.BACK

var _shown_target := Vector3.ZERO
var _shown_yaw := 0.0
var _shown_pitch := 0.0
var _shown_distance := 5.0
var _velocity := Vector3.ZERO
var _travel: Dictionary = {}  # animated travel in progress

var _button := MOUSE_BUTTON_NONE
var _double := false
var _dragged := 0.0
var _last_point: Variant = null
var _pick_request := 0
var _touches: Dictionary = {}  # index -> position
var _ignored_touches: Dictionary = {}  # index -> true (touch started on the interface)
var _multi_touch := false
var _pinch_distance := 0.0
var _pinch_center := Vector2.ZERO


func _ready() -> void:
	go_to_default()


## Set the poses of a decor (world coordinates).
func configure(p_author_position: Vector3, p_author_target: Vector3, p_author_fov: float,
		p_subject_position: Vector3, p_subject_yaw_deg: float) -> void:
	author_position = p_author_position
	author_target = p_author_target
	author_fov = p_author_fov
	subject_position = p_subject_position
	subject_forward = Basis(Vector3.UP, deg_to_rad(p_subject_yaw_deg)) * Vector3.BACK


func get_focus() -> Vector3:
	return subject_position + Vector3.UP * focus_height


# --- Predefined views ------------------------------------------------------------

## Initial pose: author camera position, looking at the mannequin.
func go_to_default(duration := 0.0) -> void:
	_go(author_position, get_focus(), minf(author_fov, focus_max_fov), duration)


## Exact author camera pose. The targeted point is placed on the line of sight,
## at the mannequin's distance (the author's target can be far away).
func go_to_author(duration := 0.0) -> void:
	var dir := author_target - author_position
	if dir.length() < 1e-4:
		dir = get_focus() - author_position
	dir = dir.normalized()
	var depth := clampf((get_focus() - author_position).dot(dir), min_distance, max_distance)
	_go(author_position, author_position + dir * depth, author_fov, duration)


## Close view: `dist` meters from the mannequin, on the author camera side
## (area clear by construction: the author filmed from this area, whereas
## the front of the mannequin can be a wall). Author camera too close:
## fallback to the mannequin's facing axis.
func go_to_close(dist := 3.0, height := 1.35) -> void:
	var side := author_position - subject_position
	side.y = 0.0
	var reach := side.length()
	var dir := subject_forward
	var d := dist
	if reach > 0.5:
		dir = side / reach
		d = minf(dist, 0.8 * reach)
	var pos := subject_position + dir * maxf(d, min_distance) + Vector3.UP * height
	_go(pos, get_focus(), minf(author_fov, 55.0), 0.0)


## Set the pose from a position and a looked-at point.
func set_from_position(pos: Vector3, tgt: Vector3) -> void:
	_travel = {}
	_velocity = Vector3.ZERO
	_set_goal(pos, tgt)
	_snap()


## Animated travel, or hard cut if `duration` is zero.
func _go(pos: Vector3, tgt: Vector3, to_fov: float, duration: float) -> void:
	_pick_request += 1
	if duration <= 0.0:
		fov = to_fov
		set_from_position(pos, tgt)
		return
	var eye := _shown_eye()
	_velocity = Vector3.ZERO
	_travel = {"t": 0.0, "duration": duration, "from": eye, "to": pos, "fov": fov, "to_fov": to_fov,
		"look": eye - _direction(_shown_yaw, _shown_pitch) * maxf(_shown_distance, 0.5), "to_look": tgt}


func _step_travel(delta: float) -> void:
	var t := minf(1.0, float(_travel["t"]) + delta / float(_travel["duration"]))
	_travel["t"] = t
	# Gaze ahead of the movement: destination visible before reaching it.
	var pos: Vector3 = (_travel["from"] as Vector3).lerp(_travel["to"], smoothstep(0.0, 1.0, t))
	var look: Vector3 = (_travel["look"] as Vector3).lerp(_travel["to_look"], smoothstep(0.0, 0.8, t))
	fov = lerpf(_travel["fov"], _travel["to_fov"], smoothstep(0.0, 1.0, t))
	if t >= 1.0:
		_travel = {}
	if pos.distance_to(look) > 1e-3:
		_set_goal(pos, look)
	_snap()


func _stop_travel() -> void:
	_pick_request += 1
	_travel = {}


# --- Pose ------------------------------------------------------------------------

## Direction from the targeted point to the camera.
func _direction(p_yaw: float, p_pitch: float) -> Vector3:
	return Vector3(cos(p_pitch) * sin(p_yaw), sin(p_pitch), cos(p_pitch) * cos(p_yaw))


func _goal_eye() -> Vector3:
	return target + _direction(yaw, pitch) * distance


func _shown_eye() -> Vector3:
	return _shown_target + _direction(_shown_yaw, _shown_pitch) * _shown_distance


func _set_goal(pos: Vector3, tgt: Vector3) -> void:
	target = tgt
	var offset := pos - tgt
	distance = maxf(offset.length(), 1e-3)
	if orbiting:
		distance = clampf(distance, min_distance, max_distance)
	yaw = atan2(offset.x, offset.z)
	pitch = asin(clampf(offset.y / maxf(offset.length(), 1e-6), -1.0, 1.0))


## Show the requested pose without delay.
func _snap() -> void:
	_constrain()
	_shown_target = target
	_shown_yaw = yaw
	_shown_pitch = pitch
	_shown_distance = distance
	_show_pose()


## Keep the camera above the ground, and the vertical angle and the distance within their bounds.
func _constrain() -> void:
	var limit := deg_to_rad(max_pitch_degrees)
	pitch = clampf(pitch, -limit, limit)
	target = subject_position + (target - subject_position).limit_length(max_range)
	var ground := subject_position.y
	if orbiting:
		target.y = maxf(target.y, ground)
		distance = clampf(distance, min_distance, max_distance)
		var lowest_sin := (ground + min_height - target.y) / distance
		if lowest_sin > -1.0:
			pitch = maxf(pitch, asin(clampf(lowest_sin, -1.0, 1.0)))
	else:
		target.y += maxf(0.0, ground + min_height - _goal_eye().y)


func _show_pose() -> void:
	var eye := _shown_eye()
	eye.y = maxf(eye.y, subject_position.y + min_height)
	var dir := _direction(_shown_yaw, _shown_pitch)
	look_at_from_position(eye, eye - dir, Vector3.UP)


func _process(delta: float) -> void:
	delta = minf(delta, 0.1)
	var wanted := _read_keys()
	if wanted != Vector3.ZERO:
		_stop_travel()
		set_orbiting(false)
		user_moved.emit()
	_velocity = _velocity.lerp(wanted, 1.0 - exp(-8.0 * delta))
	if wanted == Vector3.ZERO and _velocity.length() < 0.003:
		_velocity = Vector3.ZERO
	if not _travel.is_empty():
		_step_travel(delta)
		return
	if not orbiting and _velocity != Vector3.ZERO:
		# Forward and sideways follow the gaze; up and down stay vertical.
		var b := global_transform.basis
		target += (b.x * _velocity.x + b.z * _velocity.z + Vector3.UP * _velocity.y) * delta
	_constrain()
	var k := 1.0 - exp(-18.0 * delta)
	var eye := _shown_eye().lerp(_goal_eye(), k)
	_shown_yaw = lerp_angle(_shown_yaw, yaw, k)
	_shown_pitch = lerpf(_shown_pitch, pitch, k)
	_shown_distance = lerpf(_shown_distance, distance, k)
	if orbiting:
		_shown_target = _shown_target.lerp(target, k)
	else:
		_shown_target = eye - _direction(_shown_yaw, _shown_pitch) * _shown_distance
	_show_pose()


## Movement requested with the keyboard (m/s), in the camera frame.
func _read_keys() -> Vector3:
	if Input.is_key_pressed(KEY_CTRL) or Input.is_key_pressed(KEY_ALT) or Input.is_key_pressed(KEY_META):
		return Vector3.ZERO
	var wanted := Vector3.ZERO
	# Arrows left to a focused slider (timeline: previous / next frame), as on the web.
	var slider_focused := get_viewport().gui_get_focus_owner() is Range
	for key: Key in KEYS:
		if slider_focused and key in [KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT]:
			continue
		if Input.is_physical_key_pressed(key):
			wanted += KEYS[key]
	return wanted.normalized() * fly_speed * (fly_boost if Input.is_key_pressed(KEY_SHIFT) else 1.0)


# --- Movements --------------------------------------------------------------------

## Switch from flight to orbit and back, without moving the image.
func set_orbiting(value: bool) -> void:
	if value == orbiting:
		return
	orbiting = value
	mode_changed.emit(value)


## Orbit around a point: the gaze settles on it, then the orbit takes over.
func orbit_around(point: Vector3) -> void:
	var eye := _shown_eye()
	var away := eye - point
	if away.length() < 1e-3:
		return
	set_orbiting(true)
	_go(point + away.normalized() * maxf(away.length(), min_distance), point, fov, 0.6)


## Button and O key: orbit around the mannequin, or back to flight.
func toggle_mode() -> void:
	if orbiting:
		_stop_travel()
		set_orbiting(false)
	else:
		orbit_around(get_focus())


## Go toward a decor point: walk there if it is on the ground, otherwise approach it.
func approach(point: Vector3) -> void:
	var eye := _shown_eye()
	var goal: Vector3
	var look := point
	if point.y < subject_position.y + 0.25:
		# Ground: move at eye height, horizontal gaze in the walking direction,
		# stop one step before to keep the targeted point in view.
		var heading := Vector3(point.x - eye.x, 0.0, point.z - eye.z)
		var reach := heading.length()
		if reach < 0.3:
			return
		heading /= reach
		goal = eye + heading * maxf(reach - 0.6, 0.5 * reach)
		goal.y = subject_position.y + EYE_HEIGHT
		look = goal + heading * 2.0 + Vector3.DOWN * 0.2
	else:
		var gap := eye.distance_to(point)
		if gap < 1e-3:
			return
		var standoff := clampf(0.75 / tan(deg_to_rad(fov) * 0.5), 0.75, 4.0)
		goal = point + (eye - point) / gap * minf(standoff, gap)
	_go(goal, look, fov, clampf(eye.distance_to(goal) / 3.5, 0.7, 4.0))


## Drag: rotate around the point, or look around in place. In flight, the mouse
## steers the gaze; the finger pulls the image, like a photo.
func drag(delta_pixels: Vector2, touch := false) -> void:
	if orbiting:
		yaw -= delta_pixels.x * orbit_speed
		pitch += delta_pixels.y * orbit_speed
		return
	var eye := _goal_eye()
	var speed := (-touch_look_speed if touch else look_speed) * fov / 75.0
	var limit := deg_to_rad(max_pitch_degrees)
	yaw -= delta_pixels.x * speed
	pitch = clampf(pitch + delta_pixels.y * speed, -limit, limit)
	target = eye - _direction(yaw, pitch) * distance


## Rotate around the target by a given angle (radians), without delay.
func turn(yaw_delta: float) -> void:
	yaw += yaw_delta
	_snap()


## Lateral movement; the targeted point follows the pointer.
func pan(delta_pixels: Vector2) -> void:
	var viewport_height := maxf(1.0, get_viewport().get_visible_rect().size.y)
	var depth := maxf(_shown_distance if orbiting else minf(_shown_distance, 6.0), 1.0)
	var world_per_pixel := 2.0 * depth * tan(deg_to_rad(fov) * 0.5) / viewport_height
	var b := global_transform.basis
	target += (-b.x * delta_pixels.x + b.y * delta_pixels.y) * world_per_pixel


## Wheel and pinch: move forward in flight (m), zoom in orbit (factor).
func advance(metres: float, factor: float) -> void:
	if orbiting:
		distance *= factor
	else:
		target -= global_transform.basis.z * metres


## Click or short tap: query the targeted point, then go there or orbit around it.
func _click(pos: Vector2, double: bool) -> void:
	if double and _last_point != null:
		# Point of the first click: the camera may have started moving since then.
		orbit_around(_last_point)
		return
	if not pick_point.is_valid():
		return
	_pick_request += 1
	var request := _pick_request
	_last_point = null
	pick_point.call(pos, func(point: Variant) -> void:
		if point == null or request != _pick_request:
			return
		_last_point = point
		if double or orbiting:
			orbit_around(point)
		else:
			approach(point))


# --- Gestures ------------------------------------------------------------------------

func _unhandled_input(event: InputEvent) -> void:
	# Clicks emulated from touch are handled by the touch gestures.
	if event is InputEventMouse and event.device == InputEvent.DEVICE_ID_EMULATION:
		return
	if event is InputEventMouseButton:
		_on_mouse_button(event)
	elif event is InputEventMouseMotion:
		if _button != MOUSE_BUTTON_NONE and _has_dragged(event.relative):
			if _button == MOUSE_BUTTON_LEFT:
				drag(event.relative)
			else:
				pan(event.relative)
			get_viewport().set_input_as_handled()
	elif event is InputEventScreenTouch:
		_on_touch(event)
	elif event is InputEventScreenDrag:
		_on_drag(event)
	elif event is InputEventMagnifyGesture:
		_stop_travel()
		advance((event.factor - 1.0) * 3.0, 1.0 / maxf(event.factor, 0.01))
	elif event is InputEventPanGesture:
		_stop_travel()
		advance(-event.delta.y * 0.2, exp(event.delta.y * 0.1))


## True as soon as the pointer has left the click area; interrupts the travel in progress.
func _has_dragged(relative: Vector2) -> bool:
	var before := _dragged
	_dragged += absf(relative.x) + absf(relative.y)
	if _dragged < CLICK_SLOP:
		return false
	if before < CLICK_SLOP:
		_stop_travel()
		user_moved.emit()
	return true


func _on_mouse_button(event: InputEventMouseButton) -> void:
	match event.button_index:
		MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE:
			if event.pressed:
				_button = event.button_index
				_double = event.double_click
				_dragged = 0.0
			elif event.button_index == _button:
				_button = MOUSE_BUTTON_NONE
				if event.button_index == MOUSE_BUTTON_LEFT and _dragged < CLICK_SLOP:
					user_moved.emit()
					_click(event.position, _double)
		MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN:
			if event.pressed:
				var up := event.button_index == MOUSE_BUTTON_WHEEL_UP
				_stop_travel()
				user_moved.emit()
				advance(wheel_step if up else -wheel_step, 1.0 / wheel_zoom_step if up else wheel_zoom_step)
		_:
			return
	get_viewport().set_input_as_handled()


func _on_touch(event: InputEventScreenTouch) -> void:
	if event.pressed:
		if ui_hit_test.is_valid() and bool(ui_hit_test.call(event.position)):
			_ignored_touches[event.index] = true
			return
		if _touches.is_empty():
			_dragged = 0.0
			_multi_touch = false
			_double = event.double_tap
		_touches[event.index] = event.position
		_multi_touch = _multi_touch or _touches.size() > 1
	else:
		_ignored_touches.erase(event.index)
		if _touches.erase(event.index) and _touches.is_empty() and not _multi_touch \
				and _dragged < CLICK_SLOP and not event.canceled:
			user_moved.emit()
			_click(event.position, _double)
	_reset_pinch()


func _on_drag(event: InputEventScreenDrag) -> void:
	if not _touches.has(event.index):
		return
	_touches[event.index] = event.position
	if not _has_dragged(event.relative):
		return
	if _touches.size() >= 2:
		var pts := _first_two_touches()
		var center := (pts[0] + pts[1]) * 0.5
		var spread := pts[0].distance_to(pts[1])
		if _pinch_distance > 1.0 and spread > 1.0:
			advance((spread - _pinch_distance) * 0.008, _pinch_distance / spread)
		pan(center - _pinch_center)
		_pinch_distance = spread
		_pinch_center = center
	elif not _multi_touch:
		# Finger remaining after a two-finger gesture: ignored, avoids a jump of the gaze.
		drag(event.relative, true)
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
