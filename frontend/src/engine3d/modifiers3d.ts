/**
 * 5 Universal Physics & Visual Modifiers (`frontend/src/engine3d/modifiers3d.ts`).
 *
 * Attachable to ANY `Object3D` in ANY topic purely from JSON:
 *   1. `flex_bend`            — Real parabolic vertex bending of `flexRole` wings/beams/rods
 *   2. `crack_spread`         — Progressive `#18181D` jagged 3D crack extending across surface
 *   3. `force_arrows_3d`      — Animated 3D cel-shaded chevron arrows along a vector spline
 *   4. `scale_ruler_compare`  — Neutral dimension ruler; labels/measurements come only from the storyboard
 *   5. `diegetic_screen`      — Active-beat 3D display; title/chart/values come only from storyboard data
 */

import * as THREE from 'three';
import type { AssembledObjectV7 } from './objectAssembler';
import type { ModifierSpecV7 } from './typesV7';
import {
  addToonOutline,
  createToonMaterial,
  DisposableBag,
  INK_HEX,
} from './toonMaterials';

export interface ActiveModifierHandleV7 {
  id: string;
  spec: ModifierSpecV7;
  group: THREE.Group;
  /** Optional real object parent (e.g. crack meshes must inherit target transforms/visibility). */
  attachTo?: THREE.Object3D;
  update: (active: boolean, beatNorm: number, timeSec: number, override?: Record<string, unknown>) => void;
}

function easeOutCubic(x: number): number {
  const c = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - c, 3);
}

/**
 * 1. `flex_bend`: Parabolically bends vertices of any `flexRole` mesh (`left_wing`, `right_wing`, `beam`, `rod`)
 * so wings/bars curve visibly upward in 3D space!
 */
function buildFlexBendModifier(
  spec: ModifierSpecV7,
  targetObj: AssembledObjectV7 | undefined
): ActiveModifierHandleV7 {
  const group = new THREE.Group();
  group.name = `mod_flex_${spec.id}`;

  const applyBend = (amount: number) => {
    if (!targetObj) return;
    const maxBend = spec.maxBendY ?? 2.4;
    for (const fm of targetObj.flexMeshes) {
      const attr = fm.mesh.geometry.attributes.position as THREE.BufferAttribute;
      const orig = fm.origPositions;
      // Compute horizontal span for normalized quadratic curve
      let minX = Infinity;
      let maxX = -Infinity;
      for (let i = 0; i < orig.length; i += 3) {
        if (orig[i] < minX) minX = orig[i];
        if (orig[i] > maxX) maxX = orig[i];
      }
      const span = Math.max(0.01, maxX - minX);
      for (let i = 0; i < orig.length; i += 3) {
        const ox = orig[i];
        const oy = orig[i + 1];
        const oz = orig[i + 2];
        let u = 0;
        if (fm.flexRole === 'left_wing') {
          // Root is at maxX (closest to fuselage), tip is at minX
          u = (maxX - ox) / span;
        } else if (fm.flexRole === 'right_wing') {
          // Root is at minX (closest to fuselage), tip is at maxX
          u = (ox - minX) / span;
        } else {
          // Symmetric beam/rod bowing upward at center
          const mid = (ox - minX) / span;
          u = Math.sin(mid * Math.PI);
        }
        const dy = u * u * maxBend * amount;
        attr.setXYZ(i / 3, ox, oy + dy, oz);
      }
      attr.needsUpdate = true;
      fm.mesh.geometry.computeVertexNormals();
      // Sync edge-line child slightly by shifting Y offset cleanly or hiding stale static lines during heavy bend
      for (const ch of fm.mesh.children) {
        if (ch.name === '__toon_outline_edges') {
          ch.visible = amount < 0.08;
        }
      }
    }
  };

  return {
    id: spec.id,
    spec,
    group,
    update: (active, beatNorm, _t, override) => {
      if (!active) {
        applyBend(0);
        return;
      }
      const trig = Number(override?.triggerNorm ?? spec.triggerNorm ?? 0.05);
      const dur = Math.max(0.05, Number(override?.durationNorm ?? spec.durationNorm ?? 0.85));
      let p = Math.max(0, Math.min(1, (beatNorm - trig) / dur));
      if (spec.snapBack) {
        // Bend smoothly to peak at p=0.55 then spring back elastically!
        p = p < 0.55 ? easeOutCubic(p / 0.55) : Math.max(0, Math.cos(((p - 0.55) / 0.45) * Math.PI * 1.5) * (1 - (p - 0.55) / 0.45));
      } else {
        p = easeOutCubic(p);
      }
      applyBend(p);
    },
  };
}

