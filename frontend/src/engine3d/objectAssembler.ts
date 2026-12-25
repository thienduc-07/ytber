/**
 * Infinite 3D Object Assembler (`frontend/src/engine3d/objectAssembler.ts`).
 *
 * ZERO hardcoded topic models: builds ANY 3D object on earth from 13 declarative shapes:
 *   `box`, `rounded_box`, `cylinder`, `capsule`, `sphere`, `cone`, `torus`, `arch`,
 *   `truss_beam`, `tube_spline`, `curved_ribbon`, `extrude_svg` (Three.js `SVGLoader` ->
 *   `ExtrudeGeometry`), and `plane_svg` (RGBA transparent texture rejecting grey rectangles),
 *   plus `instancedScatter` (`grid`, `along_path`, `scatter`).
 */

import * as THREE from 'three';
import { SVGLoader } from 'three/examples/jsm/loaders/SVGLoader.js';
import type { InstanceRuleV7, Object3DSpecV7, ObjectPartV7, PropOverrideV7 } from './typesV7';
import {
  addToonOutline,
  createToonMaterial,
  DisposableBag,
  INK_HEX,
  seededRand,
} from './toonMaterials';

export interface AssembledObjectV7 {
  id: string;
  spec: Object3DSpecV7;
  root: THREE.Group;
  basePosition: THREE.Vector3;
  baseRotation: THREE.Euler;
  baseScale: THREE.Vector3;
  flexMeshes: Array<{
    mesh: THREE.Mesh;
    flexRole: string;
    origPositions: Float32Array;
  }>;
  planeMaterials: THREE.MeshBasicMaterial[];
  resetToBase: () => void;
  updateAnimation: (timeSec: number, beatNorm: number) => void;
  applyOverride: (ov: PropOverrideV7, beatNorm: number, svgCache?: Map<string, HTMLImageElement>) => void;
}

const _svgLoader = new SVGLoader();

function createRoundedBoxGeometry(w: number, h: number, d: number, r = 0.08): THREE.BufferGeometry {
  const rr = Math.min(r, w * 0.28, h * 0.28);
  const shape = new THREE.Shape();
  const hw = w / 2;
  const hh = h / 2;
  shape.moveTo(-hw + rr, -hh);
  shape.lineTo(hw - rr, -hh);
  shape.quadraticCurveTo(hw, -hh, hw, -hh + rr);
  shape.lineTo(hw, hh - rr);
  shape.quadraticCurveTo(hw, hh, hw - rr, hh);
  shape.lineTo(-hw + rr, hh);
  shape.quadraticCurveTo(-hw, hh, -hw, hh - rr);
  shape.lineTo(-hw, -hh + rr);
  shape.quadraticCurveTo(-hw, -hh, -hw + rr, -hh);
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.05, d - rr * 2),
    bevelEnabled: true,
    bevelSegments: 2,
    steps: 1,
    bevelSize: rr,
    bevelThickness: rr,
  });
  geo.center();
  return geo;
}

function createArchGeometry(w: number, h: number, d: number): THREE.BufferGeometry {
  const outerR = w / 2;
  const innerR = outerR * 0.62;
  const legH = Math.max(0.2, h - outerR);
  const shape = new THREE.Shape();
  shape.moveTo(-outerR, 0);
  shape.lineTo(-innerR, 0);
  shape.lineTo(-innerR, legH);
  shape.absarc(0, legH, innerR, Math.PI, 0, true);
  shape.lineTo(innerR, 0);
  shape.lineTo(outerR, 0);
  shape.lineTo(outerR, legH);
  shape.absarc(0, legH, outerR, 0, Math.PI, false);
  shape.closePath();
  const geo = new THREE.ExtrudeGeometry(shape, { depth: d, bevelEnabled: false });
  geo.translate(0, 0, -d / 2);
  return geo;
}

