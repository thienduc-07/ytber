/**
 * Engine V7 ("INFINITE 3D HYBRID STUDIO") TypeScript Schemas (`frontend/src/engine3d/typesV7.ts`).
 * Exact 1:1 parity with `backend/director_v7/schemas.py`.
 */

export type TopologyTypeV7 =
  | 'enclosed_box'
  | 'open_horizon'
  | 'corridor_tunnel'
  | 'aerial_void'
  | 'windowed_interior';

export type CeilingStyleV7 = 'flat' | 'arched' | 'truss_beams' | 'domed' | 'open_rafters';
export type GroundStyleV7 = 'flat' | 'rolling_hills' | 'water_ripples' | 'road_marked';
export type HorizonProfileV7 = 'none' | 'mountains' | 'city_skyline' | 'sand_dunes' | 'coastline' | 'forest';

export type SurfacePatternV7 =
  | 'solid'
  | 'tiles'
  | 'wood_planks'
  | 'bricks'
  | 'metal_panels'
  | 'concrete_stripes'
  | 'road_asphalt'
  | 'water_ripples'
  | 'grass_field'
  | 'sand_dunes'
  | 'stone_blocks'
  | 'striped_awning'
  | 'circuit_grid'
  | 'organic_membrane'
  | 'custom_svg';

export type AmbientParticleV7 =
  | 'none'
  | 'dust'
  | 'rain'
  | 'snow'
  | 'bubbles'
  | 'embers'
  | 'stars'
  | 'pollen';

export type PartShapeV7 =
  | 'box'
  | 'rounded_box'
  | 'cylinder'
  | 'capsule'
  | 'sphere'
  | 'cone'
  | 'torus'
  | 'arch'
  | 'truss_beam'
  | 'tube_spline'
  | 'curved_ribbon'
  | 'extrude_svg'
  | 'plane_svg';

export type ModifierKindV7 =
  | 'flex_bend'
  | 'crack_spread'
  | 'force_arrows_3d'
  | 'scale_ruler_compare'
  | 'diegetic_screen';

export type FaceTintV7 = 'normal' | 'pale_blue' | 'sick_green' | 'blush_red';

export type ExpressionV7 =
  | 'calm_smile'
  | 'smug_half_lid'
  | 'wide_shock'
  | 'nervous_wavy'
  | 'angry_brow'
  | 'happy_arc'
  | 'open_gasp'
  | 'speaking'
  | 'smug'
  | 'serious'
  | 'shocked'
  | 'pain'
  | 'panic'
  | 'relieved';

export type GroundTypeV7 =
  | 'beach_sand_ocean'
  | 'asphalt_city'
  | 'space_void'
  | 'lab_floor'
  | 'cracked_earth'
  | 'forest_grass'
  | 'wood_interior';

export interface EnvironmentSpecV7 {
  skyTop?: string;
  skyBottom?: string;
  horizonColor?: string;
  starfieldOpacity?: number;
  groundType?: GroundTypeV7 | string;
  groundColor?: string;
  ambientLight?: number;
  sunIntensity?: number;
  fogDensity?: number;
}

export type TwoHandActionKindV7 =
  | 'none'
  | 'twirl_prop'
  | 'bend_and_snap_back'
  | 'snap_in_half'
  | 'hold_and_squeeze'
  | 'present_board'
  | 'pass_to_character'
  | 'count_fingers';

export type ShotTypeV7 =
  | 'crane_wide_3d'
  | 'macro_detail_3d'
  | 'diegetic_screen_push'
  | 'explainer_diagram_3d'
  | 'scale_compare_3d'
  | 'metaphor_aerial_3d'
  | 'character_two_hand_demo'
  | 'character_reaction'
  | 'split_screen_vs';

export type RenderModeV7 = 'kit_3d' | 'story_2d' | 'script_3d';
export type SubtitleStyleV7 = 'karaoke_yellow' | 'clean_cinema';

export interface SurfaceSpecV7 {
  pattern: SurfacePatternV7;
  baseColor: string;
  accentColor: string;
  scale?: number;
  roughness?: number;
  svgMarkup?: string | null;
  decalSvg?: string | null;
}

export interface OpeningSpecV7 {
  wall: 'back' | 'left' | 'right' | 'front';
  shape: 'rect' | 'oval' | 'arch';
  position: [number, number];
  size: [number, number];
  frameColor?: string;
  mullions?: number;
}