/**
 * 2. `crack_spread`: Progressive jagged `#18181D` fracture line extending visibly across target object!
 */
function buildCrackSpreadModifier(
  spec: ModifierSpecV7,
  targetObj: AssembledObjectV7 | undefined,
  bag: DisposableBag
): ActiveModifierHandleV7 {
  const group = new THREE.Group();
  group.name = `mod_crack_${spec.id}`;
  // Mount on the real target object in local space so the crack inherits its
  // base transform, animation, override, and visibility. Never fake a fallback
  // attachment when the referenced target is missing.
  const off = spec.crackOffset || [0, 0.35, 0.5];
  group.position.set(off[0], off[1], off[2]);
  group.visible = false;

  const len = Math.max(0.6, spec.crackLength ?? 1.8);
  const vertices: Array<[number, number]> = [
    [-len * 0.5, -0.05],
    [-len * 0.32, 0.22],
    [-len * 0.14, -0.16],
    [0.04, 0.24],
    [len * 0.22, -0.14],
    [len * 0.38, 0.16],
    [len * 0.5, -0.06],
  ];
  const segCount = vertices.length - 1;
  const crackSegments: THREE.Mesh[] = [];
  const crackMat = bag.trackMaterial(
    new THREE.MeshBasicMaterial({ color: new THREE.Color(spec.crackColor || INK_HEX) })
  );
  const glowMat = bag.trackMaterial(
    new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.92 })
  );

  for (let i = 0; i < segCount; i++) {
    const [x0, y0] = vertices[i];
    const [x1, y1] = vertices[i + 1];
    const segLen = Math.hypot(x1 - x0, y1 - y0) + 0.04;
    const ang = Math.atan2(y1 - y0, x1 - x0);
    const thickness = Math.max(0.045, 0.11 - i * 0.011);
    const seg = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(segLen, thickness, 0.12)), crackMat);
    seg.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0.14);
    seg.rotation.z = ang;
    seg.visible = false;
    group.add(seg);
    crackSegments.push(seg);
  }

  // Fracture burst star at crack tip
  const burst = new THREE.Mesh(bag.trackGeometry(new THREE.OctahedronGeometry(0.18, 0)), glowMat);
  burst.visible = false;
  group.add(burst);

  return {
    id: spec.id,
    spec,
    group,
    attachTo: targetObj?.root,
    update: (active, beatNorm) => {
      // Missing target => deny; parent cascade keeps this synced with target visibility.
      group.visible = Boolean(active && targetObj);
      if (!active || !targetObj) return;
      const trig = spec.triggerNorm ?? 0.1;
      const dur = Math.max(0.05, spec.durationNorm ?? 0.75);
      const p = Math.max(0, Math.min(1, (beatNorm - trig) / dur));
      const litCount = Math.ceil(p * segCount);
      for (let i = 0; i < segCount; i++) {
        crackSegments[i].visible = i < litCount;
        if (i === litCount - 1) {
          const frac = (p * segCount) - i;
          crackSegments[i].scale.set(Math.max(0.2, frac), 1, 1);
          burst.position.copy(crackSegments[i].position);
          burst.position.z += 0.12;
          burst.visible = p > 0.05 && p < 0.98;
          burst.rotation.z = beatNorm * 9.0;
        }
      }
    },
  };
}

/**
 * 3. `force_arrows_3d`: Animated cel-shaded yellow 3D arrows flowing along a spline!
 */
