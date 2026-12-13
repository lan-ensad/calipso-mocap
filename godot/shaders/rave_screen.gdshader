// Rave party: light the splat decor with the scene spotlights.
//
// Same principle as shadow_screen.gdshader: full-screen quad, decor point recovered from
// the GDGS depth, lighting point moved onto it. The result multiplies the image: decor
// dark outside the beams, colored inside them. Forward+ only (floating-point color buffer).
//
// Cones computed here with the web formulas, for an identical result. The mannequin shadow
// comes from four directional lights, one per spotlight, reserved for this quad; their
// color encodes their index (red, green, blue, white).

shader_type spatial;
render_mode blend_mul, depth_draw_never, depth_test_disabled, cull_disabled, specular_disabled, ambient_light_disabled, fog_disabled;

// Offset (m) below which GDGS draws the decor over the mannequin (depth_bias of its compositor).
const float GDGS_BIAS = 0.05;

uniform sampler2D gs_depth : filter_nearest, repeat_disable;
uniform sampler2D scene_depth : hint_depth_texture, filter_nearest, repeat_disable;
uniform vec3 base_light = vec3(0.015, 0.006, 0.036);  // light outside the beams (linear)
uniform float floor_y = 0.0;
uniform vec4 lamp_position[4];   // xyz, power
uniform vec4 lamp_direction[4];  // xyz, cosine of the half-angle
uniform vec3 lamp_color[4];

varying vec3 decor_point;

void vertex() {
	POSITION = vec4(VERTEX.xy * 2.0, 1.0, 1.0);
}

vec3 view_position(vec2 uv, float raw_depth, mat4 inv_projection) {
	vec4 p = inv_projection * vec4(uv * 2.0 - 1.0, raw_depth, 1.0);
	return p.xyz / p.w;
}

void fragment() {
	float z = min(texture(gs_depth, SCREEN_UV).r, 200.0);
	// Mannequin visible in front of the decor: left untouched.
	float raw = texture(scene_depth, SCREEN_UV).r;
	if (raw > 0.0 && -view_position(SCREEN_UV, raw, INV_PROJECTION_MATRIX).z < z - GDGS_BIAS) {
		discard;
	}
	vec3 ray = view_position(SCREEN_UV, 0.5, INV_PROJECTION_MATRIX);
	ray = mat3(INV_VIEW_MATRIX) * (ray / -ray.z);
	vec3 p = CAMERA_POSITION_WORLD + ray * z;
	if (p.y < floor_y + 0.06 && ray.y < -1e-3) {
		p = CAMERA_POSITION_WORLD + ray * ((floor_y - CAMERA_POSITION_WORLD.y) / ray.y);
	}
	decor_point = p;
	LIGHT_VERTEX = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
	NORMAL = normalize(mat3(VIEW_MATRIX) * vec3(0.0, 1.0, 0.0));
	ALBEDO = vec3(1.0);
	EMISSION = base_light;
}

void light() {
	vec3 c = LIGHT_COLOR;
	int i = c.g > 0.5 * c.r ? (c.r > 0.5 * c.g ? 3 : 1) : (c.b > 0.5 * c.r ? 2 : 0);
	vec3 v = decor_point - lamp_position[i].xyz;
	float d = max(length(v), 0.05);
	float border = lamp_direction[i].w;
	float cone = smoothstep(border, mix(border, 1.0, 0.6), dot(v, lamp_direction[i].xyz) / d);
	// Same values as the web (sRGB multiplier), converted to linear light.
	vec3 level = lamp_color[i] * (lamp_position[i].w * cone * 1.5 / (1.0 + 0.08 * d * d));
	// Decor without normals: light received regardless of orientation.
	DIFFUSE_LIGHT += pow(level, vec3(2.2)) * ATTENUATION;
}