export interface FloatingElementSpecV7 {
  kind: 'cloud' | 'island' | 'planet' | 'bubble' | 'cell' | 'molecule' | 'debris';
  count?: number;
  color?: string;
  accentColor?: string;
  spread?: [number, number, number];
  speed?: number;
  seed?: number;
}

export interface AtmosphereSpecV7 {
  skyTop?: string;
  skyHorizon?: string;
  skyBottom?: string;
  fogColor?: string;
  fogDensity?: number;
  sunDirection?: [number, number, number];
  sunColor?: string;
  sunIntensity?: number;
  hemiSkyColor?: string;
  hemiGroundColor?: string;
  ambientParticles?: AmbientParticleV7;
  particleColor?: string;
  particleOpacity?: number;
}

export interface TopologySpecV7 {
  type: TopologyTypeV7;
  dimensions?: [number, number, number];
  ceilingStyle?: CeilingStyleV7;
  groundStyle?: GroundStyleV7;
  heightNoise?: number;
  horizonProfile?: HorizonProfileV7;
  openings?: OpeningSpecV7[];
  bayCount?: number;
  bayLength?: number;
  floorSurface?: SurfaceSpecV7;
  wallSurface?: SurfaceSpecV7;
  ceilingSurface?: SurfaceSpecV7;
  floatingElements?: FloatingElementSpecV7[];
  exteriorScrollSpeed?: number;
  exteriorSkyTop?: string;
  exteriorSkyHorizon?: string;
  exteriorGroundColor?: string;
}

export interface ObjectPartV7 {
  id?: string;
  shape: PartShapeV7;
  visible?: boolean;
  position?: [number, number, number];
  rotation?: [number, number, number];
  scale?: [number, number, number];
  color?: string;
  accentColor?: string | null;
  surface?: SurfaceSpecV7 | null;
  svgPath?: string | null;
  svgMarkup?: string | null;
  depth?: number;
  bevel?: number;
  points?: [number, number, number][];
  radius?: number;
  outline?: boolean;
  castShadow?: boolean;
  receiveShadow?: boolean;
  flexRole?: 'none' | 'left_wing' | 'right_wing' | 'beam' | 'rod';
}

export interface InstanceRuleV7 {
  mode: 'grid' | 'along_path' | 'scatter';
  rows?: number;
  cols?: number;
  spacingX?: number;
  spacingZ?: number;
  count?: number;
  pathPoints?: [number, number, number][];
  areaSize?: [number, number, number];
  minScale?: number;
  maxScale?: number;
  randomYaw?: boolean;
  seed?: number;
}

export interface ModifierSpecV7 {
  id: string;
  kind: ModifierKindV7;
  targetObjectId: string;
  triggerNorm?: number;
  durationNorm?: number;
  maxBendY?: number;
  axis?: 'x' | 'z';
  snapBack?: boolean;
  crackColor?: string;
  crackLength?: number;
  crackOffset?: [number, number, number];
  arrowPoints?: [number, number, number][];
  arrowColor?: string;
  arrowCount?: number;
  arrowLabel?: string | null;
  rulerHeight?: number;
  rulerLabel?: string | null;
  rulerValue?: number | null;
  rulerUnit?: string | null;
  label?: string | null;
  value?: number | null;
  unit?: string | null;
  rulerOrientation?: 'vertical' | 'horizontal';
  rulerOffset?: [number, number, number];
  screenTitle?: string;
  displayMode?: 'screen' | 'tv_news' | 'polaroid' | 'scientific_diagram';
  screenSvg?: string | null;
  tickerText?: string;
  captionText?: string;
  chartValues?: number[];
  fromValue?: number | null;
  toValue?: number | null;
  maxGauge?: number | null;
  statusLabel?: string | null;
  countdownDots?: number;
  beaconAlarm?: boolean;
  mode?: 'gauge' | 'line_chart' | 'status_card' | 'visual_feed';
  fromStatus?: string | null;
  toStatus?: string | null;
}

export interface Object3DSpecV7 {
  id: string;
  label?: string;
  visibleBeatIds?: string[];
  position?: [number, number, number];
  rotation?: [number, number, number];
  scale?: [number, number, number];
  visible?: boolean;
  animation?: 'none' | 'float' | 'spin' | 'pulse' | 'fall' | 'crumble' | 'expand' | 'flash' | string;
  diegeticBrandSlot?: string | null;
  parts?: ObjectPartV7[];
  instanceRule?: InstanceRuleV7 | null;
  svgMarkup?: string | null;
  svgStates?: Record<string, string> | null;
  currentState?: string | null;
}

