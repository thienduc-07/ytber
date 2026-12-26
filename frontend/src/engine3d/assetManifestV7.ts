/**
 * Pure TypeScript contract and fitting math for V7 asset manifests.
 *
 * Coordinate conventions mirror backend/director_v7/asset_manifest.py:
 * - SVG / Canvas 2D: Y-down, translations in pixels.
 * - Three.js 3D: Y-up, translations in meters (bbox min/max are world-local meters).
 * No DOM, WebGL, or Three.js imports belong in this module.
 */

export const ASSET_KINDS_V7 = [
  'svg_prop',
  'svg_accessory',
  'svg_bg_layer',
  'prefab_3d',
] as const;
export type AssetKindV7 = (typeof ASSET_KINDS_V7)[number];

export const SIZE_CLASSES_V7 = [
  'hand_small',
  'hand_medium',
  'hand_large',
  'furniture',
  'structure',
] as const;
export type SizeClassV7 = (typeof SIZE_CLASSES_V7)[number];

export const PLACEMENT_MODES_V7 = ['held', 'grounded', 'worn', 'background'] as const;
export type PlacementModeV7 = (typeof PLACEMENT_MODES_V7)[number];

export const SOCKET_NAMES_V7 = [
  'hand_L',
  'hand_R',
  'head_top',
  'eyes',
  'neck',
  'back',
  'waist',
  'surface_top',
  'ground',
] as const;
export type SocketNameV7 = (typeof SOCKET_NAMES_V7)[number];

export const Z_LAYERS_V7 = [
  'behind_body',
  'behind_hand',
  'between_palm_and_fingers',
  'in_front_of_fingers',
  'on_ground',
] as const;
export type ZLayerV7 = (typeof Z_LAYERS_V7)[number];

export const ASSET_STATUSES_V7 = ['draft', 'verified', 'rejected'] as const;
export type AssetStatusV7 = (typeof ASSET_STATUSES_V7)[number];

export const ASSET_SOURCES_V7 = ['authored', 'generated', 'cc0'] as const;
export type AssetSourceV7 = (typeof ASSET_SOURCES_V7)[number];

export type Vec2 = readonly [number, number];
export type Vec3 = readonly [number, number, number];

export interface SizeClassRuleV7 {
  readonly minRatioH: number;
  readonly maxRatioH: number;
  readonly defaultRatioH: number;
  readonly refCharHeightM: number;
}

/** 1:1 port of backend SIZE_CLASS_RULES (heights are ratios of reference character height). */
export const SIZE_CLASS_RULES: Readonly<Record<SizeClassV7, SizeClassRuleV7>> = {
  hand_small: { minRatioH: 0.06, maxRatioH: 0.14, defaultRatioH: 0.10, refCharHeightM: 1.7 },
  hand_medium: { minRatioH: 0.16, maxRatioH: 0.28, defaultRatioH: 0.22, refCharHeightM: 1.7 },
  hand_large: { minRatioH: 0.38, maxRatioH: 0.65, defaultRatioH: 0.50, refCharHeightM: 1.7 },
  furniture: { minRatioH: 0.40, maxRatioH: 0.90, defaultRatioH: 0.62, refCharHeightM: 1.7 },
  structure: { minRatioH: 1.50, maxRatioH: 4.50, defaultRatioH: 2.40, refCharHeightM: 1.7 },
};

export interface LightSourceAnchorV7 {
  readonly normPos: Vec2;
  readonly color: string;
  readonly radiusRatio: number;
  readonly intensity: number;
}

/** Camel-cased mirror of backend AssetManifest (see asset_manifest.py for validation rules). */
export interface AssetManifestV7 {
  readonly id: string;
  readonly kind: AssetKindV7;
  readonly sizeClass: SizeClassV7;
  readonly requestedHeightRatio?: number | null;
  readonly placement: PlacementModeV7;
  readonly attachTo: string;
  readonly gripNorm?: Vec2 | null;
  readonly baseNorm?: Vec2;
  readonly keepUpright?: boolean | null;
  readonly maxSwingDeg?: number | null;
  readonly allowHeadOverlap?: boolean;
  readonly zLayer?: ZLayerV7;
  readonly lightSource?: LightSourceAnchorV7 | null;
  readonly relativeAssetPath?: string | null;
  readonly contentHash?: string | null;
  readonly version?: string;
  readonly tags?: readonly string[];
  readonly status?: AssetStatusV7;
  readonly source?: AssetSourceV7;
  readonly qaReport?: Readonly<Record<string, unknown>> | null;
}

export interface BBox2D {
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
}

export interface BBox3D {
  readonly min: Vec3;
  readonly max: Vec3;
}

export interface FittedTransform2DInput {
  readonly contentBBox: BBox2D;
  readonly targetHeightPx: number;
  readonly anchorNorm: Vec2;
  readonly socketPosPx: Vec2;
  readonly rotationDeg?: number;
  readonly keepUpright?: boolean;
  readonly maxSwingDeg?: number;
  readonly lightSourceNorm?: Vec2;
}

