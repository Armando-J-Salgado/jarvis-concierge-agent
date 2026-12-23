/**
 * The three.js objects of the orb: they are built once per quality and only their uniforms and
 * transforms change per frame. No geometry is created while the orb runs (plan § 5). Kept apart
 * from the React component so that it can be read and disposed on its own.
 */
import * as THREE from "three";
import { derivePalette, type OrbPalette } from "./palette";
import { filamentSegments, fibonacciSphere, orbitSpecs, particleSeeds, particleSize } from "./particles";
import { PARTICLE_COUNT, type OrbQuality } from "./quality";
import { frameValues, type SimState } from "./simulation";
import {
  CORE_FRAG,
  CORE_VERT,
  FILAMENT_FRAG,
  FILAMENT_VERT,
  HALO_FRAG,
  HALO_VERT,
  ORBIT_FRAG,
  ORBIT_VERT,
  PARTICLE_FRAG,
  PARTICLE_VERT,
  RIPPLE_FRAG,
  RIPPLE_VERT,
  RING_FRAG,
  RING_VERT,
} from "./shaders";
import { MAX_RIPPLES } from "./ripples";

type PaletteKey = "primary" | "secondary";

/**
 * The rings: radius, line width, dashes per turn, coverage of each dash (1 with many dashes leaves
 * only the seams), alpha, colour and the inclination around x and y (they open up as ellipses).
 */
const RINGS: readonly {
  radius: number;
  width: number;
  dashes: number;
  coverage: number;
  alpha: number;
  color: PaletteKey;
  tiltX: number;
  tiltY: number;
}[] = [
  { radius: 0.6, width: 0.05, dashes: 1, coverage: 0.62, alpha: 0.42, color: "primary", tiltX: 1.15, tiltY: 0.35 },
  { radius: 0.8, width: 0.014, dashes: 60, coverage: 1, alpha: 0.75, color: "secondary", tiltX: 0.55, tiltY: -0.6 },
  { radius: 1.14, width: 0.03, dashes: 1, coverage: 0.45, alpha: 0.34, color: "secondary", tiltX: 1.05, tiltY: -0.75 },
  { radius: 1.26, width: 0.012, dashes: 90, coverage: 0.8, alpha: 0.6, color: "primary", tiltX: 1.35, tiltY: 0.7 },
];
const TRAIL_POINTS = 5;
const CORE_RADIUS = 0.26;
const HALO_SIZE = 2.4;
const RIPPLE_SIZE = 3.2;
const SPIN_TILT = 0.3;
const RING_SEGMENTS = 160;
const PARTICLE_SEED_RADIUS = 1;

/** The part of the view the pointer needs: half the width and height of the view at the orb's depth. */
export interface ViewExtent {
  halfWidth: number;
  halfHeight: number;
}

export interface RigOptions {
  quality: OrbQuality;
  palette: OrbPalette;
  pixelRatio: number;
}

/** The uniforms of one ring. Built by a function so that the type stays assignable to a uniform record. */
function ringUniformSet(dashes: number, coverage: number, alpha: number) {
  return {
    uColor: { value: new THREE.Vector3() },
    uPhase: { value: 0 },
    uDashes: { value: dashes },
    uCoverage: { value: coverage },
    uAlpha: { value: alpha },
  };
}
type RingUniforms = ReturnType<typeof ringUniformSet>;

/** Converts `#rrggbb` to the 0 to 1 components the shaders use (sRGB as is: the shaders write it unchanged). */
export function hexToUnit(hex: string): THREE.Vector3 {
  const value = (offset: number): number => parseInt(hex.slice(offset, offset + 2), 16) / 255;
  return new THREE.Vector3(value(1), value(3), value(5));
}

export class OrbRig {
  readonly root = new THREE.Group();
  /** The sphere and everything in it: it spins and breathes. */
  private readonly spin = new THREE.Group();
  /** The rings: same scale as the sphere, but they do not spin, so they stay open ellipses. */
  private readonly ringGroup = new THREE.Group();
  private readonly disposables: { dispose: () => void }[] = [];
  private readonly geometries: THREE.BufferGeometry[] = [];

