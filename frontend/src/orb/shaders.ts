/**
 * The GLSL of the orb (plan § 5). Written for this project: the dashes, the fresnel core, the
 * pointer push, the jitter and the ripples are computed here, from uniforms, with no textures.
 * Phases arrive accumulated from the simulation; the shaders never multiply time by a speed.
 */

/** Sphere points: depth shading, a vertical gradient, a soft twinkle, the pointer push (D-103) and the speaking jitter (D-105). */
export const PARTICLE_VERT = /* glsl */ `
attribute float aSeed;
attribute float aSize;
uniform float uTime;
uniform float uPixelRatio;
uniform float uBrightness;
uniform vec2 uPointer;
uniform float uPointerActive;
uniform float uJitter;
uniform float uJitterPhase;
uniform vec3 uPrimary;
uniform vec3 uSecondary;
uniform vec3 uCore;
varying vec3 vColor;
varying float vAlpha;

void main() {
  vec3 dir = normalize(position);
  float shake = uJitter * sin(uJitterPhase * (0.7 + 0.6 * aSeed) + aSeed * 62.8);
  vec4 mv = modelViewMatrix * vec4(position + dir * shake, 1.0);
  vec2 away = mv.xy - uPointer;
  float dist = length(away);
  float push = (1.0 - smoothstep(0.0, 0.38, dist)) * 0.12 * uPointerActive;
  mv.xy += away / max(dist, 0.0001) * push;
  vec3 normalView = normalize((modelViewMatrix * vec4(dir, 0.0)).xyz);
  float front = smoothstep(-0.25, 0.45, normalView.z);
  vec3 base = mix(uSecondary, uPrimary, dir.y * 0.5 + 0.5);
  float twinkle = 0.5 + 0.5 * sin(uTime * 1.7 + aSeed * 62.8);
  vColor = mix(base, uCore, twinkle * 0.35);
  vAlpha = uBrightness * mix(0.3, 1.0, front);
  gl_PointSize = aSize * mix(0.7, 1.0, front) * uPixelRatio;
  gl_Position = projectionMatrix * mv;
}
`;

export const PARTICLE_FRAG = /* glsl */ `
varying vec3 vColor;
varying float vAlpha;

void main() {
  float d = length(gl_PointCoord - 0.5);
  float a = smoothstep(0.5, 0.1, d);
  gl_FragColor = vec4(vColor, a * vAlpha);
}
`;

/** The core: a sphere lit by a fresnel term, from the primary colour at the centre to the core colour at the rim. */
export const CORE_VERT = /* glsl */ `
varying vec3 vNormal;
varying vec3 vViewDir;

void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vNormal = normalize(normalMatrix * normal);
  vViewDir = normalize(-mv.xyz);
  gl_Position = projectionMatrix * mv;
}
`;

export const CORE_FRAG = /* glsl */ `
uniform vec3 uPrimary;
uniform vec3 uCore;
uniform float uAlpha;
varying vec3 vNormal;
varying vec3 vViewDir;

void main() {
  float fresnel = pow(1.0 - abs(dot(normalize(vNormal), normalize(vViewDir))), 2.4);
  vec3 color = mix(uPrimary, uCore, fresnel);
  gl_FragColor = vec4(color, uAlpha * (0.10 + 0.90 * fresnel));
}
`;

/**
 * The halo: a quad facing the camera. Inside, a bright point in the core colour; around it, a
 * primary glow and a wide falloff. Radii are in sphere units; `uScale` is the core scale.
 */
export const HALO_VERT = /* glsl */ `
varying vec2 vLocal;

void main() {
  vLocal = position.xy;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const HALO_FRAG = /* glsl */ `
uniform vec3 uPrimary;
uniform vec3 uCore;
uniform float uAlpha;
uniform float uScale;
varying vec2 vLocal;

void main() {
  float r = length(vLocal);
  float wide = pow(clamp(1.0 - r / 1.2, 0.0, 1.0), 2.2);
  float glow = exp(-pow(r / (0.34 * uScale), 2.0));
  float point = exp(-pow(r / (0.055 * uScale), 2.0));
  vec3 color = uPrimary * (0.38 * glow + 0.16 * wide) * uAlpha + uCore * point * uAlpha;
  gl_FragColor = vec4(color, 1.0);
}
`;

/** A ring: its local position goes to the fragment shader, which cuts it into arcs by angle. */
export const RING_VERT = /* glsl */ `
varying vec2 vLocal;