function buildForceArrowsModifier(
  spec: ModifierSpecV7,
  targetObj: AssembledObjectV7 | undefined,
  bag: DisposableBag,
  zoneAccent?: string,
): ActiveModifierHandleV7 {
  const group = new THREE.Group();
  group.name = `mod_arrows_${spec.id}`;
  const base = targetObj ? targetObj.basePosition.clone() : new THREE.Vector3();
  group.position.copy(base);

  const pts = (spec.arrowPoints || []).map((p) => new THREE.Vector3(p[0], p[1], p[2]));
  // Deny by default: a force vector needs an authored path; never invent its direction.
  const hasAuthoredPath = pts.length >= 2;
  const curve = hasAuthoredPath ? new THREE.CatmullRomCurve3(pts) : null;

  const count = Math.min(14, Math.max(2, spec.arrowCount ?? 6));
  const targetPart = targetObj?.spec.parts?.find((part) => part.accentColor || part.color);
  const arrowColor = spec.arrowColor || zoneAccent || targetPart?.accentColor || targetPart?.color || '#64748B';
  const arrowMat = createToonMaterial(arrowColor, bag);
  const arrows: THREE.Group[] = [];

  for (let i = 0; i < count; i++) {
    const ag = new THREE.Group();
    const shaft = new THREE.Mesh(bag.trackGeometry(new THREE.CylinderGeometry(0.11, 0.11, 0.55, 8)), arrowMat);
    const head = new THREE.Mesh(bag.trackGeometry(new THREE.ConeGeometry(0.26, 0.42, 8)), arrowMat);
    head.position.y = 0.45;
    addToonOutline(shaft, bag);
    addToonOutline(head, bag);
    ag.add(shaft, head);
    group.add(ag);
    arrows.push(ag);
  }

  return {
    id: spec.id,
    spec,
    group,
    update: (active, beatNorm, timeSec) => {
      group.visible = active && hasAuthoredPath;
      if (!active || !curve) return;
      const up = new THREE.Vector3(0, 1, 0);
      for (let i = 0; i < arrows.length; i++) {
        const u = ((i / arrows.length) + timeSec * 0.45 + beatNorm * 0.25) % 1.0;
        const pos = curve.getPointAt(u);
        const tan = curve.getTangentAt(u).normalize();
        arrows[i].position.copy(pos);
        arrows[i].quaternion.setFromUnitVectors(up, tan);
      }
    },
  };
}

/**
 * 4. `scale_ruler_compare`: Script-authored vertical/horizontal dimension ruler; neutral when no measurement data exists.
 */
function buildScaleRulerModifier(
  spec: ModifierSpecV7,
  targetObj: AssembledObjectV7 | undefined,
  bag: DisposableBag,
  zoneAccent?: string,
): ActiveModifierHandleV7 {
  const group = new THREE.Group();
  group.name = `mod_ruler_${spec.id}`;
  const base = targetObj ? targetObj.basePosition.clone() : new THREE.Vector3();
  const off = spec.rulerOffset || [2.2, 0, 0.6];
  group.position.set(base.x + off[0], base.y + off[1], base.z + off[2]);

  const h = Math.max(1.2, spec.rulerHeight ?? 4.2);
  const isHoriz = spec.rulerOrientation === 'horizontal';
  const targetPart = targetObj?.spec.parts?.find((part) => part.accentColor || part.color);
  const rulerColor = zoneAccent || targetPart?.accentColor || targetPart?.color || '#64748B';
  const rulerMat = createToonMaterial(rulerColor, bag);

  const bar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(0.16, h, 0.16)), rulerMat);
  bar.position.y = h / 2;
  addToonOutline(bar, bag);
  group.add(bar);

  // Top & bottom end caps + intermediate ticks
  const tickCount = 6;
  for (let i = 0; i <= tickCount; i++) {
    const ty = (i / tickCount) * h;
    const isEnd = i === 0 || i === tickCount;
    const tick = new THREE.Mesh(
      bag.trackGeometry(new THREE.BoxGeometry(isEnd ? 0.72 : 0.36, 0.1, 0.16)),
      rulerMat
    );
    tick.position.set(0, ty, 0);
    addToonOutline(tick, bag);
    group.add(tick);
  }

  // Measurement labels exist only when supplied in storyboard data; otherwise keep a neutral ruler.
  const rulerValue = spec.rulerValue ?? spec.value;
  const rulerUnit = String(spec.rulerUnit || spec.unit || '').trim();
  const rulerLabel = String(
    spec.rulerLabel || spec.label || (rulerValue !== undefined && rulerValue !== null
      ? `${rulerValue}${rulerUnit ? ` ${rulerUnit}` : ''}`
      : '')
  ).trim();
  let badge: THREE.Mesh | null = null;
  if (rulerLabel) {
    const badgeCanvas = document.createElement('canvas');
    badgeCanvas.width = 384;
    badgeCanvas.height = 160;
    const ctx = badgeCanvas.getContext('2d')!;
    ctx.fillStyle = rulerColor;
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 14;
    ctx.beginPath();
    ctx.roundRect(14, 16, 356, 128, 32);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = INK_HEX;
    ctx.font = '900 72px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(rulerLabel, 192, 84, 330);

    const badgeTex = bag.trackTexture(new THREE.CanvasTexture(badgeCanvas));
    badgeTex.colorSpace = THREE.SRGBColorSpace;
    badgeTex.needsUpdate = true;
    badge = new THREE.Mesh(
      bag.trackGeometry(new THREE.PlaneGeometry(1.9, 0.8)),
      bag.trackMaterial(new THREE.MeshBasicMaterial({ map: badgeTex, transparent: true, side: THREE.DoubleSide }))
    );
    badge.position.set(1.25, h * 0.55, 0.18);
    group.add(badge);
  }

  if (isHoriz) {
    group.rotation.z = -Math.PI / 2;
    if (badge) badge.rotation.z = Math.PI / 2;
  }

  return {
    id: spec.id,
    spec,
    group,
    update: (active, beatNorm) => {
      group.visible = active;
      if (!active) return;
      const grow = easeOutCubic(Math.min(1, beatNorm * 2.2));
      group.scale.set(1, Math.max(0.08, grow), 1);
    },
  };
}

