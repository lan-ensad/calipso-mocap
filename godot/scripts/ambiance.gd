extends Node3D
class_name Ambiance

## Scene ambiance: exposure, hue and "rave party" mode.
##
## Exposure and hue: Environment image adjustments, hence identical for
## the decor and the mannequin. Formulas shared with web/src/ambiance.mjs.
##
## Rave: four moving spotlights (SpotLight3D) for the mannequin, their
## beams, and rave_screen.gdshader for the decor, which needs the GDGS
## depth: Forward+ renderer only (is_rave_available).
## Lights synced to the music while it plays (musique.gd).
## Safety (photosensitive epilepsy): gentle pulsing at 2.2 Hz, below the limit
## of 3 flashes per second, no strobe; --calme option: without pulsing.

const BPM := Musique.BPM
const LAMPS := 4
const LAMP_HEIGHT := 2.45
const LAMP_RADIUS := 1.9
const SWEEP := 1.25
const TRACK_ANGLE := 27.0
const SWEEP_ANGLE := 17.0
## Light outside the beams (sRGB) and kept share of the mannequin's ambient light.
const BASE := Vector3(0.15, 0.10, 0.22)
const AMBIENT_SHARE := 0.04
## Render layer reserved for the decor quad and its shadow-carrying lights.
const WASH_LAYER := 1 << 19
const CARRIER_COLORS: Array[Color] = [Color.RED, Color.GREEN, Color.BLUE, Color.WHITE]

var exposure := 0.0
var hue := 0.0
var strength := 0.0
var rave := false
var calm := false
## Music clock, optional.
var music: Musique

var _environment: Environment
var _sun: Light3D
var _screen_shadow: ScreenShadow
var _subject := Vector3.ZERO
var _ambient_energy := 1.0
var _time := 0.0
var _lamps: Array[SpotLight3D] = []
var _beams: Array[MeshInstance3D] = []
var _carriers: Array[DirectionalLight3D] = []
var _wash: MeshInstance3D
var _wash_material := ShaderMaterial.new()
var _ramp := GradientTexture1D.new()


func setup(environment: Environment, sun: Light3D, screen_shadow: ScreenShadow) -> void:
	_environment = environment
	_sun = sun
	_screen_shadow = screen_shadow
	_ramp.gradient = Gradient.new()
	_ramp.width = 256


static func is_rave_available() -> bool:
	return RenderingServer.get_current_rendering_method() == "forward_plus"


## Call for each decor: mannequin feet, energy of the decor ambient light.
func configure(subject: Vector3, ambient_energy: float) -> void:
	_subject = subject
	_ambient_energy = ambient_energy
	apply()


## Saturated hue (0 to 1, cyclic) -> RGB.
static func hue_to_rgb(h: float) -> Vector3:
	var out := Vector3.ZERO
	for i in 3:
		out[i] = clampf(absf(fposmod(h + [0.0, 2.0 / 3.0, 1.0 / 3.0][i], 1.0) * 6.0 - 3.0) - 1.0, 0.0, 1.0)
	return out


## Apply exposure, hue and rave state.
func apply() -> void:
	var tint := Vector3.ONE + (hue_to_rgb(hue / 360.0) - Vector3.ONE) * 0.8 * strength
	var lum := tint.dot(Vector3(0.2126, 0.7152, 0.0722))
	# Brightness partly compensated, as on the web (sRGB -> linear factor).
	_environment.tonemap_exposure = pow(2.0, exposure) * pow(lum, -0.4 * 2.2)
	_ramp.gradient.set_color(0, Color.BLACK)
	_ramp.gradient.set_color(1, Color(tint.x, tint.y, tint.z))
	_environment.adjustment_enabled = strength > 0.0
	_environment.adjustment_color_correction = _ramp if strength > 0.0 else null

	rave = rave and is_rave_available()
	_sun.visible = not rave
	_screen_shadow.suspended = rave
	_environment.ambient_light_energy = _ambient_energy * (AMBIENT_SHARE if rave else 1.0)
	# Ambient light taken from a panorama: set by the background energy, not by the previous line.
	_environment.background_energy_multiplier = AMBIENT_SHARE if rave else 1.0
	if rave and _lamps.is_empty():
		_build()
	for node in _lamps:
		node.visible = rave
	for node in _beams:
		node.visible = rave
	for node in _carriers:
		node.visible = rave
	if _wash != null and not rave:
		_wash.visible = false


