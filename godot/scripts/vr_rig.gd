extends XROrigin3D
class_name VrRig

## Head-mounted display mode (OpenXR): HTC Vive or Valve Index through SteamVR,
## Quest through Link or Air Link, any headset with an OpenXR runtime on the PC.
## XR origin on the decor floor, head camera, two controllers with a minimal
## model, help and status labels shown in the headset.
##
## Launch: `--xr-mode on` on the command line (Godot option, before `--`), or
## the "VR" button, which relaunches the application that way: OpenXR can only
## start with the application (Vulkan extensions chosen at device creation).
## `--xr-simule` (after `--`): stereo rendering in the window, without a
## headset (Godot's "Native mobile" interface), to test the two views.
##
## Controllers (Godot's default OpenXR action map, any controller profile):
##   left touchpad or stick: walk (head direction);
##   right touchpad or stick, to the side: turn by SNAP_TURN_DEG;
##   right trigger: play / pause; right grip: next take;
##   left grip: next decor; left trigger: rave;
##   menu (or B / Y): back in front of the mannequin, help shown again.

signal play_pause_requested
signal next_take_requested
signal next_decor_requested
signal rave_requested

const WALK_SPEED := 1.2
const DEAD_ZONE := 0.2
const SNAP_TURN_DEG := 30.0
const SNAP_THRESHOLD := 0.7
const SNAP_RELEASE := 0.3
## Distance between the visitor and the mannequin when placed (m).
const VIEW_DISTANCE := 2.2
const STATUS_DURATION := 4.0
const HELP_DURATION := 30.0
const HELP_TEXT := "Pavé (ou stick) gauche : marcher\nBord du pavé droit : tourner\n" \
	+ "Gâchette droite : lecture / pause\nPoignée droite : prise suivante\n" \
	+ "Poignée gauche : décor suivant\nGâchette gauche : rave\nMenu : revenir devant le mannequin"

var camera: XRCamera3D
var _left: XRController3D
var _right: XRController3D
var _help: Label3D
var _status: Label3D
var _help_until := 0
var _status_until := 0
var _snap_armed := true
## Spot (floor) and look target of the last placement, kept for the menu button.
var _spot := Vector3.ZERO
var _look_at := Vector3.FORWARD
var _placed := false
## Placement waits for the first tracked head pose (play area offset).
var _recenter_pending := false


## True if OpenXR started with the application (--xr-mode on, runtime and
## headset available).
static func is_openxr_active() -> bool:
	var xr := XRServer.find_interface("OpenXR")
	return xr != null and xr.is_initialized()


## True if the headset was requested on the command line (--xr-mode on).
static func was_requested() -> bool:
	var args := OS.get_cmdline_args()
	var index := args.find("--xr-mode")
	return index >= 0 and index + 1 < args.size() and args[index + 1] == "on"


## Stereo rendering in the window without a headset (development test).
static func start_simulation() -> bool:
	var mobile := XRServer.find_interface("Native mobile")
	if mobile == null or not (mobile.is_initialized() or mobile.initialize()):
		return false
	XRServer.primary_interface = mobile
	return true


func _ready() -> void:
	camera = XRCamera3D.new()
	camera.name = "Head"
	camera.near = 0.05
	add_child(camera)
	_left = _make_controller("left_hand")
	_right = _make_controller("right_hand")
	_left.button_pressed.connect(_on_left_button)
	_right.button_pressed.connect(_on_right_button)

	_help = _make_label(HELP_TEXT, 28, 0.001)
	_help.position = Vector3(0.0, 0.12, 0.0)
	_left.add_child(_help)
	# Text about 6 cm high at 1.2 m: readable without filling the view.
	_status = _make_label("", 40, 0.0015)
	_status.position = Vector3(0.0, -0.25, -1.2)
	_status.visible = false
	camera.add_child(_status)
	_help_until = Time.get_ticks_msec() + int(HELP_DURATION * 1000.0)

	var openxr := XRServer.find_interface("OpenXR")
	if openxr != null and openxr.has_signal("pose_recentered"):
		openxr.pose_recentered.connect(recenter)