  private readonly particleUniforms = {
    uTime: { value: 0 },
    uPixelRatio: { value: 1 },
    uBrightness: { value: 1 },
    uPointer: { value: new THREE.Vector2() },
    uPointerActive: { value: 0 },
    uJitter: { value: 0 },
    uJitterPhase: { value: 0 },
    uPrimary: { value: new THREE.Vector3() },
    uSecondary: { value: new THREE.Vector3() },
    uCore: { value: new THREE.Vector3() },
  };
  private readonly coreUniforms = {
    uPrimary: { value: new THREE.Vector3() },
    uCore: { value: new THREE.Vector3() },
    uAlpha: { value: 1 },
  };
  private readonly haloUniforms = {
    uPrimary: { value: new THREE.Vector3() },
    uCore: { value: new THREE.Vector3() },
    uAlpha: { value: 1 },
    uScale: { value: 1 },
  };
  private readonly ringUniforms: RingUniforms[] = [];
  private readonly orbitUniforms = {
    uOrbitPhase: { value: 0 },
    uPixelRatio: { value: 1 },
    uBrightness: { value: 1 },
    uColor: { value: new THREE.Vector3() },
  };
  private readonly filamentUniforms = {
    uFlicker: { value: 0 },
    uFilament: { value: 0 },
    uBrightness: { value: 1 },
    uPrimary: { value: new THREE.Vector3() },
    uSecondary: { value: new THREE.Vector3() },
  };
  private readonly rippleUniforms = {
    uColor: { value: new THREE.Vector3() },
    uRipples: { value: Array.from({ length: MAX_RIPPLES }, () => new THREE.Vector4()) },
  };

  private readonly particles: THREE.Points;
  private readonly rings: THREE.Mesh[] = [];
  private readonly core: THREE.Mesh;
  private readonly halo: THREE.Mesh;
  private readonly ripples: THREE.Mesh;

