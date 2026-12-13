extends Button
class_name SpeakerButton

## Sound button: speaker with waves, or crossed out when the sound is
## muted. Drawn icon, like the one of the play/pause button.

var muted := false:
	set(value):
		muted = value
		queue_redraw()
@export var icon_color := Color(1.0, 1.0, 1.0, 0.95)


func _init() -> void:
	custom_minimum_size = Vector2(48, 48)
	focus_mode = Control.FOCUS_NONE


func _draw() -> void:
	# Same drawing as the web icon (24 × 24 grid).
	var u := minf(size.x, size.y) * 0.56 / 24.0
	var o := size * 0.5 - Vector2(12.0, 12.0) * u
	var p := func(x: float, y: float) -> Vector2: return o + Vector2(x, y) * u
	draw_colored_polygon(PackedVector2Array([p.call(2.5, 9.0), p.call(6.5, 9.0), p.call(12.0, 4.4),
		p.call(12.0, 19.6), p.call(6.5, 15.0), p.call(2.5, 15.0)]), icon_color)
	var width := 2.0 * u
	if muted:
		draw_line(p.call(15.5, 9.5), p.call(20.5, 14.5), icon_color, width, true)
		draw_line(p.call(20.5, 9.5), p.call(15.5, 14.5), icon_color, width, true)
	else:
		draw_arc(p.call(12.0, 12.0), 4.4 * u, -PI / 4.0, PI / 4.0, 16, icon_color, width, true)
		draw_arc(p.call(12.0, 12.0), 8.2 * u, -PI / 4.0, PI / 4.0, 24, icon_color, width, true)