/**
 * 5. `diegetic_screen`: 3D standing LED monitor + rotating top alarm beacon + dynamic `512×384` Canvas2D UI
 * matching `video_1.mp4` (`TẢI CÁNH` -> `100%` green -> `150%` red, progress ticks, channel brand)!
 */
function buildDiegeticScreenModifier(
  spec: ModifierSpecV7,
  targetObj: AssembledObjectV7 | undefined,
  bag: DisposableBag,
  svgCache: Map<string, HTMLImageElement>
): ActiveModifierHandleV7 {
  const group = new THREE.Group();
  group.name = `mod_screen_${spec.id}`;
  if (targetObj) {
    group.position.copy(targetObj.basePosition);
    group.rotation.copy(targetObj.baseRotation);
  }

  // Thick cel-shaded industrial LED cabinet mounted on stand (`y = 2.25m`)
  const isPolaroid = spec.displayMode === 'polaroid';
  const isScientificDiagram = spec.displayMode === 'scientific_diagram';
  const cabinetMat = createToonMaterial(isPolaroid ? '#F8FAFC' : isScientificDiagram ? '#16345C' : '#1E293B', bag);
  const cabinet = new THREE.Mesh(
    bag.trackGeometry(new THREE.BoxGeometry(2.65, isPolaroid ? 2.52 : 2.05, 0.34)),
    cabinetMat
  );
  cabinet.position.set(0, 2.25, 0);
  cabinet.castShadow = true;
  addToonOutline(cabinet, bag);
  group.add(cabinet);

  // Dynamic Canvas2D screen texture
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 384;
  const ctx = canvas.getContext('2d')!;
  const tex = bag.trackTexture(new THREE.CanvasTexture(canvas));
  tex.colorSpace = THREE.SRGBColorSpace;

  const screenMesh = new THREE.Mesh(
    bag.trackGeometry(new THREE.PlaneGeometry(isPolaroid ? 2.34 : 2.38, isPolaroid ? 1.76 : 1.78)),
    bag.trackMaterial(new THREE.MeshBasicMaterial({ map: tex }))
  );
  screenMesh.position.set(0, 2.25, 0.19);
  group.add(screenMesh);

  // Rotating red/amber alarm beacon on top of monitor (`beaconAlarm: true`)
  const beaconGroup = new THREE.Group();
  beaconGroup.position.set(0, 3.45, 0);
  const beaconBase = new THREE.Mesh(
    bag.trackGeometry(new THREE.CylinderGeometry(0.22, 0.28, 0.18, 12)),
    createToonMaterial('#334155', bag)
  );
  const beaconMat = bag.trackMaterial(new THREE.MeshBasicMaterial({ color: 0xef4444 }));
  const beaconBulb = new THREE.Mesh(bag.trackGeometry(new THREE.CylinderGeometry(0.18, 0.2, 0.32, 12)), beaconMat);
  beaconBulb.position.y = 0.22;
  addToonOutline(beaconBulb, bag);
  beaconGroup.add(beaconBase, beaconBulb);
  beaconGroup.visible = Boolean(spec.beaconAlarm) && !isPolaroid;
  group.add(beaconGroup);

  const drawScreen = (screenSpec: ModifierSpecV7, beatNorm: number, timeSec: number) => {
    const fromVal = typeof screenSpec.fromValue === 'number' && Number.isFinite(screenSpec.fromValue) ? screenSpec.fromValue : null;
    const toVal = typeof screenSpec.toValue === 'number' && Number.isFinite(screenSpec.toValue) ? screenSpec.toValue : null;
    const hasGaugeData = fromVal !== null && toVal !== null;
    const curVal = hasGaugeData ? fromVal + (toVal - fromVal) * easeOutCubic(beatNorm) : null;
    const maxGauge = typeof screenSpec.maxGauge === 'number' && Number.isFinite(screenSpec.maxGauge)
      ? Math.max(1, screenSpec.maxGauge)
      : (toVal !== null ? Math.max(1, Math.abs(toVal)) : null);
    const ratio = curVal !== null && maxGauge !== null
      ? Math.max(0, Math.min(1, Math.abs(curVal) / maxGauge))
      : null;
    ctx.clearRect(0, 0, 512, 384);

    if (screenSpec.mode === 'visual_feed') {
      const art = screenSpec.screenSvg ? svgCache.get(screenSpec.screenSvg) : undefined;
      if (screenSpec.displayMode === 'polaroid') {
        ctx.fillStyle = '#FFFFFF';
        ctx.fillRect(0, 0, 512, 384);
        if (art) ctx.drawImage(art, 18, 14, 476, 278);
        ctx.fillStyle = '#18212B';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        let captionFont = 21;
        const caption = (screenSpec.captionText || '').trim();
        const wrapCaption = () => {
          ctx.font = `800 ${captionFont}px Arial, sans-serif`;
          const rows: string[] = [];
          let row = '';
          for (const word of caption.split(/\s+/).filter(Boolean)) {
            const candidate = row ? `${row} ${word}` : word;
            if (row && ctx.measureText(candidate).width > 450) {
              rows.push(row);
              row = word;
            } else row = candidate;
          }
          if (row) rows.push(row);
          return rows;
        };
        let rows = wrapCaption();
        while (rows.length > 2 && captionFont > 14) {
          captionFont -= 1;
          rows = wrapCaption();
        }
        const lineHeight = captionFont + 5;
        const firstY = 326 - ((rows.length - 1) * lineHeight) / 2;
        if (rows.length <= 2) rows.forEach((line, i) => ctx.fillText(line, 256, firstY + i * lineHeight, 452));
      } else if (screenSpec.displayMode === 'scientific_diagram') {
        ctx.fillStyle = '#071A36';
        ctx.fillRect(0, 0, 512, 384);
        ctx.strokeStyle = 'rgba(96, 165, 250, 0.18)';
        ctx.lineWidth = 1;
        for (let x = 16; x < 512; x += 24) {
          ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 384); ctx.stroke();
        }
        for (let y = 8; y < 384; y += 24) {
          ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(512, y); ctx.stroke();
        }
        ctx.fillStyle = '#0F2A4E';
        ctx.fillRect(12, 12, 488, 48);
        ctx.fillStyle = '#BAE6FD';
        ctx.font = '900 22px Arial, sans-serif';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        if (screenSpec.screenTitle) {
          ctx.fillText(screenSpec.screenTitle.toUpperCase(), 24, 36, 460);
        }
        ctx.strokeStyle = '#38BDF8';
        ctx.lineWidth = 2;
        ctx.strokeRect(18, 68, 476, 246);
        if (art) ctx.drawImage(art, 28, 78, 456, 226);
        ctx.fillStyle = '#FDE68A';
        ctx.font = '700 16px Arial, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText((screenSpec.captionText || screenSpec.tickerText || '').toUpperCase(), 256, 344, 472);
      } else {
        ctx.fillStyle = '#0F172A';
        ctx.fillRect(0, 0, 512, 384);
        ctx.fillStyle = '#1E293B';
        ctx.fillRect(12, 12, 488, 58);
        ctx.fillStyle = '#F8FAFC';
        ctx.font = '900 29px Arial, sans-serif';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        if (screenSpec.screenTitle) {
          ctx.fillText(screenSpec.screenTitle.toUpperCase(), 26, 41, 440);
        }
        if (art) ctx.drawImage(art, 18, 80, 476, 222);
        const ticker = String(screenSpec.tickerText || '').trim();
        if (ticker) {
          ctx.fillStyle = '#334155';
          ctx.fillRect(0, 330, 512, 54);
          ctx.fillStyle = '#FFFFFF';
          ctx.textAlign = 'left';
          let tickerFont = 18;
          const wrapTicker = () => {
            ctx.font = `900 ${tickerFont}px Arial, sans-serif`;
            const rows: string[] = [];
            let row = '';
            for (const word of ticker.split(/\s+/).filter(Boolean)) {
              const candidate = row ? `${row} ${word}` : word;
              if (row && ctx.measureText(candidate).width > 476) {
                rows.push(row);
                row = word;
              } else row = candidate;
            }
            if (row) rows.push(row);
            return rows;
          };
          let rows = wrapTicker();
          while (rows.length > 2 && tickerFont > 12) {
            tickerFont -= 1;
            rows = wrapTicker();
          }
          const lineHeight = tickerFont + 4;
          const firstY = 355 - ((rows.length - 1) * lineHeight) / 2;
          if (rows.length <= 2) rows.forEach((line, i) => ctx.fillText(line, 18, firstY + i * lineHeight, 476));
        }
      }
      tex.needsUpdate = true;
      return;
    }

    // Background dark monitor screen
    ctx.fillStyle = '#0F172A';
    ctx.fillRect(0, 0, 512, 384);
    ctx.strokeStyle = '#334155';
    ctx.lineWidth = 8;
    ctx.strokeRect(8, 8, 496, 368);

    // Header bar
    ctx.fillStyle = '#1E293B';
    ctx.fillRect(14, 14, 484, 58);
    ctx.fillStyle = '#94A3B8';
    ctx.font = '900 30px "Arial Rounded MT Bold", Arial, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    if (screenSpec.screenTitle) {
      ctx.fillText(screenSpec.screenTitle.toUpperCase(), 30, 44);
    }

    const valColor = ratio === null ? '#64748B' : ratio >= 0.92 ? '#EF4444' : ratio >= 0.78 ? '#F97316' : ratio >= 0.64 ? '#FACC15' : '#22C55E';

    if (screenSpec.mode === 'line_chart') {
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 2;
      for (let gy = 100; gy <= 300; gy += 50) {
        ctx.beginPath();
        ctx.moveTo(36, gy);
        ctx.lineTo(476, gy);
        ctx.stroke();
      }
      const samples = (screenSpec.chartValues || []).filter((v) => Number.isFinite(v));
      if (samples.length >= 2) {
        const min = Math.min(...samples);
        const span = Math.max(1e-6, Math.max(...samples) - min);
        const visibleCount = Math.max(2, Math.ceil(samples.length * easeOutCubic(beatNorm)));
        ctx.strokeStyle = spec.arrowColor || '#93C5FD';
        ctx.lineWidth = 8;
        ctx.beginPath();
        samples.slice(0, visibleCount).forEach((value, i) => {
          const u = i / Math.max(1, samples.length - 1);
          const px = 40 + u * 432;
          const py = 300 - ((value - min) / span) * 180;
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        });
        ctx.stroke();
      }
    } else if (screenSpec.mode === 'status_card') {
      const fromStatus = String(screenSpec.fromStatus || '').trim();
      const toStatus = String(screenSpec.toStatus || '').trim();
      if (fromStatus || toStatus) {
        const switched = beatNorm >= 0.65;
        const cardText = (switched ? toStatus : fromStatus) || (switched ? fromStatus : toStatus);
        ctx.fillStyle = valColor;
        ctx.beginPath();
        ctx.roundRect(46, 120, 420, 150, 22);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.font = '900 48px "Arial Rounded MT Bold", Arial, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(cardText, 256, 198, 390);
      }
    } else if (hasGaugeData && curVal !== null) {
      ctx.fillStyle = valColor;
      ctx.font = '900 108px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      const unit = String(screenSpec.unit || '').trim();
      ctx.fillText(`${Math.round(curVal)}${unit ? ` ${unit}` : ''}`, 256, 168, 440);

      const barX = 36;
      const barY = 250;
      const barW = 440;
      const barH = 44;
      const segs = 15;
      const litSegs = Math.round((ratio || 0) * segs);
      for (let s = 0; s < segs; s++) {
        const sx = barX + s * (barW / segs) + 2;
        const sw = barW / segs - 5;
        ctx.fillStyle = s < litSegs ? valColor : '#1E293B';
        ctx.fillRect(sx, barY, sw, barH);
      }
      ctx.strokeStyle = '#475569';
      ctx.lineWidth = 3;
      ctx.strokeRect(barX, barY, barW, barH);

      if (maxGauge !== null) {
        ctx.fillStyle = '#94A3B8';
        ctx.font = '700 22px Arial, sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText('0', barX, 322);
        ctx.textAlign = 'center';
        ctx.fillText(`${Math.round(maxGauge * 0.67)}`, barX + barW * 0.67, 322);
        ctx.textAlign = 'right';
        ctx.fillText(`${Math.round(maxGauge)}`, barX + barW, 322);
      }
      const dots = screenSpec.countdownDots ?? 0;
      if (dots > 0) {
        for (let d = 0; d < dots; d++) {
          const lit = d < Math.ceil(beatNorm * dots);
          ctx.fillStyle = lit ? valColor : '#334155';
          ctx.beginPath();
          ctx.arc(256 + (d - (dots - 1) / 2) * 34, 354, 9, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    } else if (screenSpec.screenSvg) {
      const art = svgCache.get(screenSpec.screenSvg);
      if (art) ctx.drawImage(art, 28, 82, 456, 228);
    }

    tex.needsUpdate = true;

    // Pulse & rotate alarm beacon cleanly when alarm is active
    if (beaconGroup.visible) {
      const pulse = 0.5 + 0.5 * Math.sin(timeSec * 14.0);
      beaconMat.color.setHex(pulse > 0.45 ? 0xef4444 : 0xfacc15);
      beaconGroup.rotation.y = timeSec * 7.5;
    }
  };

  drawScreen(spec, 0, 0);

  return {
    id: spec.id,
    spec,
    group,
    update: (active, beatNorm, timeSec, override) => {
      // Deny by default: a diegetic screen is visible only on beats that explicitly activate it.
      group.visible = active;
      const activeSpec = override ? ({ ...spec, ...override } as ModifierSpecV7) : spec;
      drawScreen(activeSpec, active ? beatNorm : 0.0, timeSec);
    },
  };
}

export function buildZoneModifiersV7(
  specs: ModifierSpecV7[],
  objectsById: Map<string, AssembledObjectV7>,
  bag: DisposableBag,
  svgCache: Map<string, HTMLImageElement>,
  zoneAccent?: string,
): Map<string, ActiveModifierHandleV7> {
  const map = new Map<string, ActiveModifierHandleV7>();
  for (const spec of specs) {
    const targetObj = objectsById.get(spec.targetObjectId);
    let handle: ActiveModifierHandleV7;
    switch (spec.kind) {
      case 'flex_bend':
        handle = buildFlexBendModifier(spec, targetObj);
        break;
      case 'crack_spread':
        handle = buildCrackSpreadModifier(spec, targetObj, bag);
        break;
      case 'force_arrows_3d':
        handle = buildForceArrowsModifier(spec, targetObj, bag, zoneAccent);
        break;
      case 'scale_ruler_compare':
        handle = buildScaleRulerModifier(spec, targetObj, bag, zoneAccent);
        break;
      case 'diegetic_screen':
      default:
        handle = buildDiegeticScreenModifier(spec, targetObj, bag, svgCache);
        break;
    }
    map.set(spec.id, handle);
  }
  return map;
}
