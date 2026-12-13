// Spotlight beam: cone in which each pixel computes the distance between the view ray and
// the lamp axis (soft edge, no visible facets). Same formulas as web/src/ambiance.mjs.

shader_type spatial;
render_mode blend_add, depth_draw_never, cull_front, unshaded, fog_disabled;

uniform vec3 apex;
uniform vec3 axis;
uniform vec3 beam_color;
uniform float tangent = 0.3;
uniform float beam_length = 3.0;
uniform float opacity = 0.5;

varying vec3 world;

void vertex() {
	world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec3 v = normalize(world - CAMERA_POSITION_WORLD);
	vec3 w = CAMERA_POSITION_WORLD - apex;
	float b = dot(v, axis);
	float k = max(1.0 - b * b, 1e-3);
	float t = max((b * dot(w, axis) - dot(w, v)) / k, 0.0);
	float s = dot(w + v * t, axis);
	float offset = length(w + v * t - axis * s) / max(s * tangent, 1e-3);
	float edge = 1.0 - smoothstep(0.0, 1.0, offset);
	float l = clamp(s / beam_length, 0.0, 1.0);
	float a = opacity * edge * (1.0 - l) * (0.35 + 0.65 * exp(-3.0 * l)) * step(0.0, s);
	// sRGB display values converted to linear light.
	ALBEDO = pow(beam_color * a, vec3(2.2));
}