export interface FittedTransform2D {
  readonly scale: number;
  readonly tx: number;
  readonly ty: number;
  readonly pivotX: number;
  readonly pivotY: number;
  readonly rotationDeg: number;
  readonly worldAnchor: Vec2;
  readonly worldLightPos?: Vec2;
}

export interface FittedTransform3DInput {
  readonly bbox: BBox3D;
  readonly targetHeightM: number;
  readonly anchorNorm: Vec2;
  readonly socketPosM: Vec3;
  readonly rotationZDeg?: number;
  readonly rotationYDeg?: number;
  readonly keepUpright?: boolean;
  readonly maxSwingDeg?: number;
  readonly lightSourceNorm?: Vec2;
}

export interface FittedTransform3D {
  readonly scale: number;
  readonly tx: number;
  readonly ty: number;
  readonly tz: number;
  readonly pivotX: number;
  readonly pivotY: number;
  readonly pivotZ: number;
  readonly rotationYDeg: number;
  readonly rotationZDeg: number;
  readonly worldAnchor: Vec3;
  readonly worldLightPos?: Vec3;
}

function assertFinite(value: number, label: string): void {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new RangeError(`${label} must be a finite number`);
  }
}

function assertNormalizedPair(value: Vec2, label: string): void {
  assertFinite(value[0], `${label}[0]`);
  assertFinite(value[1], `${label}[1]`);
  if (value[0] < 0 || value[0] > 1 || value[1] < 0 || value[1] > 1) {
    throw new RangeError(`${label} must contain values in [0, 1]`);
  }
}

function assertBBox2D(box: BBox2D, label: string): void {
  assertFinite(box.x, `${label}.x`);
  assertFinite(box.y, `${label}.y`);
  assertFinite(box.width, `${label}.width`);
  assertFinite(box.height, `${label}.height`);
  if (box.width <= 0 || box.height <= 0) {
    throw new RangeError(`${label} width and height must be positive`);
  }
}

function clampRotation(
  rotationDeg: number,
  keepUpright: boolean,
  maxSwingDeg: number | undefined,
  label: string,
): number {
  assertFinite(rotationDeg, label);
  if (maxSwingDeg !== undefined) {
    assertFinite(maxSwingDeg, 'maxSwingDeg');
    if (maxSwingDeg < 0) {
      throw new RangeError('maxSwingDeg must be non-negative');
    }
  }
  const limit = maxSwingDeg !== undefined ? maxSwingDeg : keepUpright ? 0 : undefined;
  if (limit === undefined) {
    return rotationDeg;
  }
  return Math.min(limit, Math.max(-limit, rotationDeg));
}

/** Clamp a requested prop-height ratio into the size class bounds. */
export function clampTargetHeightRatio(sizeClass: SizeClassV7, requestedRatio?: number): number {
  const rule = SIZE_CLASS_RULES[sizeClass];
  if (!rule) {
    throw new RangeError(`unknown size class: ${String(sizeClass)}`);
  }
  if (requestedRatio === undefined) {
    return rule.defaultRatioH;
  }
  assertFinite(requestedRatio, 'requestedRatio');
  return Math.min(rule.maxRatioH, Math.max(rule.minRatioH, requestedRatio));
}

/**
 * Fit measured SVG content into a target pixel height anchored at a socket.
 * Transform convention (Y-down): world = R(rotationDeg) * (scale * (p - pivot)) + (tx, ty),
 * with (tx, ty) equal to the socket position so the normalized anchor lands on the socket.
 */
export function computeFittedTransform2D(input: FittedTransform2DInput): FittedTransform2D {
  const { contentBBox, targetHeightPx, anchorNorm, socketPosPx } = input;
  assertBBox2D(contentBBox, 'contentBBox');
  assertFinite(targetHeightPx, 'targetHeightPx');
  if (targetHeightPx <= 0) {
    throw new RangeError('targetHeightPx must be positive');
  }
  assertNormalizedPair(anchorNorm, 'anchorNorm');
  assertFinite(socketPosPx[0], 'socketPosPx[0]');
  assertFinite(socketPosPx[1], 'socketPosPx[1]');

  const rotationDeg = clampRotation(
    input.rotationDeg ?? 0,
    input.keepUpright ?? false,
    input.maxSwingDeg,
    'rotationDeg',
  );
  const scale = targetHeightPx / contentBBox.height;
  if (!Number.isFinite(scale) || scale <= 0) {
    throw new RangeError('computed scale must be finite and positive');
  }
  const pivotX = contentBBox.x + anchorNorm[0] * contentBBox.width;
  const pivotY = contentBBox.y + anchorNorm[1] * contentBBox.height;
  const tx = socketPosPx[0];
  const ty = socketPosPx[1];
  const theta = (rotationDeg * Math.PI) / 180;
  const cos = Math.cos(theta);
  const sin = Math.sin(theta);

  const apply = (px: number, py: number): Vec2 => {
    const dx = (px - pivotX) * scale;
    const dy = (py - pivotY) * scale;
    return [tx + cos * dx - sin * dy, ty + sin * dx + cos * dy];
  };

  const worldAnchor = apply(pivotX, pivotY);
  const result: FittedTransform2D = {
    scale,
    tx,
    ty,
    pivotX,
    pivotY,
    rotationDeg,
    worldAnchor,
  };
  if (input.lightSourceNorm !== undefined) {
    assertNormalizedPair(input.lightSourceNorm, 'lightSourceNorm');
    const lightX = contentBBox.x + input.lightSourceNorm[0] * contentBBox.width;
    const lightY = contentBBox.y + input.lightSourceNorm[1] * contentBBox.height;
    return { ...result, worldLightPos: apply(lightX, lightY) };
  }
  return result;
}

