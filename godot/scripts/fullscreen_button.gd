extends Button
class_name FullscreenButton

## Full screen button: four corners pointing outward, or inward while the window is
## full screen. Drawn icon, like the sound button; same drawing as the web icon.

var fullscreen := false:
	set(value):
		fullscreen = value
		tooltip_text = "Quitter le plein écran (touche P ou Échap)" if value else "Plein écran (touche P ou F11)"
		queue_redraw()
@export var icon_color := Color(1.0, 1.0, 1.0, 0.95)


func _init() -> void:
	custom_minimum_size = Vector2(48, 48)
	focus_mode = Control.FOCUS_NONE
	fullscreen = fullscreen


func _draw() -> void:
	# 24 × 24 grid, as on the web.
	var u := minf(size.x, size.y) * 0.56 / 24.0
	var o := size * 0.5 - Vector2(12.0, 12.0) * u
	var corners := [
		[Vector2(4, 9), Vector2(4, 4), Vector2(9, 4)],
		[Vector2(15, 4), Vector2(20, 4), Vector2(20, 9)],
		[Vector2(20, 15), Vector2(20, 20), Vector2(15, 20)],
		[Vector2(9, 20), Vector2(4, 20), Vector2(4, 15)],
	]
	for corner: Array in corners:
		var a: Vector2 = corner[0]
		var tip: Vector2 = corner[1]
		var b: Vector2 = corner[2]
		# Full screen: inward corner, its angle moved to the other side of the bracket.
		if fullscreen:
			tip = a + b - tip
		draw_polyline(PackedVector2Array([o + a * u, o + tip * u, o + b * u]), icon_color, 2.0 * u, true)
