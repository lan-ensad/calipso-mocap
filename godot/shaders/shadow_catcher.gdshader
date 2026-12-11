// Attrapeur d'ombre : plan invisible qui n'affiche que les ombres reçues.
//
// Deux stratégies selon le renderer, vérifiées sur Forward+, Mobile et
// Compatibility :
// - Forward+ / Mobile : fusion alpha, couleur noire, opacité écrite dans
//   light() à partir de l'atténuation (ombre) de la lumière.
// - Compatibility : ALPHA n'est pas modifiable dans light() ; recours à une
//   fusion multiplicative (1 hors ombre, 1 - force dans l'ombre).
//   La fusion multiplicative est exclue sur Mobile, dont le tampon de couleur
//   est stocké avec un multiplicateur de luminance (assombrissement global).
//
// Pas d'écriture de profondeur : le décor splat reste visible sous le plan.

shader_type spatial;

#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
render_mode blend_mul, depth_draw_never, cull_back, specular_disabled, ambient_light_disabled, fog_disabled;
#else
render_mode blend_mix, depth_draw_never, cull_back, specular_disabled, fog_disabled;
#endif

// Opacité maximale de l'ombre (0 = invisible, 1 = noir).
uniform float shadow_strength : hint_range(0.0, 1.0) = 0.6;
// Rayon (en mètres, repère local) au-delà duquel l'ombre disparaît.
uniform float fade_radius = 3.0;
// Fraction du rayon à partir de laquelle le fondu commence.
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