function createTrussBeamGroup(
  part: ObjectPartV7,
  mat: THREE.Material,
  bag: DisposableBag
): THREE.Group {
  const g = new THREE.Group();
  const sc = part.scale || [0.35, 2.0, 0.35];
  const w = Math.max(0.15, sc[0]);
  const h = Math.max(0.4, sc[1]);
  const d = Math.max(0.15, sc[2]);
  const barT = Math.min(w, d) * 0.22;

  // 4 corner posts
  for (const sx of [-w / 2, w / 2]) {
    for (const sz of [-d / 2, d / 2]) {
      const post = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(barT, h, barT)), mat);
      post.position.set(sx, 0, sz);
      post.castShadow = true;
      addToonOutline(post, bag);
      g.add(post);
    }
  }
  // Diagonal cross-braces
  const rungs = Math.max(2, Math.min(6, Math.round(h / 0.6)));
  const rungH = h / rungs;
  const diagLen = Math.hypot(w, rungH);
  const diagAng = Math.atan2(w, rungH);
  for (let i = 0; i < rungs; i++) {
    const cy = -h / 2 + (i + 0.5) * rungH;
    const brace = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(barT * 0.85, diagLen, barT * 0.85)), mat);
    brace.position.set(0, cy, d / 2);
    brace.rotation.z = i % 2 === 0 ? diagAng : -diagAng;
    addToonOutline(brace, bag);
    g.add(brace);
  }
  return g;
}

/**
 * Real Three.js `SVGLoader` -> `ExtrudeGeometry` converter for `shape: "extrude_svg"`.
 * Accepts either a raw SVG path string (`part.svgPath`) or full `<svg>...</svg>` (`part.svgMarkup`),
 * centers & normalizes cleanly, applies 3-band cel-shading + `#18181D` ink outline,
 * and safely falls back to a rounded shape if the path is empty/malformed.
 */
function createExtrudeSvgGeometry(part: ObjectPartV7, bag: DisposableBag): THREE.BufferGeometry {
  const depth = Math.max(0.05, part.depth ?? 0.45);
  const bevel = Math.min(0.15, Math.max(0.0, part.bevel ?? 0.04));

  let svgString = '';
  if (part.svgMarkup && part.svgMarkup.includes('<svg')) {
    svgString = part.svgMarkup;
  } else if (part.svgPath && part.svgPath.trim().length > 4) {
    svgString = `<svg xmlns="http://www.w3.org/2000/svg"><path d="${part.svgPath.trim()}"/></svg>`;
  }

  if (svgString) {
    try {
      const parsed = _svgLoader.parse(svgString);
      const shapes: THREE.Shape[] = [];
      for (const path of parsed.paths) {
        const created = SVGLoader.createShapes(path);
        for (const s of created) shapes.push(s);
      }
      if (shapes.length > 0) {
        const geo = new THREE.ExtrudeGeometry(shapes, {
          depth,
          bevelEnabled: bevel > 0.001,
          bevelSegments: 2,
          steps: 1,
          bevelSize: bevel,
          bevelThickness: bevel,
        });
        geo.computeBoundingBox();
        if (geo.boundingBox) {
          const size = new THREE.Vector3();
          geo.boundingBox.getSize(size);
          const maxDim = Math.max(size.x, size.y, 0.001);
          // Normalize very large viewBox coordinates (e.g. 0..128) cleanly down to world ~3.0m
          if (maxDim > 8.0) {
            const normScale = 3.2 / maxDim;
            geo.scale(normScale, normScale, 1.0);
          }
          // Flip Y only when parsed from screen-coordinate SVG (> 8 units)
          if (maxDim > 8.0) {
            geo.scale(1, -1, 1);
          }
        }
        geo.center();
        geo.computeVertexNormals();
        return bag.trackGeometry(geo);
      }
    } catch {
      // Safe fallback below
    }
  }
  return bag.trackGeometry(createRoundedBoxGeometry(2.0, 1.2, depth, 0.12));
}

