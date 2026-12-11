extends Button
class_name PlayPauseButton

## Bouton rond lecture/pause. L'icône est dessinée (triangle ou deux barres)
## pour ne dépendre d'aucun glyphe de police, y compris en web et en VR.

@export var playing := false:
	set(value):
		playing = value
		tooltip_text = "Pause (Espace)" if value else "Lecture (Espace)"
		queue_redraw()
@export var icon_color := Color(1.0, 1.0, 1.0, 0.95)


func _ready() -> void:
	# Pas de focus : la touche Espace reste gérée par la scène, sans double bascule.
	focus_mode = Control.FOCUS_NONE
	var radius := int(minf(custom_minimum_size.x, custom_minimum_size.y) * 0.5)
	add_theme_stylebox_override("normal", _round_box(Color(0.0, 0.0, 0.0, 0.45), radius))
	add_theme_stylebox_override("hover", _round_box(Color(0.1, 0.1, 0.1, 0.6), radius))
	add_theme_stylebox_override("pressed", _round_box(Color(0.25, 0.25, 0.25, 0.7), radius))
	add_theme_stylebox_override("focus", StyleBoxEmpty.new())
	playing = playing


func _draw() -> void:
	var c := size * 0.5
	var s := minf(size.x, size.y) * 0.22
	if playing:
		var bar := Vector2(s * 0.55, s * 2.0)
		draw_rect(Rect2(c + Vector2(-s * 0.85, -s), bar), icon_color)
		draw_rect(Rect2(c + Vector2(s * 0.30, -s), bar), icon_color)
	else:
		# Triangle légèrement décalé vers la droite pour un centrage optique.
		var o := c + Vector2(s * 0.2, 0.0)
		draw_colored_polygon(PackedVector2Array([
			o + Vector2(-s * 0.8, -s),
			o + Vector2(s * 1.0, 0.0),
			o + Vector2(-s * 0.8, s),
		]), icon_color)


func _round_box(color: Color, radius: int) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = color
	box.set_corner_radius_all(radius)
	box.border_color = Color(1.0, 1.0, 1.0, 0.35)
	box.set_border_width_all(2)
	box.anti_aliasing = true
	return box
