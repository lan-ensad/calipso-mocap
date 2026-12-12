#[compute]
#version 450

// Décodage d'un décor SOG v2 vers la disposition attendue par GDGS
// (GaussianResource.point_data_byte : 60 flottants par gaussienne, std430).
//
// Transcription de addons/gdgs/importers/decoders/sog_decoder.gd et de
// addons/gdgs/importers/builders/gaussian_resource_builder.gd, sans le
// recentrage sur le barycentre : les positions restent dans le repère brut.
//
// Enregistrement GDGS (indices en flottants) :
//   0-2 position, 3 temps d'apparition (0), 4-9 covariance (xx, xy, xz, yy, yz, zz),
//   10 opacité, 11 bourrage, 12-14 SH degré 0 (rgb), 15-59 SH degrés 1 à 3
//   (coefficient par coefficient, rgb entrelacés ; zéros au-delà des bandes présentes).
//
// Textures SOG en entrée : un uint par pixel (RGBA8, octet R en poids faible).

layout(local_size_x = 256, local_size_y = 1, local_size_z = 1) in;

layout(std430, set = 0, binding = 0) restrict readonly buffer MeansL { uint means_l[]; };
layout(std430, set = 0, binding = 1) restrict readonly buffer MeansU { uint means_u[]; };
layout(std430, set = 0, binding = 2) restrict readonly buffer Quats { uint quats[]; };
layout(std430, set = 0, binding = 3) restrict readonly buffer Scales { uint scales[]; };
layout(std430, set = 0, binding = 4) restrict readonly buffer Sh0 { uint sh0[]; };
layout(std430, set = 0, binding = 5) restrict readonly buffer Labels { uint labels[]; };
layout(std430, set = 0, binding = 6) restrict readonly buffer Centroids { uint centroids[]; };
// Dictionnaires : [0, 256) échelles (log), [256, 512) SH0, [512, 768) SH d'ordre supérieur.
layout(std430, set = 0, binding = 7) restrict readonly buffer Codebooks { float codebooks[]; };
layout(std430, set = 0, binding = 8) restrict writeonly buffer Points { float points[]; };
layout(std430, set = 0, binding = 9) restrict writeonly buffer Positions { float positions[]; };

layout(push_constant, std430) uniform Params {
	vec4 mins;            // xyz : bornes basses des positions (espace logarithmique)
	vec4 maxs;            // xyz : bornes hautes
	uint count;           // nombre de gaussiennes
	uint shn_coeffs;      // coefficients SH par canal hors degré 0 (0, 3, 8 ou 15)
	uint centroid_width;  // largeur de la texture des centroïdes, en pixels
	uint first;           // indice de la première gaussienne de ce lot
} params;

const float SQRT2 = 1.4142135623730951;
const uint FLOATS_PER_SPLAT = 60u;

uvec4 unpack_rgba(uint v) {
	return uvec4(v & 0xFFu, (v >> 8u) & 0xFFu, (v >> 16u) & 0xFFu, v >> 24u);
}

// Inverse de la compression logarithmique des positions : signe(v)·(e^|v| − 1).
float unlog(float v) {
	return sign(v) * (exp(abs(v)) - 1.0);
}

void main() {
	uint i = gl_GlobalInvocationID.x + params.first;
	if (i >= params.count) {
		return;
	}
	uint base = i * FLOATS_PER_SPLAT;

	// Position : 16 bits par axe (octet haut dans means_u, bas dans means_l).
	uvec3 lo = unpack_rgba(means_l[i]).xyz;
	uvec3 hi = unpack_rgba(means_u[i]).xyz;
	vec3 t = vec3((hi << 8u) | lo) / 65535.0;
	vec3 p = vec3(
		unlog(mix(params.mins.x, params.maxs.x, t.x)),
		unlog(mix(params.mins.y, params.maxs.y, t.y)),
		unlog(mix(params.mins.z, params.maxs.z, t.z)));

	// Échelles : index dans le dictionnaire, valeurs en logarithme.
	uvec3 si = unpack_rgba(scales[i]).xyz;
	vec3 s = max(exp(vec3(codebooks[si.x], codebooks[si.y], codebooks[si.z])), vec3(1e-6));

	// Rotation : trois plus petites composantes sur 8 bits, la plus grande
	// reconstruite ; alpha = 252 + rang de la composante omise (ordre w, x, y, z).
	uvec4 qa = unpack_rgba(quats[i]);
	uint mode = min(qa.w - min(qa.w, 252u), 3u);
	vec3 abc = (vec3(qa.xyz) / 255.0 - 0.5) * SQRT2;
	float largest = sqrt(max(0.0, 1.0 - dot(abc, abc)));
	vec4 wxyz;
	if (mode == 0u) {
		wxyz = vec4(largest, abc);
	} else if (mode == 1u) {
		wxyz = vec4(abc.x, largest, abc.y, abc.z);
	} else if (mode == 2u) {
		wxyz = vec4(abc.x, abc.y, largest, abc.z);
	} else {
		wxyz = vec4(abc, largest);
	}
	vec4 q = normalize(wxyz);
	float w = q.x;
	float x = q.y;
	float y = q.z;
	float z = q.w;

	// Matrice de rotation (lignes), identique à Basis(Quaternion) de Godot.
	vec3 r0 = vec3(1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y));
	vec3 r1 = vec3(2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x));
	vec3 r2 = vec3(2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y));

	// Covariance Σ = R·S²·Rᵀ.
	vec3 s2 = s * s;
	points[base + 0u] = p.x;
	points[base + 1u] = p.y;
	points[base + 2u] = p.z;
	points[base + 3u] = 0.0;
	points[base + 4u] = dot(r0 * s2, r0);
	points[base + 5u] = dot(r0 * s2, r1);
	points[base + 6u] = dot(r0 * s2, r2);
	points[base + 7u] = dot(r1 * s2, r1);
	points[base + 8u] = dot(r1 * s2, r2);
	points[base + 9u] = dot(r2 * s2, r2);

	// Couleur de base (SH degré 0) et opacité.
	uvec4 c0 = unpack_rgba(sh0[i]);
	points[base + 10u] = clamp(float(c0.w) / 255.0, 0.0, 1.0);
	points[base + 11u] = 0.0;
	points[base + 12u] = codebooks[256u + c0.x];
	points[base + 13u] = codebooks[256u + c0.y];
	points[base + 14u] = codebooks[256u + c0.z];

	// Harmoniques d'ordre supérieur : palette de centroïdes (64 par ligne).
	uint label = 0u;
	if (params.shn_coeffs > 0u) {
		uvec4 lab = unpack_rgba(labels[i]);
		label = lab.x | (lab.y << 8u);
	}
	uint row = (label / 64u) * params.centroid_width + (label % 64u) * params.shn_coeffs;
	for (uint k = 0u; k < 15u; k++) {
		uint dst = base + 15u + k * 3u;
		if (k < params.shn_coeffs) {
			uvec3 cc = unpack_rgba(centroids[row + k]).xyz;
			points[dst + 0u] = codebooks[512u + cc.x];
			points[dst + 1u] = codebooks[512u + cc.y];
			points[dst + 2u] = codebooks[512u + cc.z];
		} else {
			points[dst + 0u] = 0.0;
			points[dst + 1u] = 0.0;
			points[dst + 2u] = 0.0;
		}
	}

	positions[i * 3u + 0u] = p.x;
	positions[i * 3u + 1u] = p.y;
	positions[i * 3u + 2u] = p.z;
}