function createPlaneSvgTexture(
  svgMarkup: string | null | undefined,
  _label: string,
  color: string,
  bag: DisposableBag,
  svgCache?: Map<string, HTMLImageElement>
): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, 512, 512);

  let drewSvg = false;
  if (svgMarkup && svgCache?.has(svgMarkup)) {
    const img = svgCache.get(svgMarkup)!;
    // Preserve aspect ratio cleanly inside transparent RGBA canvas
    const iw = img.naturalWidth || img.width || 512;
    const ih = img.naturalHeight || img.height || 512;
    const scale = Math.min(480 / Math.max(1, iw), 480 / Math.max(1, ih));
    const dw = iw * scale;
    const dh = ih * scale;
    ctx.drawImage(img, (512 - dw) / 2, (512 - dh) / 2, dw, dh);
    drewSvg = true;
  }

  if (!drewSvg) {
    // Clean minimal flat-cartoon emblem fallback — NEVER draws a yellow box or printed text card!
    ctx.fillStyle = color || '#38BDF8';
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 14;
    ctx.beginPath();
    ctx.arc(256, 256, 128, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#F8FAFC';
    ctx.beginPath();
    ctx.arc(256, 256, 52, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  const tex = bag.trackTexture(new THREE.CanvasTexture(canvas));
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function buildSingleObjectInstance(
  spec: Object3DSpecV7,
  bag: DisposableBag,
  svgCache?: Map<string, HTMLImageElement>,
  paletteAccent?: string
): {
  group: THREE.Group;
  flexMeshes: AssembledObjectV7['flexMeshes'];
  planeMaterials: THREE.MeshBasicMaterial[];
} {
  const group = new THREE.Group();
  const flexMeshes: AssembledObjectV7['flexMeshes'] = [];
  const planeMaterials: THREE.MeshBasicMaterial[] = [];

  const fallbackColor = paletteAccent || '#E2E8F0';
  const hasAuthoredParts = Array.isArray(spec.parts) && spec.parts.length > 0;
  const fallbackSvg = spec.svgMarkup
    || (spec.currentState ? spec.svgStates?.[spec.currentState] : undefined)
    || Object.values(spec.svgStates || {})[0];
  if (!hasAuthoredParts && !fallbackSvg) {
    group.userData = { objectId: spec.id, missingGeometry: true };
    console.warn(`[V7ObjectAssembler] Object3D "${spec.id}" has no parts or SVG; omitted fallback geometry.`);
    return { group, flexMeshes, planeMaterials };
  }
  // Preserve authored parts/SVG. Never invent a solid rounded box for an empty prop spec.
  const parts = hasAuthoredParts
    ? spec.parts!
    : [{
        shape: 'plane_svg' as ObjectPartV7['shape'],
        position: [0, 0.7, 0] as [number, number, number],
        scale: [1.4, 1.4, 0.4] as [number, number, number],
        color: fallbackColor,
        svgMarkup: fallbackSvg,
      }];

  for (const part of parts) {
    if (part.visible === false) continue;
    const pos = part.position || [0, 0, 0];
    const rot = part.rotation || [0, 0, 0];
    const sc = part.scale || [1, 1, 1];
    const mat = createToonMaterial(part.color || '#E2E8F0', bag, {
      surface: part.surface,
      svgCache,
    });

    if (part.shape === 'truss_beam') {
      const truss = createTrussBeamGroup(part, mat, bag);
      truss.position.set(pos[0], pos[1], pos[2]);
      truss.rotation.set(rot[0], rot[1], rot[2]);
      group.add(truss);
      continue;
    }

    if (part.shape === 'plane_svg') {
      const activeSvg =
        (spec.currentState && spec.svgStates?.[spec.currentState]) ||
        part.svgMarkup ||
        spec.svgMarkup;
      const tex = createPlaneSvgTexture(activeSvg, spec.label || spec.id, part.color || '#FEF08A', bag, svgCache);
      const planeMat = bag.trackMaterial(
        new THREE.MeshBasicMaterial({
          map: tex,
          transparent: true,
          alphaTest: 0.08,
          side: THREE.DoubleSide,
        })
      );
      planeMaterials.push(planeMat);
      const planeGeo = bag.trackGeometry(new THREE.PlaneGeometry(sc[0] || 1.6, sc[1] || 1.0));
      const mesh = new THREE.Mesh(planeGeo, planeMat);
      mesh.position.set(pos[0], pos[1], pos[2]);
      mesh.rotation.set(rot[0], rot[1], rot[2]);
      group.add(mesh);
      continue;
    }

    let geo: THREE.BufferGeometry;
    let useHullOutline = false;
    const isFlex = Boolean(part.flexRole && part.flexRole !== 'none');

    switch (part.shape) {
      case 'rounded_box':
        geo = bag.trackGeometry(createRoundedBoxGeometry(sc[0], sc[1], sc[2], 0.08));
        break;
      case 'cylinder':
        geo = bag.trackGeometry(new THREE.CylinderGeometry(sc[0] * 0.5, sc[2] * 0.5, sc[1], 18));
        useHullOutline = true;
        break;
      case 'capsule':
        geo = bag.trackGeometry(new THREE.CapsuleGeometry(sc[0] * 0.5, Math.max(0.2, sc[1]), 8, 18));
        useHullOutline = true;
        break;
      case 'sphere':
        geo = bag.trackGeometry(new THREE.SphereGeometry(sc[0] * 0.5, 20, 16));
        geo.scale(1, sc[1] / Math.max(0.01, sc[0]), sc[2] / Math.max(0.01, sc[0]));
        useHullOutline = true;
        break;
      case 'cone':
        geo = bag.trackGeometry(new THREE.ConeGeometry(sc[0] * 0.5, sc[1], 14));
        useHullOutline = true;
        break;
      case 'torus':
        geo = bag.trackGeometry(new THREE.TorusGeometry(sc[0] * 0.5, Math.max(0.05, part.radius ?? 0.16), 12, 26));
        useHullOutline = true;
        break;
      case 'arch':
        geo = bag.trackGeometry(createArchGeometry(sc[0], sc[1], sc[2]));
        break;
      case 'tube_spline': {
        const pts = (part.points?.length ? part.points : [[0, 0, 0], [0, 1.5, 0], [1.2, 2.2, 0]]).map(
          (p) => new THREE.Vector3(p[0], p[1], p[2])
        );
        const curve = new THREE.CatmullRomCurve3(pts);
        geo = bag.trackGeometry(new THREE.TubeGeometry(curve, 24, part.radius ?? 0.12, 10, false));
        useHullOutline = true;
        break;
      }
      case 'curved_ribbon': {
        const pts = (part.points?.length ? part.points : [[-1.5, 0, 0], [0, 0.8, 0], [1.5, 0, 0]]).map(
          (p) => new THREE.Vector3(p[0], p[1], p[2])
        );
        const curve = new THREE.CatmullRomCurve3(pts);
        geo = bag.trackGeometry(new THREE.TubeGeometry(curve, 20, part.radius ?? 0.16, 4, false));
        geo.scale(1, 0.35, 1.4);
        break;
      }
      case 'extrude_svg': {
        geo = createExtrudeSvgGeometry(part, bag);
        geo.scale(sc[0], sc[1], sc[2]);
        useHullOutline = true;
        break;
      }
      case 'box':
      default: {
        // Subdivide flex wings/beams cleanly so `flex_bend` deforms into a smooth parabolic arc!
        const segX = isFlex ? 16 : 1;
        const segZ = isFlex ? 4 : 1;
        geo = bag.trackGeometry(new THREE.BoxGeometry(sc[0], sc[1], sc[2], segX, 1, segZ));
        break;
      }
    }

    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(pos[0], pos[1], pos[2]);
    mesh.rotation.set(rot[0], rot[1], rot[2]);
    mesh.castShadow = part.castShadow !== false;
    mesh.receiveShadow = part.receiveShadow !== false;
    mesh.name = part.id || `${spec.id}_part`;

    if (part.outline !== false) {
      addToonOutline(mesh, bag, {
        thresholdDeg: isFlex ? 36 : 26,
        useHull: useHullOutline && !isFlex,
        hullScale: 1.035,
      });
    }

    if (isFlex) {
      const posAttr = mesh.geometry.attributes.position as THREE.BufferAttribute;
      flexMeshes.push({
        mesh,
        flexRole: part.flexRole!,
        origPositions: new Float32Array(posAttr.array as Float32Array),
      });
    }

    group.add(mesh);
  }

  return { group, flexMeshes, planeMaterials };
}

function buildInstanceTransforms(rule: InstanceRuleV7): Array<{ pos: [number, number, number]; yaw: number; scale: number }> {
  const out: Array<{ pos: [number, number, number]; yaw: number; scale: number }> = [];
  const rng = seededRand(rule.seed ?? 101);
  const minS = rule.minScale ?? 0.92;
  const maxS = rule.maxScale ?? 1.08;

  if (rule.mode === 'grid') {
    const rows = Math.min(12, Math.max(1, rule.rows ?? 2));
    const cols = Math.min(12, Math.max(1, rule.cols ?? 4));
    const sx = rule.spacingX ?? 3.0;
    const sz = rule.spacingZ ?? 3.0;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        out.push({
          pos: [(c - (cols - 1) / 2) * sx, 0, (r - (rows - 1) / 2) * sz],
          yaw: rule.randomYaw ? (rng() - 0.5) * 0.4 : 0,
          scale: minS + rng() * (maxS - minS),
        });
      }
    }
  } else if (rule.mode === 'along_path') {
    const pts = rule.pathPoints || [];
    if (pts.length > 0) {
      const count = Math.min(60, Math.max(1, rule.count ?? pts.length));
      for (let i = 0; i < count; i++) {
        const pt = pts[i % pts.length];
        out.push({
          pos: [pt[0], pt[1], pt[2]],
          yaw: rule.randomYaw ? (rng() - 0.5) * 0.3 : 0,
          scale: minS + rng() * (maxS - minS),
        });
      }
    }
  } else {
    const count = Math.min(60, Math.max(1, rule.count ?? 8));
    const area = rule.areaSize || [16, 0, 16];
    for (let i = 0; i < count; i++) {
      out.push({
        pos: [(rng() - 0.5) * area[0], (rng() - 0.5) * area[1], (rng() - 0.5) * area[2]],
        yaw: rule.randomYaw ? rng() * Math.PI * 2 : 0,
        scale: minS + rng() * (maxS - minS),
      });
    }
  }
  return out;
}

export function assembleObject3DV7(
  spec: Object3DSpecV7,
  bag: DisposableBag,
  svgCache?: Map<string, HTMLImageElement>,
  paletteAccent?: string
): AssembledObjectV7 {
  const root = new THREE.Group();
  root.name = `obj3d_${spec.id}`;

  const flexMeshes: AssembledObjectV7['flexMeshes'] = [];
  const planeMaterials: THREE.MeshBasicMaterial[] = [];

  if (spec.instanceRule) {
    const transforms = buildInstanceTransforms(spec.instanceRule);
    for (const tr of transforms) {
      const built = buildSingleObjectInstance(spec, bag, svgCache, paletteAccent);
      built.group.position.set(tr.pos[0], tr.pos[1], tr.pos[2]);
      built.group.rotation.y = tr.yaw;
      built.group.scale.setScalar(tr.scale);
      root.add(built.group);
      flexMeshes.push(...built.flexMeshes);
      planeMaterials.push(...built.planeMaterials);
    }
  } else {
    const built = buildSingleObjectInstance(spec, bag, svgCache, paletteAccent);
    root.add(built.group);
    flexMeshes.push(...built.flexMeshes);
    planeMaterials.push(...built.planeMaterials);
  }

  const basePos = spec.position || [0, 0, 0];
  const baseRot = spec.rotation || [0, 0, 0];
  const baseSc = spec.scale || [1, 1, 1];
  const basePosition = new THREE.Vector3(basePos[0], basePos[1], basePos[2]);
  const baseRotation = new THREE.Euler(baseRot[0], baseRot[1], baseRot[2]);
  const baseScale = new THREE.Vector3(baseSc[0], baseSc[1], baseSc[2]);

  const resetToBase = () => {
    root.visible = spec.visible !== false;
    root.position.copy(basePosition);
    root.rotation.copy(baseRotation);
    root.scale.copy(baseScale);
  };
  resetToBase();

  const applyOverride = (
    ov: PropOverrideV7,
    beatNorm: number,
    cache?: Map<string, HTMLImageElement>
  ) => {
    if (typeof ov.visible === 'boolean') {
      root.visible = ov.visible;
    }
    if (ov.position && ov.position.length >= 3) {
      root.position.set(ov.position[0], ov.position[1], ov.position[2]);
    }
    if (typeof ov.scale === 'number' && ov.scale > 0) {
      root.scale.setScalar(ov.scale);
    }
    // Zero-Regression Rule 7.3: Clamp static prop tilt strictly within [-12°, +12°]
    if (typeof ov.rotationDeg === 'number') {
      const clampedDeg = Math.max(-12, Math.min(12, ov.rotationDeg));
      root.rotation.z = THREE.MathUtils.degToRad(clampedDeg);
    }
    if (ov.motion === 'exit_offscreen') {
      const ease = Math.min(1, Math.max(0, beatNorm));
      root.position.x = basePosition.x + ease * ease * 14.0;
      if (ease >= 0.96) root.visible = false;
    } else if (ov.motion === 'enter_from_side') {
      const ease = 1 - Math.pow(1 - Math.min(1, Math.max(0, beatNorm)), 3);
      root.position.x = basePosition.x - (1 - ease) * 10.0;
    } else if (ov.motion === 'pass_across') {
      root.position.x = -8.0 + beatNorm * 16.0;
      root.position.y = basePosition.y + Math.abs(Math.sin(beatNorm * Math.PI * 5)) * 0.25;
    } else if (ov.motion === 'shake_vibrate') {
      root.position.x = basePosition.x + Math.sin(beatNorm * Math.PI * 18) * 0.08;
    } else if (ov.motion === 'swing_use') {
      root.rotation.z = THREE.MathUtils.degToRad(Math.sin(beatNorm * Math.PI * 4) * 11);
    }

    // Safe `swap_state` RGBA texture update (rejects blank/corrupt states)
    if (ov.targetState && spec.svgStates?.[ov.targetState] && planeMaterials.length > 0) {
      const nextSvg = spec.svgStates[ov.targetState];
      if (nextSvg && nextSvg.includes('<svg')) {
        const tex = createPlaneSvgTexture(nextSvg, spec.label || spec.id, '#FEF08A', bag, cache);
        for (const pm of planeMaterials) {
          pm.map = tex;
          pm.needsUpdate = true;
        }
      }
    }
  };

  const updateAnimation = (timeSec: number, beatNorm: number) => {
    const anim = String(spec.animation || 'none').toLowerCase();
    if (!anim || anim === 'none') return;
    if (anim === 'float') {
      root.position.y = basePosition.y + Math.sin(timeSec * 2.6 + basePosition.x) * 0.24;
    } else if (anim === 'spin') {
      root.rotation.y = baseRotation.y + timeSec * 1.4;
    } else if (anim === 'pulse') {
      const s = 1.0 + Math.sin(timeSec * 5.2) * 0.08;
      root.scale.set(baseScale.x * s, baseScale.y * s, baseScale.z * s);
    } else if (anim === 'fall') {
      const p = Math.max(0, Math.min(1, beatNorm));
      root.position.y = basePosition.y - p * p * 3.8;
      root.rotation.z = baseRotation.z + p * 0.45;
    } else if (anim === 'crumble') {
      const p = Math.max(0, Math.min(1, beatNorm));
      root.position.x = basePosition.x + Math.sin(timeSec * 36) * 0.07 * (1 - p * 0.5);
      root.position.y = basePosition.y - p * p * 0.9;
      root.rotation.z = baseRotation.z + Math.sin(timeSec * 14) * 0.06 - p * 0.14;
    } else if (anim === 'expand') {
      const s = 0.72 + Math.min(1, Math.max(0, beatNorm)) * 0.55;
      root.scale.set(baseScale.x * s, baseScale.y * s, baseScale.z * s);
    } else if (anim === 'flash') {
      const s = 1.0 + Math.abs(Math.sin(timeSec * 10.0)) * 0.14;
      root.scale.set(baseScale.x * s, baseScale.y * s, baseScale.z * s);
    }
  };

  return {
    id: spec.id,
    spec,
    root,
    basePosition,
    baseRotation,
    baseScale,
    flexMeshes,
    planeMaterials,
    resetToBase,
    updateAnimation,
    applyOverride,
  };
}