/**
 * Fit a 3D prefab into a target meter height anchored at a socket (Y-up).
 * Rotation order: local Z roll first, then Y yaw. Translation equals socketPosM.
 * Anchor v-normalized coordinate is measured down from the top (bbox.max.y).
 */
export function computeFittedTransform3D(input: FittedTransform3DInput): FittedTransform3D {
  const { bbox, targetHeightM, anchorNorm, socketPosM } = input;
  for (let axis = 0; axis < 3; axis += 1) {
    assertFinite(bbox.min[axis], `bbox.min[${axis}]`);
    assertFinite(bbox.max[axis], `bbox.max[${axis}]`);
    if (bbox.max[axis] <= bbox.min[axis]) {
      throw new RangeError(`bbox must have positive extent on axis ${axis}`);
    }
    assertFinite(socketPosM[axis], `socketPosM[${axis}]`);
  }
  assertFinite(targetHeightM, 'targetHeightM');
  if (targetHeightM <= 0) {
    throw new RangeError('targetHeightM must be positive');
  }
  assertNormalizedPair(anchorNorm, 'anchorNorm');

  const width = bbox.max[0] - bbox.min[0];
  const height = bbox.max[1] - bbox.min[1];
  const depth = bbox.max[2] - bbox.min[2];
  const scale = targetHeightM / height;
  if (!Number.isFinite(scale) || scale <= 0) {
    throw new RangeError('computed scale must be finite and positive');
  }
  const keepUpright = input.keepUpright ?? false;
  const rotationYDeg = clampRotation(
    input.rotationYDeg ?? 0,
    keepUpright,
    input.maxSwingDeg,
    'rotationYDeg',
  );
  const rotationZDeg = clampRotation(
    input.rotationZDeg ?? 0,
    keepUpright,
    input.maxSwingDeg,
    'rotationZDeg',
  );

  const pivotX = bbox.min[0] + anchorNorm[0] * width;
  const pivotY = bbox.max[1] - anchorNorm[1] * height;
  const pivotZ = bbox.min[2] + 0.5 * depth;
  const tx = socketPosM[0];
  const ty = socketPosM[1];
  const tz = socketPosM[2];
  const yaw = (rotationYDeg * Math.PI) / 180;
  const roll = (rotationZDeg * Math.PI) / 180;
  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);
  const cosZ = Math.cos(roll);
  const sinZ = Math.sin(roll);

  const apply = (px: number, py: number, pz: number): Vec3 => {
    const dx = (px - pivotX) * scale;
    const dy = (py - pivotY) * scale;
    const dz = (pz - pivotZ) * scale;
    const rolledX = cosZ * dx - sinZ * dy;
    const rolledY = sinZ * dx + cosZ * dy;
    const yawedX = cosY * rolledX + sinY * dz;
    const yawedZ = -sinY * rolledX + cosY * dz;
    return [tx + yawedX, ty + rolledY, tz + yawedZ];
  };

  const worldAnchor = apply(pivotX, pivotY, pivotZ);
  const result: FittedTransform3D = {
    scale,
    tx,
    ty,
    tz,
    pivotX,
    pivotY,
    pivotZ,
    rotationYDeg,
    rotationZDeg,
    worldAnchor,
  };
  if (input.lightSourceNorm !== undefined) {
    assertNormalizedPair(input.lightSourceNorm, 'lightSourceNorm');
    const lightX = bbox.min[0] + input.lightSourceNorm[0] * width;
    const lightY = bbox.max[1] - input.lightSourceNorm[1] * height;
    const lightZ = bbox.min[2] + 0.5 * depth;
    return { ...result, worldLightPos: apply(lightX, lightY, lightZ) };
  }
  return result;
}

/** Overlap area of `a` with `b` divided by the area of `b` (e.g. head bbox), clamped to [0, 1]. */
export function computeOverlapRatio2D(a: BBox2D, b: BBox2D): number {
  assertBBox2D(b, 'b');
  for (const [key, value] of [
    ['x', a.x],
    ['y', a.y],
    ['width', a.width],
    ['height', a.height],
  ] as const) {
    assertFinite(value, `a.${key}`);
  }
  if (a.width < 0 || a.height < 0) {
    throw new RangeError('a width and height must be non-negative');
  }
  if (a.width === 0 || a.height === 0) {
    return 0;
  }
  const overlapWidth = Math.max(
    0,
    Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x),
  );
  const overlapHeight = Math.max(
    0,
    Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y),
  );
  const ratio = (overlapWidth * overlapHeight) / (b.width * b.height);
  if (!Number.isFinite(ratio)) {
    return 0;
  }
  return Math.min(1, Math.max(0, ratio));
}