export interface ZoneV7 {
  id: string;
  name: string;
  palette?: { wall?: string; floor?: string; accent?: string; trim?: string };
  topology: TopologySpecV7 & { groundType?: string };
  atmosphere?: AtmosphereSpecV7;
  environment?: EnvironmentSpecV7;
  backdropSvg?: Array<{ id?: string; depth?: string; z?: number; svgMarkup?: string }>;
  objects3D?: Object3DSpecV7[];
  modifiers?: ModifierSpecV7[];
  ambienceBed?: string;
}

export interface CastMemberV7 {
  id: string;
  name: string;
  role?: string;
  isHost?: boolean;
  gender?: 'male' | 'female' | 'neutral';
  skinTone?: string;
  hairStyle?: string;
  hairColor?: string;
  facialHair?: string;
  headgear?: string;
  customHeadgearSvg?: string | null;
  customBadgeSvg?: string | null;
  outfitStyle?: string;
  primaryColor?: string;
  secondaryColor?: string;
  accentColor?: string;
  heldPropSvg?: string | null;
  heldPropLabel?: string | null;
  voiceId?: string;
  voicePitchShift?: number;
}

export interface TwoHandActionSpecV7 {
  kind: TwoHandActionKindV7;
  propSvg?: string | null;
  propLabel?: string | null;
  propColor?: string;
  targetCharacterId?: string | null;
  triggerNorm?: number;
  durationNorm?: number;
  countMax?: number;
}

export interface CharacterStagingV7 {
  characterId: string;
  position?: [number, number, number];
  endPosition?: [number, number, number] | null;
  rotationY?: number;
  action?: string;
  pose?: string;
  expression?: ExpressionV7;
  gazeTarget?: 'camera' | 'up' | 'down' | 'left' | 'right' | 'prop';
  faceTint?: FaceTintV7;
  faceEffect?: string;
  attachSlot?: 'standing' | 'seated';
  seatbelt?: boolean;
  twoHandAction?: TwoHandActionSpecV7 | null;
  entryMotion?: 'none' | 'enter_from_side' | 'exit_offscreen' | 'pass_across';
  entryDirection?: 'left' | 'right';
  appearanceOverride?: Record<string, unknown> | null;
}

export interface CameraDirectiveV7 {
  shotType: ShotTypeV7;
  fromPos?: [number, number, number];
  toPos?: [number, number, number];
  fromTarget?: [number, number, number];
  toTarget?: [number, number, number];
  fov?: number;
  ease?: 'cubic' | 'quartic' | 'linear' | 'back';
  focusTargetId?: string | null;
  microDrift?: number;
  shakeIntensity?: number;
  transitionDurationSec?: number;
  dutchDeg?: number;
}

export interface PropOverrideV7 {
  propId: string;
  visible?: boolean;
  position?: [number, number, number];
  scale?: number;
  targetState?: string;
  motion?: 'none' | 'exit_offscreen' | 'enter_from_side' | 'pass_across' | 'swing_use' | 'shake_vibrate';
  rotationDeg?: number;
}

export interface CaptionChunkV7 {
  text: string;
  startSec: number;
  endSec: number;
  isDialogue?: boolean;
  accentColor?: string;
}

export interface AudioTimelineEntryV7 {
  beat_id: string | number;
  speech_start: number;
  speech_end: number;
  pause_after: number;
  total_duration: number;
  text?: string;
  speaker_id?: string | null;
}

