// Screen-space shadow catcher: the mannequin shadow follows the furniture and plants of the decor.
//
// Full-screen quad drawn after the GDGS compositing (transparent pass). Each pixel reads back
// the splat decor depth written by GDGS, recovers the decor point, then moves the
// lighting point (LIGHT_VERTEX) onto that point: the attenuation received in light() is then
// the mannequin shadow at that exact spot.
//
// Reserved for the Forward+ renderer with the GDGS Compute backend, the only one providing this depth.
// Elsewhere: ground plane (shadow_catcher.gdshader), see screen_shadow.gd.

shader_type spatial;
render_mode blend_mix, depth_draw_never, depth_test_disabled, cull_disabled, specular_disabled, fog_disabled;

// Decor view depth (m), 1e20 = no opaque splat at that spot.
// Offset (m) below which GDGS draws the decor over the mannequin (depth_bias of its compositor).
const float GDGS_BIAS = 0.05;

uniform sampler2D gs_depth : filter_nearest, repeat_disable;
uniform sampler2D scene_depth : hint_depth_texture, filter_nearest, repeat_disable;
// Shadow strength in sRGB display values (0 = invisible, 1 = black), like the web version.
uniform float shadow_strength : hint_range(0.0, 1.0) = 0.6;
// Mannequin feet; y = ground height.
uniform vec3 subject = vec3(0.0);
// Direction from the ground toward the light.
uniform vec3 to_light = vec3(0.0, 1.0, 0.0);
// Horizontal distance to the mannequin beyond which the shadow is ignored.
uniform float max_radius = 4.5;
// Below this height above the ground, the point is snapped onto the ground plane: reflections
// reconstructed below the ground, and depth noise of large gaussians.
uniform float floor_snap = 0.06;

void vertex() {
	POSITION = vec4(VERTEX.xy * 2.0, 1.0, 1.0);
}

vec3 view_position(vec2 uv, float raw_depth, mat4 inv_projection) {
	vec4 p = inv_projection * vec4(uv * 2.0 - 1.0, raw_depth, 1.0);
	return p.xyz / p.w;
}

void fragment() {
	float z = texture(gs_depth, SCREEN_UV).r;
	if (z > 1e19) {
		discard;
	}
	// Mannequin in front of the decor: do not darken it.
	float raw = texture(scene_depth, SCREEN_UV).r;
	if (raw > 0.0 && -view_position(SCREEN_UV, raw, INV_PROJECTION_MATRIX).z < z - GDGS_BIAS) {
		discard;
	}
	vec3 ray = view_position(SCREEN_UV, 0.5, INV_PROJECTION_MATRIX);
	ray = mat3(INV_VIEW_MATRIX) * (ray / -ray.z);
	vec3 p = CAMERA_POSITION_WORLD + ray * z;
	if (p.y < subject.y + floor_snap && ray.y < -1e-3) {
		p = CAMERA_POSITION_WORLD + ray * ((subject.y - CAMERA_POSITION_WORLD.y) / ray.y);
	}
	if (distance(p.xz, subject.xz) > max_radius) {
		discard;
	}
	LIGHT_VERTEX = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
	// Normal facing the light: no shadow offset caused by the surface tilt.
	NORMAL = normalize(mat3(VIEW_MATRIX) * to_light);
	ALBEDO = vec3(0.0);
	ALPHA = 0.0;
}

void light() {
	// Blending done in linear light: convert the sRGB strength.
	ALPHA = max(ALPHA, 1.0 - pow(1.0 - shadow_strength * (1.0 - ATTENUATION), 2.2));
}
