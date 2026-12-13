// Shadow catcher: invisible plane that only displays the shadows it receives.
//
// Two strategies depending on the renderer, checked on Forward+, Mobile and
// Compatibility:
// - Forward+ / Mobile: alpha blending, black color, opacity written in
//   light() from the light attenuation (shadow).
// - Compatibility: ALPHA cannot be modified in light(); fall back to
//   multiplicative blending (1 outside the shadow, 1 - strength inside the shadow).
//   Multiplicative blending is ruled out on Mobile, whose color buffer
//   is stored with a luminance multiplier (global darkening).
//
// No depth write: the splat decor stays visible under the plane.

shader_type spatial;

#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
render_mode blend_mul, depth_draw_never, cull_back, specular_disabled, ambient_light_disabled, fog_disabled;
#else
render_mode blend_mix, depth_draw_never, cull_back, specular_disabled, fog_disabled;
#endif

// Maximum shadow opacity (0 = invisible, 1 = black).
uniform float shadow_strength : hint_range(0.0, 1.0) = 0.6;
// Radius (in meters, local frame) beyond which the shadow disappears.
uniform float fade_radius = 3.0;
// Fraction of the radius at which the fade starts.
uniform float fade_start : hint_range(0.0, 1.0) = 0.6;

varying vec2 local_xz;

void vertex() {
	local_xz = VERTEX.xz;
}

void fragment() {
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	ALBEDO = vec3(1.0);
#else
	ALBEDO = vec3(0.0);
	ALPHA = 0.0;
#endif
}

void light() {
	float fade = 1.0 - smoothstep(fade_radius * fade_start, fade_radius, length(local_xz));
	float shade = shadow_strength * fade * (1.0 - ATTENUATION);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	DIFFUSE_LIGHT = vec3(1.0 - shade);
#else
	ALPHA = max(ALPHA, shade);
#endif
}