export interface BeatV7 {
  beatId: string;
  beatIndex: number;
  title?: string;
  zoneId: string;
  durationSec: number;
  startSec: number;
  endSec: number;
  audioEndSec?: number | null;
  startFrame?: number;
  endFrame?: number;
  speech: {
    mode: 'narrator' | 'dialogue';
    speakerId?: string | null;
    lipSyncTargetId?: string | null;
    text: string;
    audioDurationSec?: number | null;
    actualDurationSec?: number | null;
  };
  camera: CameraDirectiveV7;
  comparison?: {
    left?: { entityId?: string; label?: string };
    right?: { entityId?: string; label?: string };
  } | null;
  environment?: EnvironmentSpecV7 | null;
  staging?: CharacterStagingV7[];
  crowdGroups?: Array<Record<string, unknown>>;
  groupReaction?: 'none' | 'gasp_look_up' | 'count_123' | 'cheer_jump' | 'murmur';
  activeModifiers?: string[];
  modifierOverrides?: Array<Record<string, unknown>>;
  propOverrides?: PropOverrideV7[];
  topPillLabel?: string | null;
  highlightWords?: string[];
  explainerDisabled?: boolean;
  explainerOverlays?: Array<{
    enabled?: boolean;
    type: 'stat_counter' | 'callout_badge' | 'definition_card' | 'chapter_stamp';
    headline?: string;
    label?: string;
    value?: number | string | null;
    displayValue?: string | null;
    unit?: string;
    suffixText?: string;
    term?: string;
    subtext?: string;
    description?: string;
    accentColor?: string;
    position?: string;
    enterNorm?: number;
    exitNorm?: number;
  }>;
  moodPreset?: string | null;
  entryTransition?: string;
  vfx?: {
    kenBurns?: number;
    breathing?: number;
    microShakeSec?: number;
    freezeSec?: number;
    desaturate?: number;
    vignette?: number;
    bokehOpacity?: number;
    softGlow?: number;
    transitionFlashSec?: number;
    effects?: string[];
  } | null;
  actionOverlays?: Array<Record<string, unknown>>;
  customParticles?: Array<Record<string, unknown>>;
  sfx?: Array<Record<string, unknown>>;
  bgmMood?: string;
  energy?: 'normal' | 'excited' | 'reflective';
  transitionType?: string;
  captions?: CaptionChunkV7[];
  rmsEnvelope?: number[];
}

export type AssetTypeV7 = 'bg_plate' | 'prop_25d' | 'hero_glb';

/**
 * Optional Phase 3B external asset entry attached to a Storyboard V7.
 * Accepts both the camelCase pipeline `/pipeline/runs/{id}` asset summary and
 * snake_case `02_assets.json` result fields for frictionless wiring.
 */
export interface StoryboardAssetV7 {
  assetId?: string;
  asset_id?: string;
  assetType?: AssetTypeV7 | string;
  asset_type?: string;
  status?: string;
  url?: string | null;
  assetUrl?: string | null;
  artifactUrl?: string | null;
  artifact_url?: string | null;
  depthMapUrl?: string | null;
  depth_map_url?: string | null;
  provider?: string | null;
  workflowOrModel?: string | null;
  workflow_or_model?: string | null;
  licenseNote?: string | null;
  license_note?: string | null;
  checksum?: string | null;
  depthMapChecksum?: string | null;
  zoneId?: string | null;
  zone_id?: string | null;
  position?: [number, number, number];
  rotationY?: number;
  height?: number;
  scale?: number | [number, number, number];
  billboard?: boolean;
  visibleBeatIds?: string[];
  metadata?: Record<string, unknown>;
  warning?: Record<string, unknown> | string | null;
}

export interface StoryboardV7 {
  version: string;
  engine: 'v7_3d_hybrid';
  renderMode?: RenderModeV7;
  subtitleStyle?: SubtitleStyleV7;
  storyId: string;
  title: string;
  genre?: string;
  pacingMode?: 'fast_viral' | 'slow_dread' | 'balanced';
  bgmPack?: string;
  channelBrand?: string;
  lockedNarratorVoice?: string;
  fps?: number;
  width?: number;
  height?: number;
  aspectRatio?: '9:16' | '16:9' | '1:1' | string;
  totalDurationSec?: number;
  totalFrames?: number;
  expectedVoiceEndSec?: number | null;
  actualDurationSec?: number | null;
  audioTimeline?: AudioTimelineEntryV7[];
  audioUrl?: string | null;
  audioSpeechHash?: string | null;
  showCaptions?: boolean;
  world: { zones: ZoneV7[] };
  cast: CastMemberV7[];
  beats: BeatV7[];
  /** Optional Phase 3B 2.5D/3D asset layer entries (`bg_plate`, `prop_25d`, `hero_glb`). */
  assets?: StoryboardAssetV7[];
}

export interface DebugStateV7 {
  timeSec: number;
  activeBeatId: string;
  activeZoneId: string;
  visibleZoneIds: string[];
  renderedCharacterIds: string[];
  activeModifierIds: string[];
  shotType: ShotTypeV7;
  irisAlpha: number;
  splitScreenActive: boolean;
  subtitleText: string;
  topPillLabel: string;
}