## Place the visitor (head) on the floor at `spot`, looking toward `look_at`.
func place(spot: Vector3, look_at: Vector3) -> void:
	_spot = spot
	_look_at = look_at
	_placed = true
	_recenter_pending = true


## Back to the last placement, whatever the position in the play area.
func recenter() -> void:
	if not _placed:
		return
	var head := camera.transform  # in the origin's space
	var head_forward := -head.basis.z
	var head_yaw := atan2(-head_forward.x, -head_forward.z)
	var wanted := _look_at - _spot
	var wanted_yaw := atan2(-wanted.x, -wanted.z)
	var turn := Basis(Vector3.UP, wanted_yaw - head_yaw)
	var origin := _spot - turn * Vector3(head.origin.x, 0.0, head.origin.z)
	origin.y = _spot.y
	global_transform = Transform3D(turn, origin)
	_recenter_pending = false


## Short message in front of the visitor (decor, take, loading).
func show_status(text: String) -> void:
	_status.text = text
	_status.visible = true
	_status_until = Time.get_ticks_msec() + int(STATUS_DURATION * 1000.0)


func _process(delta: float) -> void:
	var now := Time.get_ticks_msec()
	if _status.visible and now > _status_until:
		_status.visible = false
	_help.visible = now < _help_until
	# Head pose in the play area known from the first tracked frame on
	# (immediately with the simulation, which has no tracking).
	var xr := XRServer.primary_interface
	if _recenter_pending and (xr == null or xr.get_name() != "OpenXR" or camera.get_has_tracking_data()):
		recenter()

	var walk := _left.get_vector2("primary")
	if walk.length() > DEAD_ZONE:
		var forward := -camera.global_transform.basis.z
		forward.y = 0.0
		var side := camera.global_transform.basis.x
		side.y = 0.0
		if forward.length() > 0.01 and side.length() > 0.01:
			global_position += (forward.normalized() * walk.y + side.normalized() * walk.x) * WALK_SPEED * delta

	var turn := _right.get_vector2("primary").x
	if _snap_armed and absf(turn) > SNAP_THRESHOLD:
		_snap_armed = false
		_turn_around_head(-signf(turn) * deg_to_rad(SNAP_TURN_DEG))
	elif absf(turn) < SNAP_RELEASE:
		_snap_armed = true


func _turn_around_head(angle: float) -> void:
	var pivot := camera.global_position
	var t := global_transform
	t.origin -= pivot
	t = t.rotated(Vector3.UP, angle)
	t.origin += pivot
	global_transform = t


func _on_left_button(action: String) -> void:
	match action:
		"grip_click":
			next_decor_requested.emit()
		"trigger_click":
			rave_requested.emit()
		"menu_button", "by_button":
			_menu()


func _on_right_button(action: String) -> void:
	match action:
		"trigger_click":
			play_pause_requested.emit()
		"grip_click":
			next_take_requested.emit()
		"menu_button", "by_button":
			_menu()


func _menu() -> void:
	recenter()
	_help_until = Time.get_ticks_msec() + int(HELP_DURATION * 1000.0)


func _make_controller(tracker: String) -> XRController3D:
	var controller := XRController3D.new()
	controller.name = tracker.capitalize().replace(" ", "")
	controller.tracker = tracker
	controller.pose = &"aim"
	# Hidden until tracked: an untracked controller would sit at the origin.
	controller.show_when_tracked = true
	var body := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = Vector3(0.035, 0.035, 0.14)
	body.mesh = mesh
	body.position = Vector3(0.0, 0.0, 0.05)
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.15, 0.15, 0.17)
	material.roughness = 0.6
	body.material_override = material
	body.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	controller.add_child(body)
	add_child(controller)
	return controller


func _make_label(text: String, font_size: int, pixel_size: float) -> Label3D:
	var label := Label3D.new()
	label.text = text
	label.font_size = font_size
	label.pixel_size = pixel_size
	label.outline_size = 8
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.render_priority = 10
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.modulate = Color(1.0, 1.0, 1.0, 0.95)
	return label
