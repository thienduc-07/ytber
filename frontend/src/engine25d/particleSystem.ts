import * as THREE from 'three';
import type { ParticleEmitterKind, ParticleEmitterSpec } from './types25d';

/**
 * Deterministic Pooled Painterly Particle System (`particleSystem.ts`)
 *
 * Pure stateless evaluation from `(sceneLocalSec, sceneDurationSec, seed, i, cycle)`
 * with ZERO `Math.random()` calls so interactive scrubbing and WebCodecs export
 * produce identical frame-exact trajectories.
 *
 * Uses pre-allocated pooled `THREE.Sprite` meshes + painted Canvas 2D sprite maps
 * and strictly `.dispose()`s all materials and textures on scene transitions.
 */

export interface ParticleEmitterHandle {
  spec: ParticleEmitterSpec;
  group: THREE.Group;
  updateForTime: (
    localSec: number,
    durationSec: number,
    emitterWorldPos?: THREE.Vector3 | null
  ) => void;
  dispose: () => void;
}

/** Pure stateless integer hash -> deterministic float in [0, 1). ZERO Math.random(). */
function hash01(seed: number, a: number, b: number): number {
  let h = (seed | 0) ^ Math.imul(a | 0, 374761393) ^ Math.imul(b | 0, 668265263);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h = h ^ (h >>> 16);
  return ((h >>> 0) % 100000) / 100000;
}

