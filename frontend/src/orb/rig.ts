/**
 * The three.js objects of the orb: they are built once per quality and only their uniforms and
 * transforms change per frame. No geometry is created while the orb runs (plan § 5). Kept apart
 * from the React component so that it can be read and disposed on its own.
 */
import * as THREE from "three";
import { derivePalette, type OrbPalette } from "./palette";
import { filamentSegments, fibonacciSphere, orbitSpecs, particleSeeds } from "./particles";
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

/** The ring layout: radius, line width, dashes, tilt around x and z, and brightness. */
const RINGS = [
  { radius: 0.6, width: 0.018, dashes: 36, tiltX: 1.25, tiltZ: 0.2, alpha: 0.7 },
  { radius: 0.8, width: 0.01, dashes: 60, tiltX: 0.55, tiltZ: -0.4, alpha: 0.5 },
  { radius: 1.14, width: 0.006, dashes: 90, tiltX: 1.0, tiltZ: 0.7, alpha: 0.45 },
  { radius: 1.26, width: 0.014, dashes: 48, tiltX: 1.45, tiltZ: 1.1, alpha: 0.6 },
] as const;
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

/** Converts `#rrggbb` to the 0 to 1 components the shaders use (sRGB as is: the shaders write it unchanged). */
export function hexToUnit(hex: string): THREE.Vector3 {
  const value = (offset: number): number => parseInt(hex.slice(offset, offset + 2), 16) / 255;
  return new THREE.Vector3(value(1), value(3), value(5));
}

/** The uniforms of one ring. Built by a function so that the type stays assignable to a uniform record. */
function ringUniformSet(dashes: number) {
  return {
    uColor: { value: new THREE.Vector3() },
    uPhase: { value: 0 },
    uDashes: { value: dashes },
    uAlpha: { value: 1 },
  };
}
type RingUniforms = ReturnType<typeof ringUniformSet>;

export class OrbRig {
  readonly root = new THREE.Group();
  /** The sphere and everything in it: it spins and breathes. */
  private readonly spin = new THREE.Group();
  private readonly disposables: { dispose: () => void }[] = [];

  private readonly particleUniforms = {
    uTime: { value: 0 },
    uPixelRatio: { value: 1 },
    uBrightness: { value: 1 },
    uPointer: { value: new THREE.Vector2() },
    uPointerActive: { value: 0 },
    uPrimary: { value: new THREE.Vector3() },
    uSecondary: { value: new THREE.Vector3() },
    uCore: { value: new THREE.Vector3() },
  };
  private readonly coreUniforms = {
    uPrimary: { value: new THREE.Vector3() },
    uCore: { value: new THREE.Vector3() },
    uAlpha: { value: 1 },
  };
  private readonly haloUniforms = { uColor: { value: new THREE.Vector3() }, uAlpha: { value: 0.3 } };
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