func _build() -> void:
	_wash = MeshInstance3D.new()
	_wash.mesh = QuadMesh.new()
	_wash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_wash.extra_cull_margin = 16384.0
	_wash.layers = WASH_LAYER
	_wash_material.shader = preload("res://shaders/rave_screen.gdshader")
	_wash_material.render_priority = 2
	_wash.material_override = _wash_material
	add_child(_wash)
	var cone := CylinderMesh.new()
	cone.top_radius = 0.0
	cone.bottom_radius = 1.0
	cone.height = 1.0
	cone.radial_segments = 32
	for i in LAMPS:
		var lamp := SpotLight3D.new()
		lamp.spot_range = 14.0
		lamp.spot_attenuation = 0.35
		lamp.spot_angle_attenuation = 0.6
		lamp.spot_angle = TRACK_ANGLE if i % 2 == 0 else SWEEP_ANGLE
		lamp.shadow_enabled = i % 2 == 0
		lamp.shadow_blur = 1.5
		lamp.light_cull_mask = 0xFFFFF & ~WASH_LAYER
		add_child(lamp)
		_lamps.append(lamp)
		var carrier := DirectionalLight3D.new()
		carrier.light_color = CARRIER_COLORS[i]
		carrier.light_cull_mask = WASH_LAYER
		carrier.shadow_enabled = true
		carrier.shadow_blur = 2.0
		carrier.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
		carrier.directional_shadow_max_distance = 14.0
		add_child(carrier)
		_carriers.append(carrier)
		var beam := MeshInstance3D.new()
		beam.mesh = cone
		beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var material := ShaderMaterial.new()
		material.shader = preload("res://shaders/beam.gdshader")
		material.render_priority = 3
		beam.material_override = material
		add_child(beam)
		_beams.append(beam)


func _process(delta: float) -> void:
	if not rave:
		return
	_time += minf(delta, 0.1)
	if music != null and music.is_playing() and not calm:
		# Smoothly catch up the offset to the nearest beat.
		var gap := (music.get_time() - _time) / Musique.BEAT
		_time += (gap - roundf(gap)) * Musique.BEAT * minf(1.0, delta * 4.0)
	var t := _time * 0.3 if calm else _time
	var beats := t * BPM / 60.0
	var kick := 0.0 if calm else exp(-5.0 * fposmod(beats, 1.0))
	var bars := beats / 8.0
	var step_hue := floorf(bars) + smoothstep(0.85, 1.0, fposmod(bars, 1.0))
	var positions := PackedVector4Array()
	var directions := PackedVector4Array()
	var colors := PackedVector3Array()
	for i in LAMPS:
		# Spotlights 0 and 2, facing each other: mannequin tracking; 1 and 3: sweeping.
		var tracking := i % 2 == 0
		var a := PI / 4.0 + i * PI / 2.0 + t * 0.07
		var amplitude := 0.2 if tracking else SWEEP
		var from := _subject + Vector3(cos(a) * LAMP_RADIUS, LAMP_HEIGHT, sin(a) * LAMP_RADIUS)
		var target := _subject + Vector3(sin(t * (0.9 + 0.11 * i) + i * 1.7) * amplitude,
			1.05 if tracking else 0.0, cos(t * (0.7 + 0.13 * i) + i * 2.1) * amplitude)
		var direction := (target - from).normalized()
		var rgb := hue_to_rgb(0.86 + i * 0.27 + step_hue * 0.13)
		var power := (0.5 if tracking else 0.8) + 0.4 * kick
		var lamp := _lamps[i]
		lamp.look_at_from_position(from, target, Vector3.RIGHT if absf(direction.y) > 0.99 else Vector3.UP)
		var tinted := Vector3.ONE * 0.12 + rgb * 0.88
		lamp.light_color = Color(tinted.x, tinted.y, tinted.z)
		lamp.light_energy = 2.2 * power
		positions.append(Vector4(from.x, from.y, from.z, power))
		directions.append(Vector4(direction.x, direction.y, direction.z, cos(deg_to_rad(lamp.spot_angle))))
		colors.append(tinted)
		# Shadow seen from the lamp, at mannequin height.
		_carriers[i].look_at_from_position(from, _subject + Vector3.UP * 0.9)

		var reach := from.distance_to(target) * 1.25
		var tangent := tan(deg_to_rad(lamp.spot_angle * 0.85))
		var radius := tangent * reach * 1.05
		# Centered cylinder, apex at +Y: Y axis opposite to the beam direction.
		var basis := Basis(Quaternion(Vector3.DOWN, direction)) * Basis.from_scale(Vector3(radius, reach, radius))
		_beams[i].global_transform = Transform3D(basis, from + direction * reach * 0.5)
		var material := _beams[i].material_override as ShaderMaterial
		material.set_shader_parameter("apex", from)
		material.set_shader_parameter("axis", direction)
		material.set_shader_parameter("beam_color", Vector3.ONE * 0.1 + rgb * 0.9)
		material.set_shader_parameter("tangent", tangent)
		material.set_shader_parameter("beam_length", reach)
		material.set_shader_parameter("opacity", (0.35 if tracking else 0.6) + 0.3 * kick)

	var depth := _screen_shadow.get_depth_texture()
	_wash_material.set_shader_parameter("gs_depth", depth)
	var base := BASE * (1.0 + 0.5 * kick)
	_wash_material.set_shader_parameter("base_light", Vector3(pow(base.x, 2.2), pow(base.y, 2.2), pow(base.z, 2.2)))
	_wash_material.set_shader_parameter("floor_y", _subject.y)
	_wash_material.set_shader_parameter("lamp_position", positions)
	_wash_material.set_shader_parameter("lamp_direction", directions)
	_wash_material.set_shader_parameter("lamp_color", colors)
	_wash.visible = depth != null