function createPainterlyParticleTexture(kind: ParticleEmitterKind): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, 128, 128);

  if (kind === 'smoke_puffs') {
    // Delicate hand-painted layered gouache chimney/funnel smoke wisp
    const lobes = [
      [64, 64, 38],
      [48, 56, 25],
      [80, 58, 24],
      [58, 78, 24],
      [72, 48, 22],
    ];
    for (const [lx, ly, lr] of lobes) {
      const g = ctx.createRadialGradient(lx, ly, 4, lx, ly, lr);
      g.addColorStop(0.0, 'rgba(232, 230, 236, 0.78)');
      g.addColorStop(0.55, 'rgba(182, 184, 198, 0.42)');
      g.addColorStop(1.0, 'rgba(140, 146, 168, 0.0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(lx, ly, lr, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (kind === 'dust_kickup') {
    // Phase F: Fine delicate dust mote cluster (NEVER giant blurry brown blobs!)
    const specks = [
      [64, 64, 16],
      [46, 56, 10],
      [82, 68, 9],
      [58, 82, 8],
      [74, 46, 7],
    ];
    for (const [lx, ly, lr] of specks) {
      const g = ctx.createRadialGradient(lx, ly, 1, lx, ly, lr);
      g.addColorStop(0.0, 'rgba(222, 196, 162, 0.65)');
      g.addColorStop(0.6, 'rgba(186, 152, 118, 0.25)');
      g.addColorStop(1.0, 'rgba(148, 114, 88, 0.0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(lx, ly, lr, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (kind === 'sparks_burst') {
    // Crisp fine metallic spark streak
    const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 48);
    g.addColorStop(0.0, 'rgba(255, 250, 228, 0.96)');
    g.addColorStop(0.28, 'rgba(255, 196, 84, 0.85)');
    g.addColorStop(0.65, 'rgba(242, 106, 36, 0.35)');
    g.addColorStop(1.0, 'rgba(220, 56, 12, 0.0)');
    ctx.fillStyle = g;
    ctx.save();
    ctx.translate(64, 64);
    ctx.scale(0.32, 1.0);
    ctx.beginPath();
    ctx.arc(0, 0, 50, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  } else if (kind === 'rain_streaks') {
    // Crisp slanted rain droplet streak
    const g = ctx.createLinearGradient(64, 8, 64, 120);
    g.addColorStop(0, 'rgba(190, 226, 255, 0.0)');
    g.addColorStop(0.35, 'rgba(210, 236, 255, 0.78)');
    g.addColorStop(1, 'rgba(235, 248, 255, 0.0)');
    ctx.fillStyle = g;
    ctx.fillRect(60, 8, 7, 112);
  } else if (kind === 'ghost_wisps') {
    // Phase F: Subtle cool moonlit mist wisp (NEVER neon green glowing orbs!)
    const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 52);
    g.addColorStop(0.0, 'rgba(186, 212, 232, 0.38)');
    g.addColorStop(0.55, 'rgba(128, 162, 194, 0.16)');
    g.addColorStop(1.0, 'rgba(84, 112, 148, 0.0)');
    ctx.fillStyle = g;
    ctx.save();
    ctx.translate(64, 64);
    ctx.scale(1.15, 0.52);
    ctx.beginPath();
    ctx.arc(0, 0, 52, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  } else {
    // fire_embers fine warm cinder
    const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 34);
    g.addColorStop(0.0, 'rgba(255, 246, 214, 0.95)');
    g.addColorStop(0.4, 'rgba(248, 148, 56, 0.72)');
    g.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(64, 64, 34, 0, Math.PI * 2);
    ctx.fill();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export function createDeterministicParticleEmitter(
  spec: ParticleEmitterSpec
): ParticleEmitterHandle {
  const group = new THREE.Group();
  group.name = `Particles_${spec.kind}`;

  const seed = spec.seed ?? 4201;
  const intensity = Math.max(0.3, Math.min(2.2, spec.intensity ?? 1.0));
  const triggerAt = Math.max(0, Math.min(1, spec.triggerAt ?? 0));
  const durationNorm = Math.max(0.08, Math.min(1.0, spec.durationNorm ?? 1.0));

  const baseCounts: Record<ParticleEmitterKind, number> = {
    smoke_puffs: 26,
    sparks_burst: 44,
    fire_embers: 28,
    dust_kickup: 24,
    rain_streaks: 48,
    ghost_wisps: 20,
  };
  const poolSize = Math.min(64, Math.max(10, Math.round(baseCounts[spec.kind] * intensity)));
  const additive = spec.kind === 'sparks_burst' || spec.kind === 'fire_embers';

  const tex = createPainterlyParticleTexture(spec.kind);
  const tintColor = spec.colorHex ? new THREE.Color(spec.colorHex) : new THREE.Color(0xffffff);

  const sprites: THREE.Sprite[] = [];
  const materials: THREE.SpriteMaterial[] = [];

  for (let i = 0; i < poolSize; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: tintColor.clone(),
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
      fog: spec.kind !== 'sparks_burst',
    });
    const sp = new THREE.Sprite(mat);
    sp.visible = false;
    group.add(sp);
    sprites.push(sp);
    materials.push(mat);
  }

  const defaultOrigin = new THREE.Vector3(
    spec.position?.[0] ?? 0,
    spec.position?.[1] ?? 1.2,
    spec.position?.[2] ?? 0
  );
  const offset = new THREE.Vector3(
    spec.attachOffset?.[0] ?? 0,
    spec.attachOffset?.[1] ?? 0,
    spec.attachOffset?.[2] ?? 0
  );

  const updateForTime = (
    localSec: number,
    durationSec: number,
    emitterWorldPos?: THREE.Vector3 | null
  ) => {
    const dur = Math.max(0.5, durationSec);
    const triggerSec = triggerAt * dur;
    const activeEndSec = Math.min(dur + 2.0, (triggerAt + durationNorm) * dur);
    const origin = emitterWorldPos ? emitterWorldPos.clone().add(offset) : defaultOrigin;

    const sinceTrigger = localSec - triggerSec;

    for (let i = 0; i < poolSize; i++) {
      const sp = sprites[i];
      const mat = materials[i];

      if (sinceTrigger < 0) {
        sp.visible = false;
        continue;
      }

      if (spec.kind === 'sparks_burst') {
        // Ballistic burst triggered right at `triggerSec` (bright fiery fountain arcs!)
        const delay = hash01(seed, i, 1) * 0.32;
        const life = 0.85 + hash01(seed, i, 2) * 0.78;
        const age = sinceTrigger - delay;
        if (age < 0 || age > life) {
          sp.visible = false;
          continue;
        }
        const u = age / life;
        const az = hash01(seed, i, 3) * Math.PI * 2;
        const speedH = (1.8 + hash01(seed, i, 4) * 3.8) * intensity;
        const speedY = (3.0 + hash01(seed, i, 5) * 4.6) * intensity;
        const vx = Math.cos(az) * speedH;
        const vz = Math.sin(az) * speedH;

        sp.position.set(
          origin.x + vx * age,
          Math.max(0.12, origin.y + speedY * age - 4.9 * age * age),
          origin.z + vz * age
        );
        const s = (0.28 + hash01(seed, i, 6) * 0.36) * (1 - u * 0.52);
        sp.scale.set(s * 0.85, s * 1.95, 1);
        mat.opacity = Math.min(1, (1 - u) * 1.5);
        sp.visible = true;
      } else if (spec.kind === 'dust_kickup') {
        const delay = hash01(seed, i, 11) * 0.42;
        const life = 1.2 + hash01(seed, i, 12) * 0.9;
        const age = sinceTrigger - delay;
        if (age < 0 || age > life) {
          sp.visible = false;
          continue;
        }
        const u = age / life;
        const az = hash01(seed, i, 13) * Math.PI * 2;
        const rad = (0.35 + hash01(seed, i, 14) * 1.65) * Math.sqrt(u) * intensity;
        const rise = (0.12 + hash01(seed, i, 15) * 0.65) * u;
        sp.position.set(
          origin.x + Math.cos(az) * rad,
          Math.min(1.05, origin.y + rise),
          Math.min(1.4, origin.z + Math.sin(az) * rad) // Keep strictly away from camera lens!
        );
        const s = (0.16 + u * 0.26) * (0.7 + hash01(seed, i, 16) * 0.45);
        sp.scale.set(s, s * 0.85, 1);
        mat.opacity = Math.sin(u * Math.PI) * 0.30;
        sp.visible = true;
      } else if (spec.kind === 'smoke_puffs') {
        // Continuous rising painterly chimney smoke stream
        if (localSec > activeEndSec + 1.6) {
          sp.visible = false;
          continue;
        }
        const life = 1.55 + hash01(seed, i, 21) * 0.65;
        const phase = (i / poolSize) * life;
        const tRel = sinceTrigger + phase;
        const cycle = Math.floor(tRel / life);
        const age = tRel - cycle * life;
        const emitTime = localSec - age;
        if (emitTime < triggerSec - 0.1 || emitTime > activeEndSec) {
          sp.visible = false;
          continue;
        }
        const u = age / life;
        const driftX = (hash01(seed, i, cycle + 31) - 0.35) * 1.45 * u;
        const driftZ = -(0.85 + hash01(seed, i, cycle + 41) * 1.8) * u;
        const riseY = (1.35 + hash01(seed, i, cycle + 51) * 1.3) * Math.pow(u, 0.85);
        sp.position.set(origin.x + driftX, origin.y + riseY, origin.z + driftZ);
        const s = (0.34 + u * 1.25) * (0.8 + hash01(seed, i, cycle + 61) * 0.4) * intensity;
        sp.scale.set(s, s * 0.92, 1);
        mat.opacity = Math.min(1, u * 4.5) * (1 - u) * 0.86;
        sp.visible = true;
      } else if (spec.kind === 'rain_streaks') {
        const life = 0.7 + hash01(seed, i, 71) * 0.35;
        const tRel = sinceTrigger + (i / poolSize) * life;
        const cycle = Math.floor(tRel / life);
        const u = (tRel - cycle * life) / life;
        const rx = origin.x + (hash01(seed, i, cycle + 72) - 0.5) * 9.5;
        const rz = origin.z + (hash01(seed, i, cycle + 73) - 0.5) * 9.5;
        const ry = 5.4 - u * 5.8;
        sp.position.set(rx - u * 0.35, ry, rz);
        sp.scale.set(0.08, 0.72, 1);
        mat.opacity = Math.sin(u * Math.PI) * 0.65;
        sp.visible = true;
      } else if (spec.kind === 'fire_embers') {
        const life = 1.6 + hash01(seed, i, 81) * 1.0;
        const tRel = sinceTrigger + (i / poolSize) * life;
        const cycle = Math.floor(tRel / life);
        const u = (tRel - cycle * life) / life;
        const spreadX = (hash01(seed, i, cycle + 82) - 0.5) * 4.2;
        const spreadZ = (hash01(seed, i, cycle + 83) - 0.5) * 4.2;
        sp.position.set(
          origin.x + spreadX + Math.sin(localSec * 2.4 + i) * 0.25,
          origin.y + u * 3.4,
          origin.z + spreadZ
        );
        const s = (0.1 + hash01(seed, i, 84) * 0.14) * (1 - u * 0.5);
        sp.scale.set(s, s, 1);
        mat.opacity = Math.sin(u * Math.PI) * 0.92;
        sp.visible = true;
      } else {
        // ghost_wisps — subtle drifting cool mist wisps (never giant green blobs!)
        const life = 2.8 + hash01(seed, i, 91) * 1.4;
        const tRel = sinceTrigger + (i / poolSize) * life;
        const cycle = Math.floor(tRel / life);
        const u = (tRel - cycle * life) / life;
        const ang = hash01(seed, i, cycle + 92) * Math.PI * 2 + localSec * 0.32;
        const rad = 1.1 + hash01(seed, i, cycle + 93) * 2.8;
        sp.position.set(
          origin.x + Math.cos(ang) * rad,
          origin.y + 0.35 + u * 1.85 + Math.sin(localSec * 1.4 + i) * 0.14,
          Math.min(1.2, origin.z + Math.sin(ang) * rad)
        );
        const s = 0.28 + hash01(seed, i, 94) * 0.36;
        sp.scale.set(s * 1.4, s * 0.65, 1);
        mat.opacity = Math.sin(u * Math.PI) * 0.24;
        sp.visible = true;
      }
    }
  };

  const dispose = () => {
    for (const m of materials) m.dispose();
    tex.dispose();
    group.parent?.remove(group);
  };

  return { spec, group, updateForTime, dispose };
}