  constructor(options: RigOptions) {
    const count = PARTICLE_COUNT[options.quality];
    this.particleUniforms.uPixelRatio.value = options.pixelRatio;
    this.orbitUniforms.uPixelRatio.value = options.pixelRatio;

    // Sphere of particles, each with its own size from its seed.
    const seeds = particleSeeds(count);
    const sizes = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      sizes[i] = particleSize(seeds[i] ?? 0);
    }
    const particleGeometry = this.geometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(fibonacciSphere(count, PARTICLE_SEED_RADIUS), 3));
    particleGeometry.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
    particleGeometry.setAttribute("aSize", new THREE.BufferAttribute(sizes, 1));
    this.particles = new THREE.Points(particleGeometry, this.material(PARTICLE_VERT, PARTICLE_FRAG, this.particleUniforms));
    this.particles.frustumCulled = false;
    this.spin.add(this.particles);

    // Particles in orbit, each with a short trail that fades.
    const specs = orbitSpecs(40);
    const vertices = specs.length * TRAIL_POINTS;
    const orbitGeometry = this.geometry();
    const aPhase = new Float32Array(vertices);
    const aRatio = new Float32Array(vertices);
    const aRadius = new Float32Array(vertices);
    const aTilt = new Float32Array(vertices);
    const aNode = new Float32Array(vertices);
    const aTrail = new Float32Array(vertices);
    specs.forEach((spec, particle) => {
      for (let point = 0; point < TRAIL_POINTS; point++) {
        const v = particle * TRAIL_POINTS + point;
        aPhase[v] = spec.phase;
        aRatio[v] = spec.ratio;
        aRadius[v] = spec.radius;
        aTilt[v] = spec.tilt;
        aNode[v] = spec.node;
        aTrail[v] = point;
      }
    });
    orbitGeometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(vertices * 3), 3));
    orbitGeometry.setAttribute("aPhase", new THREE.BufferAttribute(aPhase, 1));
    orbitGeometry.setAttribute("aRatio", new THREE.BufferAttribute(aRatio, 1));
    orbitGeometry.setAttribute("aRadius", new THREE.BufferAttribute(aRadius, 1));
    orbitGeometry.setAttribute("aTilt", new THREE.BufferAttribute(aTilt, 1));
    orbitGeometry.setAttribute("aNode", new THREE.BufferAttribute(aNode, 1));
    orbitGeometry.setAttribute("aTrail", new THREE.BufferAttribute(aTrail, 1));
    const orbit = new THREE.Points(orbitGeometry, this.material(ORBIT_VERT, ORBIT_FRAG, this.orbitUniforms));
    orbit.frustumCulled = false;
    this.spin.add(orbit);

    // Filaments: 48 segments from radius 0.35 to 0.95.
    const segments = filamentSegments(48);
    const filamentGeometry = this.geometry();
    filamentGeometry.setAttribute("position", new THREE.BufferAttribute(segments.positions, 3));
    filamentGeometry.setAttribute("aSeed", new THREE.BufferAttribute(segments.seeds, 1));
    const ends = new Float32Array(segments.seeds.length);
    for (let i = 0; i < ends.length; i++) {
      ends[i] = i % 2;
    }
    filamentGeometry.setAttribute("aEnd", new THREE.BufferAttribute(ends, 1));
    const filaments = new THREE.LineSegments(filamentGeometry, this.material(FILAMENT_VERT, FILAMENT_FRAG, this.filamentUniforms));
    filaments.frustumCulled = false;
    this.spin.add(filaments);

    this.root.add(this.spin);

    // Rings: flat, cut into arcs by angle in the fragment shader; double-sided so they show at any tilt.
    for (const ring of RINGS) {
      const uniforms = ringUniformSet(ring.dashes, ring.coverage, ring.alpha);
      this.ringUniforms.push(uniforms);
      const geometry = this.geometry(new THREE.RingGeometry(ring.radius - ring.width / 2, ring.radius + ring.width / 2, RING_SEGMENTS, 1));
      const material = this.material(RING_VERT, RING_FRAG, uniforms);
      material.side = THREE.DoubleSide;
      const mesh = new THREE.Mesh(geometry, material);
      mesh.rotation.set(ring.tiltX, ring.tiltY, 0);
      mesh.frustumCulled = false;
      this.rings.push(mesh);
      this.ringGroup.add(mesh);
    }
    this.root.add(this.ringGroup);

    // Core: a fresnel sphere, and a halo behind it.
    this.core = new THREE.Mesh(this.geometry(new THREE.SphereGeometry(CORE_RADIUS, 48, 32)), this.material(CORE_VERT, CORE_FRAG, this.coreUniforms));
    this.root.add(this.core);
    this.halo = new THREE.Mesh(
      this.geometry(new THREE.PlaneGeometry(HALO_SIZE, HALO_SIZE)),
      this.material(HALO_VERT, HALO_FRAG, this.haloUniforms),
    );
    this.halo.position.z = -0.05;
    this.root.add(this.halo);

    // Ripples: one quad facing the camera.
    this.ripples = new THREE.Mesh(
      this.geometry(new THREE.PlaneGeometry(RIPPLE_SIZE, RIPPLE_SIZE)),
      this.material(RIPPLE_VERT, RIPPLE_FRAG, this.rippleUniforms),
    );
    this.ripples.frustumCulled = false;
    this.root.add(this.ripples);

    this.setPalette(options.palette);
  }

  private geometry<T extends THREE.BufferGeometry>(geometry: T = new THREE.BufferGeometry() as T): T {
    this.geometries.push(geometry);
    return geometry;
  }

  private material(vertexShader: string, fragmentShader: string, uniforms: Record<string, THREE.IUniform>): THREE.ShaderMaterial {
    const material = new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader,
      uniforms,
      transparent: true,
      depthWrite: false,
      // Additive colour (src alpha times colour, added), but the canvas alpha is left alone: plain
      // AdditiveBlending also adds the alpha, and the quads would turn the page black.
      blending: THREE.CustomBlending,
      blendSrc: THREE.SrcAlphaFactor,
      blendDst: THREE.OneFactor,
      blendSrcAlpha: THREE.ZeroFactor,
      blendDstAlpha: THREE.OneFactor,
    });
    this.disposables.push(material);
    return material;
  }

  /** Sets the colours of the orb from the two colours of the user. */
  setPalette(palette: OrbPalette): void {
    const derived = derivePalette(palette);
    const colors: Record<PaletteKey, THREE.Vector3> = {
      primary: hexToUnit(derived.primary),
      secondary: hexToUnit(derived.secondary),
    };
    const core = hexToUnit(derived.core);
    this.particleUniforms.uPrimary.value.copy(colors.primary);
    this.particleUniforms.uSecondary.value.copy(colors.secondary);
    this.particleUniforms.uCore.value.copy(core);
    this.coreUniforms.uPrimary.value.copy(colors.primary);
    this.coreUniforms.uCore.value.copy(core);
    this.haloUniforms.uPrimary.value.copy(colors.primary);
    this.haloUniforms.uCore.value.copy(core);
    RINGS.forEach((ring, i) => {
      this.ringUniforms[i]?.uColor.value.copy(colors[ring.color]);
    });
    this.orbitUniforms.uColor.value.copy(core);
    this.filamentUniforms.uPrimary.value.copy(colors.primary);
    this.filamentUniforms.uSecondary.value.copy(colors.secondary);
    this.rippleUniforms.uColor.value.copy(colors.primary);
  }

  /** Writes one frame of the simulation into the uniforms and transforms. */
  update(sim: SimState, view: ViewExtent): void {
    const values = frameValues(sim);
    this.spin.rotation.set(SPIN_TILT, sim.phases.spin, 0);
    this.spin.scale.setScalar(values.sphereScale);
    this.ringGroup.scale.setScalar(values.sphereScale);
    this.ringGroup.rotation.set(0, 0, values.precession);
    this.core.scale.setScalar(values.coreScale);

    this.particleUniforms.uTime.value = sim.phases.time;
    this.particleUniforms.uBrightness.value = values.brightness;
    this.particleUniforms.uPointer.value.set(sim.pointer.x * view.halfWidth, sim.pointer.y * view.halfHeight);
    this.particleUniforms.uPointerActive.value = sim.pointer.active;
    this.particleUniforms.uJitter.value = values.jitter;
    this.particleUniforms.uJitterPhase.value = values.jitterPhase;

    this.coreUniforms.uAlpha.value = 0.9 * values.brightness;
    this.haloUniforms.uAlpha.value = values.brightness;
    this.haloUniforms.uScale.value = values.coreScale;

    RINGS.forEach((_ring, i) => {
      const uniforms = this.ringUniforms[i];
      if (uniforms !== undefined) {
        uniforms.uPhase.value = sim.phases.rings[i] ?? 0;
        uniforms.uAlpha.value = (RINGS[i]?.alpha ?? 0) * values.brightness;
      }
    });

    this.orbitUniforms.uOrbitPhase.value = sim.phases.orbit;
    this.orbitUniforms.uBrightness.value = values.brightness;
    this.filamentUniforms.uFlicker.value = sim.phases.flicker;
    this.filamentUniforms.uFilament.value = values.filament;
    this.filamentUniforms.uBrightness.value = values.brightness;

    const ripples = this.rippleUniforms.uRipples.value;
    for (let i = 0; i < MAX_RIPPLES; i++) {
      const ripple = sim.ripples.ripples[i];
      ripples[i]?.set(ripple?.radius ?? 0, ripple?.alpha ?? 0, 0, 0);
    }
  }

  /** Frees the GPU buffers and the programs. */
  dispose(): void {
    for (const geometry of this.geometries) {
      geometry.dispose();
    }
    for (const item of this.disposables) {
      item.dispose();
    }
  }
}