    // Sphere of particles.
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(fibonacciSphere(count, PARTICLE_SEED_RADIUS), 3));
    particleGeometry.setAttribute("aSeed", new THREE.BufferAttribute(particleSeeds(count), 1));
    const particleMaterial = this.material(PARTICLE_VERT, PARTICLE_FRAG, this.particleUniforms);
    this.particles = new THREE.Points(particleGeometry, particleMaterial);
    this.particles.frustumCulled = false;
    this.spin.add(this.particles);

    // Rings: flat, dashed by angle in the fragment shader.
    for (const ring of RINGS) {
      const uniforms = ringUniformSet(ring.dashes);
      this.ringUniforms.push(uniforms);
      const geometry = new THREE.RingGeometry(ring.radius - ring.width / 2, ring.radius + ring.width / 2, RING_SEGMENTS, 1);
      const mesh = new THREE.Mesh(geometry, this.material(RING_VERT, RING_FRAG, uniforms));
      mesh.rotation.set(ring.tiltX, 0, ring.tiltZ);
      mesh.frustumCulled = false;
      this.rings.push(mesh);
      this.spin.add(mesh);
    }

    // Particles in orbit, each with a short trail that fades.
    const specs = orbitSpecs(40);
    const vertices = specs.length * TRAIL_POINTS;
    const orbitGeometry = new THREE.BufferGeometry();
    const orbitAttributes = {
      aPhase: new Float32Array(vertices),
      aRatio: new Float32Array(vertices),
      aRadius: new Float32Array(vertices),
      aTilt: new Float32Array(vertices),
      aTrail: new Float32Array(vertices),
    };
    specs.forEach((spec, particle) => {
      for (let point = 0; point < TRAIL_POINTS; point++) {
        const v = particle * TRAIL_POINTS + point;
        orbitAttributes.aPhase[v] = spec.phase;
        orbitAttributes.aRatio[v] = spec.ratio;
        orbitAttributes.aRadius[v] = spec.radius;
        orbitAttributes.aTilt[v] = spec.tilt;
        orbitAttributes.aTrail[v] = point;
      }
    });
    orbitGeometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(vertices * 3), 3));
    for (const [name, values] of Object.entries(orbitAttributes)) {
      orbitGeometry.setAttribute(name, new THREE.BufferAttribute(values, 1));
    }
    const orbit = new THREE.Points(orbitGeometry, this.material(ORBIT_VERT, ORBIT_FRAG, this.orbitUniforms));
    orbit.frustumCulled = false;
    this.spin.add(orbit);

    // Filaments: 48 segments from radius 0.35 to 0.95.
    const segments = filamentSegments(48);
    const filamentGeometry = new THREE.BufferGeometry();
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

    // Core: a fresnel sphere, and a halo behind it.
    const coreGeometry = new THREE.SphereGeometry(CORE_RADIUS, 48, 32);
    this.core = new THREE.Mesh(coreGeometry, this.material(CORE_VERT, CORE_FRAG, this.coreUniforms));
    this.root.add(this.core);
    this.halo = new THREE.Mesh(new THREE.PlaneGeometry(HALO_SIZE, HALO_SIZE), this.material(HALO_VERT, HALO_FRAG, this.haloUniforms));
    this.halo.position.z = -0.05;
    this.root.add(this.halo);

    // Ripples: one quad facing the camera.
    this.ripples = new THREE.Mesh(new THREE.PlaneGeometry(RIPPLE_SIZE, RIPPLE_SIZE), this.material(RIPPLE_VERT, RIPPLE_FRAG, this.rippleUniforms));
    this.ripples.frustumCulled = false;
    this.root.add(this.ripples);

    this.setPalette(options.palette);
  }

  private material(vertexShader: string, fragmentShader: string, uniforms: Record<string, THREE.IUniform>): THREE.ShaderMaterial {
    const material = new THREE.ShaderMaterial({
      vertexShader,
      fragmentShader,
      uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    this.disposables.push(material);
    return material;
  }

  /** Sets the colours of the orb from the two colours of the user. */
  setPalette(palette: OrbPalette): void {
    const derived = derivePalette(palette);
    const primary = hexToUnit(derived.primary);
    const secondary = hexToUnit(derived.secondary);
    const core = hexToUnit(derived.core);
    this.particleUniforms.uPrimary.value.copy(primary);
    this.particleUniforms.uSecondary.value.copy(secondary);
    this.particleUniforms.uCore.value.copy(core);
    this.coreUniforms.uPrimary.value.copy(primary);
    this.coreUniforms.uCore.value.copy(core);
    this.haloUniforms.uColor.value.copy(primary);
    for (const uniforms of this.ringUniforms) {
      uniforms.uColor.value.copy(primary);
    }
    this.orbitUniforms.uColor.value.copy(core);
    this.filamentUniforms.uPrimary.value.copy(primary);
    this.filamentUniforms.uSecondary.value.copy(secondary);
    this.rippleUniforms.uColor.value.copy(primary);
  }

  /** Writes one frame of the simulation into the uniforms and transforms. */
  update(sim: SimState, view: ViewExtent): void {
    const values = frameValues(sim);
    this.spin.rotation.set(SPIN_TILT, sim.phases.spin, 0);
    this.spin.scale.setScalar(values.sphereScale);
    this.core.scale.setScalar(values.coreScale);

    this.particleUniforms.uTime.value = sim.phases.time;
    this.particleUniforms.uBrightness.value = values.brightness;
    this.particleUniforms.uPointer.value.set(sim.pointer.x * view.halfWidth, sim.pointer.y * view.halfHeight);
    this.particleUniforms.uPointerActive.value = sim.pointer.active;

    this.coreUniforms.uAlpha.value = 0.9 * values.brightness;
    this.haloUniforms.uAlpha.value = 0.3 * values.brightness;

    RINGS.forEach((ring, i) => {
      const uniforms = this.ringUniforms[i];
      if (uniforms !== undefined) {
        uniforms.uPhase.value = sim.phases.rings[i] ?? 0;
        uniforms.uAlpha.value = ring.alpha * values.brightness;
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
    this.particles.geometry.dispose();
    for (const mesh of this.rings) {
      mesh.geometry.dispose();
    }
    this.core.geometry.dispose();
    this.halo.geometry.dispose();
    this.ripples.geometry.dispose();
    for (const object of this.spin.children) {
      if (object instanceof THREE.Points || object instanceof THREE.LineSegments) {
        object.geometry.dispose();
      }
    }
    for (const item of this.disposables) {
      item.dispose();
    }
  }
}
