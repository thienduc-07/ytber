import * as THREE from 'three';
import type {
  CastMemberV2,
  CharacterActionV2,
  CharacterPoseV2,
  CrowdArchetypeV42,
  CrowdGroupV42,
  CrowdReactionV42,
  LookAtTarget,
  VisualBeatV2,
} from '../schema/storyboardV2';
import type { FrameLipSyncState } from './AudioSyncManager';
import { CharacterRig25D } from './CharacterRig25D';

/**
 * V4.2 Crowd & Extras Engine (`src/engine/CrowdManager.ts`)
 *
 * Dynamically spawns and animates expressive 2.5D crowd groups (`beat.crowdGroups[]`)
 * without cluttering `cast[]`:
 *  - Deterministic seeded variation per extra: height `±6%`, hair/headgear/glasses/mustache,
 *    cycled `outfitPalette`, and phase-offset blink & breathing (ZERO robotic clones!).
 *  - True 2.5D formations (`semicircle`, `line_row`, `two_rows`, `cluster_behind`, `surrounding`)
 *    where rear row is scaled slightly smaller (`0.90x`) & ~12% darker for clear depth.
 *  - Synchronized group reactions (`idle`, `murmur`, `shocked_lean`, `pointing`, `cheering`, `fleeing`, `nodding`).
 *  - Strictly keeps all crowd mouths CLOSED (never lip-syncs to narrator or main dialogue!).
 */

interface CrowdSlotRecord {
  rig: CharacterRig25D;
  localOffset: THREE.Vector3;
  heightScale: number;
  depthDim: number;
  rowIndex: number;
  memberIndex: number;
}

const SILENT_LIP_SYNC: FrameLipSyncState = {
  mode: 'narrator',
  activeLipSyncTargetId: null,
  rms: 0,
  mouthOpenness: 0,
  mouthShape: 'closed',
  viseme: 'rest',
};