void main() {
  vLocal = position.xy;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

/**
 * `uDashes` segments per turn; each segment is lit for `uCoverage` of its length, with soft edges
 * of 0.06 rad. One segment and a coverage below 1 is a single open arc.
 */
export const RING_FRAG = /* glsl */ `
uniform vec3 uColor;
uniform float uPhase;
uniform float uDashes;
uniform float uCoverage;
uniform float uAlpha;
varying vec2 vLocal;

const float EDGE = 0.06;

void main() {
  float angle = atan(vLocal.y, vLocal.x);
  float segment = 6.2831853 / uDashes;
  float a = mod(angle + uPhase, segment);
  float lit = smoothstep(0.0, EDGE, a) * (1.0 - smoothstep(uCoverage * segment - EDGE, uCoverage * segment, a));
  gl_FragColor = vec4(uColor, uAlpha * lit);
}
`;

/** Particles in orbit: their position is computed here, from the shared phase, their own ratio and the orbit's tilt and node. */
export const ORBIT_VERT = /* glsl */ `
attribute float aPhase;
attribute float aRatio;
attribute float aRadius;
attribute float aTilt;
attribute float aNode;
attribute float aTrail;
uniform float uOrbitPhase;
uniform float uPixelRatio;
uniform float uBrightness;
varying float vAlpha;

void main() {
  float angle = aPhase + uOrbitPhase * aRatio - aTrail * 0.07;
  vec3 p = vec3(cos(angle), 0.0, sin(angle)) * aRadius;
  float c = cos(aTilt);
  float s = sin(aTilt);
  p = vec3(p.x, p.y * c - p.z * s, p.y * s + p.z * c);
  float cn = cos(aNode);
  float sn = sin(aNode);
  p = vec3(p.x * cn + p.z * sn, p.y, -p.x * sn + p.z * cn);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  bool head = aTrail < 0.5;
  vAlpha = uBrightness * (head ? 1.0 : (1.0 - aTrail / 5.0) * 0.45);
  gl_PointSize = (head ? 4.0 : 2.4) * uPixelRatio;
  gl_Position = projectionMatrix * mv;
}
`;

export const ORBIT_FRAG = /* glsl */ `
uniform vec3 uColor;
varying float vAlpha;

void main() {
  float a = smoothstep(0.5, 0.1, length(gl_PointCoord - 0.5));
  gl_FragColor = vec4(uColor, a * vAlpha);
}
`;

/** Filaments: each one flickers with its own rate, and fades from the secondary to the primary colour. */
export const FILAMENT_VERT = /* glsl */ `
attribute float aSeed;
attribute float aEnd;
uniform float uFlicker;
uniform float uFilament;
uniform float uBrightness;
uniform vec3 uPrimary;
uniform vec3 uSecondary;
varying float vAlpha;
varying vec3 vColor;

void main() {
  float flicker = 0.5 + 0.5 * sin(uFlicker * (0.6 + aSeed) + aSeed * 40.0);
  vAlpha = uFilament * uBrightness * (0.15 + 0.85 * flicker) * 0.8;
  vColor = mix(uSecondary, uPrimary, aEnd);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const FILAMENT_FRAG = /* glsl */ `
varying float vAlpha;
varying vec3 vColor;

void main() {
  gl_FragColor = vec4(vColor, vAlpha);
}
`;

/** Ripples: the quad sums the rings of up to 12 ripples; each one is a thin Gaussian around its radius. */
export const RIPPLE_VERT = /* glsl */ `
varying vec2 vXY;

void main() {
  vXY = position.xy;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const RIPPLE_FRAG = /* glsl */ `
uniform vec3 uColor;
uniform vec4 uRipples[12];
varying vec2 vXY;

void main() {
  float r = length(vXY);
  float sum = 0.0;
  for (int i = 0; i < 12; i++) {
    float d = (r - uRipples[i].x) / 0.025;
    sum += exp(-d * d) * uRipples[i].y;
  }
  gl_FragColor = vec4(uColor, clamp(sum, 0.0, 1.0) * 0.8);
}
`;