function mulberry32(seed: number): () => number {
  let a = (seed >>> 0) || 1337;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildArchetypeExtraDna(
  groupKey: string,
  idx: number,
  archetype: CrowdArchetypeV42,
  palette: string[],
  rand: () => number
): CastMemberV2 {
  const skinPool = ['#EBC09A', '#E2B189', '#F2C9A8', '#D8A47B', '#ECC49E'];
  const hairCols = ['#231B1E', '#3A2820', '#4A392F', '#6B6E75', '#1C1A20'];
  const hairStyles: Array<CastMemberV2['hairStyle']> = ['short', 'messy', 'bun', 'bald', 'long'];
  const primary = palette[idx % Math.max(1, palette.length)] || '#334155';

  let outfitStyle: CastMemberV2['outfitStyle'] = 'casual_street';
  let headgear: CastMemberV2['headgear'] = 'none';
  let facialHair: CastMemberV2['facialHair'] = rand() > 0.68 ? 'mustache' : 'none';
  let secondaryColor = '#E5DCCB';
  let accentColor = '#D98A3C';

  if (archetype === 'business_tycoon') {
    outfitStyle = 'modern_suit';
    const hats: Array<CastMemberV2['headgear']> = ['bowler_hat', 'glasses', 'none', 'bowler_hat'];
    headgear = hats[idx % hats.length];
    facialHair = idx % 2 === 0 ? 'mustache' : 'stubble';
    secondaryColor = '#F3EFE6';
    accentColor = '#B91C1C';
  } else if (archetype === 'feudal_soldier') {
    outfitStyle = 'armor_uniform';
    headgear = idx % 3 === 0 ? 'mandarin_hat' : 'conical_soldier_hat';
    secondaryColor = '#D4A553';
    accentColor = '#B91C1C';
  } else if (archetype === 'villager') {
    outfitStyle = 'traditional_ao_ba_ba';
    headgear = idx % 2 === 0 ? 'conical_leaf_hat' : 'none';
    secondaryColor = '#C7B69B';
  } else if (archetype === 'office_worker') {
    outfitStyle = 'modern_suit';
    headgear = idx % 3 === 0 ? 'glasses' : 'none';
    secondaryColor = '#F1F5F9';
    accentColor = '#2563EB';
  } else if (archetype === 'student') {
    outfitStyle = 'casual_street';
    headgear = idx % 4 === 0 ? 'glasses' : idx % 4 === 2 ? 'cap' : 'none';
    facialHair = 'none';
    secondaryColor = '#FFFFFF';
  } else if (archetype === 'police') {
    outfitStyle = 'armor_uniform';
    headgear = 'cap';
    secondaryColor = '#CBD5E1';
    accentColor = '#1E3A8A';
  } else if (archetype === 'reporter') {
    outfitStyle = 'casual_street';
    headgear = idx % 2 === 0 ? 'glasses' : 'cap';
    secondaryColor = '#E2E8F0';
    accentColor = '#EAB308';
  } else {
    outfitStyle = 'casual_street';
    const hats: Array<CastMemberV2['headgear']> = ['none', 'glasses', 'cap', 'none'];
    headgear = hats[idx % hats.length];
  }

  return {
    id: `crowd_${groupKey}_${idx}`,
    name: `Extra ${idx + 1}`,
    role: 'supporting',
    entityType: 'human',
    bodyBuild: idx % 3 === 0 ? 'stocky' : idx % 3 === 1 ? 'slim' : 'average',
    skinTone: skinPool[Math.floor(rand() * skinPool.length)],
    hairStyle: hairStyles[Math.floor(rand() * hairStyles.length)],
    hairColor: hairCols[Math.floor(rand() * hairCols.length)],
    facialHair,
    headgear,
    outfitStyle,
    primaryColor: primary,
    secondaryColor,
    accentColor,
    heldProp: 'none',
    voiceId: 'vi-VN-NamMinhNeural',
    voicePitchShift: 0,
  };
}

function computeFormationOffsets(
  count: number,
  formation: CrowdGroupV42['formation']
): Array<{ pos: THREE.Vector3; row: number }> {
  const out: Array<{ pos: THREE.Vector3; row: number }> = [];
  const n = Math.max(1, Math.min(10, count));

  if (formation === 'line_row') {
    const step = Math.min(0.68, 2.5 / Math.max(1, n - 1 || 1));
    for (let i = 0; i < n; i++) {
      const x = (i - (n - 1) * 0.5) * step;
      out.push({ pos: new THREE.Vector3(x, 0, -0.05 * Math.abs(x)), row: 0 });
    }
  } else if (formation === 'two_rows') {
    const frontN = Math.ceil(n / 2);
    const backN = n - frontN;
    const stepF = Math.min(0.68, 2.2 / Math.max(1, frontN - 1 || 1));
    for (let i = 0; i < frontN; i++) {
      const x = (i - (frontN - 1) * 0.5) * stepF;
      out.push({ pos: new THREE.Vector3(x, 0, 0), row: 0 });
    }
    const stepB = Math.min(0.72, 2.5 / Math.max(1, backN - 1 || 1));
    for (let i = 0; i < backN; i++) {
      const x = (i - (backN - 1) * 0.5) * stepB + 0.16;
      out.push({ pos: new THREE.Vector3(x, 0, -0.62), row: 1 });
    }
  } else if (formation === 'cluster_behind') {
    for (let i = 0; i < n; i++) {
      const row = i < 3 ? 0 : 1;
      const inRow = row === 0 ? i : i - 3;
      const rowSize = row === 0 ? Math.min(3, n) : n - 3;
      const x = (inRow - (rowSize - 1) * 0.5) * (0.62 + row * 0.12);
      const z = -0.35 - row * 0.58 - (i % 2) * 0.12;
      out.push({ pos: new THREE.Vector3(x, 0, z), row });
    }
  } else if (formation === 'surrounding') {
    for (let i = 0; i < n; i++) {
      const ang = -Math.PI * 0.85 + (i / Math.max(1, n - 1)) * Math.PI * 0.7;
      const r = 1.25 + (i % 2) * 0.25;
      out.push({ pos: new THREE.Vector3(Math.cos(ang) * r, 0, Math.sin(ang) * r * 0.55 - 0.25), row: i % 2 });
    }
  } else {
    // `semicircle` (clean 2.5D curved arc behind/beside main character!)
    for (let i = 0; i < n; i++) {
      const frac = n === 1 ? 0.5 : i / (n - 1);
      const ang = (frac - 0.5) * Math.PI * 0.72;
      const radius = 1.12;
      const x = Math.sin(ang) * radius * 1.18;
      const z = -(1 - Math.cos(ang)) * 0.85;
      const row = Math.abs(frac - 0.5) > 0.34 ? 0 : 1;
      out.push({ pos: new THREE.Vector3(x, 0, z), row });
    }
  }
  return out;
}

function mapReactionToActing(
  reaction: CrowdReactionV42,
  idx: number,
  globalSec: number
): { action: CharacterActionV2; pose: CharacterPoseV2; lookAt: LookAtTarget; extraYaw: number } {
  // V5 Expression Diversity Law: NEVER clone 100% open-O shocked mouths across a crowd!
  // At most 25% (`idx % 4 === 0`) show surprised O (`shocked_sweat`); remaining 75% display
  // varied closed-mouth expressions (worried, furrowed-brow angry, thinking, smiling, neutral)!
  const variedClosedPoses: CharacterPoseV2[] = ['worried', 'thinking', 'angry', 'neutral', 'happy', 'smug'];
  switch (reaction) {
    case 'murmur':
      return {
        action: idx % 3 === 0 ? 'whisper' : 'idle',
        pose: variedClosedPoses[idx % 4],
        lookAt: idx % 2 === 0 ? 'right' : 'left',
        extraYaw: idx % 2 === 0 ? 0.24 : -0.24,
      };
    case 'shocked_lean':
      return {
        action: idx % 4 === 0 ? 'startled' : 'idle',
        pose: idx % 4 === 0 ? 'shocked_sweat' : idx % 4 === 1 ? 'worried' : idx % 4 === 2 ? 'terrified_pale' : 'thinking',
        lookAt: 'speaker',
        extraYaw: Math.sin(globalSec * 3.5 + idx) * 0.06,
      };
    case 'pointing':
      return {
        action: idx % 2 === 0 ? 'point' : 'idle',
        pose: idx % 3 === 0 ? 'angry' : idx % 3 === 1 ? 'explaining' : 'worried',
        lookAt: 'speaker',
        extraYaw: -0.12,
      };
    case 'cheering':
      return {
        action: 'idle',
        pose: idx % 3 === 0 ? 'celebrating' : idx % 3 === 1 ? 'happy' : 'proud',
        lookAt: 'camera',
        extraYaw: Math.sin(globalSec * 4.2 + idx) * 0.08,
      };
    case 'fleeing':
      return {
        action: 'walk',
        pose: idx % 4 === 0 ? 'shocked_sweat' : idx % 2 === 0 ? 'terrified_pale' : 'worried',
        lookAt: idx % 2 === 0 ? 'left' : 'right',
        extraYaw: idx % 2 === 0 ? -0.58 : 0.58,
      };
    case 'nodding':
      return {
        action: 'idle',
        pose: idx % 3 === 0 ? 'happy' : idx % 3 === 1 ? 'neutral' : 'smug',
        lookAt: 'speaker',
        extraYaw: 0,
      };
    default:
      return {
        action: 'idle',
        pose: variedClosedPoses[idx % variedClosedPoses.length],
        lookAt: 'speaker',
        extraYaw: 0,
      };
  }
}

export class CrowdManager {
  private readonly scene: THREE.Scene;
  private readonly groupCache = new Map<string, CrowdSlotRecord[]>();

  constructor(scene: THREE.Scene) {
    this.scene = scene;
  }

  private getOrBuildGroup(cacheKey: string, spec: CrowdGroupV42): CrowdSlotRecord[] {
    const existing = this.groupCache.get(cacheKey);
    if (existing) return existing;

    const rand = mulberry32(spec.seed ?? 42);
    const palette =
      spec.outfitPalette && spec.outfitPalette.length > 0
        ? spec.outfitPalette
        : ['#334155', '#475569', '#7C4A2D', '#1E3A8A'];
    const offsets = computeFormationOffsets(spec.count, spec.formation);
    const records: CrowdSlotRecord[] = [];

    for (let i = 0; i < offsets.length; i++) {
      const dna = buildArchetypeExtraDna(cacheKey, i, spec.archetype, palette, rand);
      const rig = new CharacterRig25D(dna);
      const heightVar = 0.94 + rand() * 0.12; // natural ±6% height variation!
      const rowScale = offsets[i].row === 1 ? 0.86 : 0.96; // V5 rear row `scale * 0.86` for clear 2.5D depth!
      const depthDim = offsets[i].row === 1 ? 0.87 : 0.96;
      rig.rootGroup.scale.setScalar(heightVar * rowScale);
      rig.rootGroup.visible = false;
      this.scene.add(rig.rootGroup);
      records.push({
        rig,
        localOffset: offsets[i].pos,
        heightScale: heightVar * rowScale,
        depthDim,
        rowIndex: offsets[i].row,
        memberIndex: i,
      });
    }

    this.groupCache.set(cacheKey, records);
    return records;
  }

  public updateForBeat(
    beat: VisualBeatV2,
    zoneOffset: THREE.Vector3,
    beatProgress: number,
    globalSec: number,
    cameraWorldPos: THREE.Vector3,
    ambientHex?: string,
    stagedHeroWorldPositions: THREE.Vector3[] = []
  ): THREE.Vector3[] {
    // Hide every pooled crowd rig first (Active Zone Isolation!)
    for (const recs of this.groupCache.values()) {
      for (const r of recs) r.rig.rootGroup.visible = false;
    }

    const groups = beat.crowdGroups;
    if (!groups || groups.length === 0) return [];

    const activeWorldAnchors: THREE.Vector3[] = [];
    // V5.1 Strict No-Occlusion Column (`|x_crowd - x_hero| >= 0.58m`) across ALL depth rows!
    // Guarantees ZERO crowd heads EVER peek out directly behind a main hero's neck/shoulder!
    const heroXs = stagedHeroWorldPositions.map((p) => p.x);
    const minHeroX = heroXs.length > 0 ? Math.min(...heroXs) : 0;
    const maxHeroX = heroXs.length > 0 ? Math.max(...heroXs) : 0;
    const HERO_CLEARANCE_X = 0.58;
    const occupiedExtras: Array<{ x: number; z: number }> = [];
    const MIN_DX = 0.44;
    let flankLeftCount = 0;
    let flankRightCount = 0;

    const evictFromHeroColumns = (candX: number, prefSide: number): number => {
      if (heroXs.length === 0) return candX;
      let sx = candX;
      const margin = HERO_CLEARANCE_X + 0.04;
      for (let k = 0; k < 8; k++) {
        if (!heroXs.some((hx) => Math.abs(sx - hx) < HERO_CLEARANCE_X)) return sx;
        const leftEsc = Math.min(minHeroX - margin, sx - 0.12);
        const rightEsc = Math.max(maxHeroX + margin, sx + 0.12);
        sx = prefSide < 0 ? leftEsc : rightEsc;
      }
      return sx;
    };

    for (let gi = 0; gi < groups.length; gi++) {
      const g = groups[gi];
      const key = `${beat.beatId}_cg_${gi}_${g.archetype}_${g.count}_${g.formation}_${g.seed ?? 42}`;
      const records = this.getOrBuildGroup(key, g);
      const anchor = g.anchorPos || [0.85, 0, -0.55];

      for (let ri = 0; ri < records.length; ri++) {
        const rec = records[ri];
        rec.rig.rootGroup.visible = true;
        rec.rig.setVisualTint(rec.depthDim, ambientHex, 0.08);

        const fleeShift = g.reaction === 'fleeing' ? beatProgress * 1.45 * (rec.memberIndex % 2 === 0 ? -1 : 1) : 0;
        const preSlot = g.resolvedSlots?.[ri];
        let wx = preSlot ? zoneOffset.x + preSlot.x + fleeShift : zoneOffset.x + anchor[0] + rec.localOffset.x + fleeShift;
        const wy = zoneOffset.y + Math.max(0, anchor[1]) + rec.localOffset.y;
        let wz = preSlot ? zoneOffset.z + preSlot.z : zoneOffset.z + anchor[2] + rec.localOffset.z;

        // 1. Evict cleanly outside EVERY hero's ±0.58m no-occlusion column onto balanced left/right flanks!
        let prefSide = flankRightCount <= flankLeftCount ? 1 : -1;
        if (heroXs.some((hx) => Math.abs(wx - hx) < HERO_CLEARANCE_X)) {
          wx = evictFromHeroColumns(wx, prefSide);
        } else {
          prefSide = wx >= zoneOffset.x ? 1 : -1;
        }

        // 2. Keep sibling extras cleanly spaced (`>= 0.44m`) stepping OUTWARD (never back into hero column!)
        let pushedRear = rec.rowIndex >= 1 || (preSlot?.row ?? 0) >= 1;
        for (let attempt = 0; attempt < 10; attempt++) {
          if (heroXs.some((hx) => Math.abs(wx - hx) < HERO_CLEARANCE_X)) {
            wx = evictFromHeroColumns(wx, prefSide);
          }
          const hit = occupiedExtras.find((o) => Math.abs(o.z - wz) < 0.36 && Math.abs(o.x - wx) < MIN_DX);
          if (!hit) break;
          const dirOut = wx >= zoneOffset.x ? 1 : -1;
          if (Math.abs(wx - zoneOffset.x) < 2.25) {
            wx = hit.x + dirOut * (MIN_DX + 0.07);
          } else {
            wz -= 0.56;
            pushedRear = true;
            wx = evictFromHeroColumns(zoneOffset.x + dirOut * (HERO_CLEARANCE_X + 0.14), dirOut);
          }
        }
        occupiedExtras.push({ x: wx, z: wz });
        if (wx < zoneOffset.x) flankLeftCount++;
        else flankRightCount++;

        if (pushedRear) {
          rec.rig.rootGroup.scale.setScalar(Math.min(rec.heightScale, 0.86));
          rec.rig.setVisualTint(0.86, ambientHex, 0.08);
        }

        const worldPos = new THREE.Vector3(wx, wy, wz);
        const baseFacing = g.facing === 'left' ? -0.45 : g.facing === 'right' ? 0.45 : 0;
        const acting = mapReactionToActing(g.reaction, rec.memberIndex, globalSec);

        rec.rig.updateAnimation({
          action: acting.action,
          pose: acting.pose,
          lookAtTarget: acting.lookAt,
          lipSync: SILENT_LIP_SYNC,
          globalSec: globalSec + rec.memberIndex * 0.37,
          beatProgress,
          worldPos,
          facingYaw: baseFacing + acting.extraYaw,
          cameraWorldPos,
          hasCloseNeighbor: true,
        });
        activeWorldAnchors.push(new THREE.Vector3(wx, wy + 1.45, wz));
      }
    }

    return activeWorldAnchors;
  }

  public clear(): void {
    for (const recs of this.groupCache.values()) {
      for (const r of recs) {
        this.scene.remove(r.rig.rootGroup);
        r.rig.dispose();
      }
    }
    this.groupCache.clear();
  }

  public dispose(): void {
    this.clear();
  }
}
