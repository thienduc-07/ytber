/**
 * Shared Phase B Dynamic Story-Driven 2.5D Schema
 *
 * Drives per-script unique cast generation, modular 3D world assembly,
 * dynamic Vietnamese props, 5 genre lighting palettes, continuous 3D camera moves,
 * and frame-locked audio/caption/acting timelines.
 */

export type BodyBuild = 'slim' | 'average' | 'stocky' | 'tall';
export type HairStyle = 'short' | 'long' | 'bun' | 'bald' | 'messy' | 'braid';
export type FacialHair = 'none' | 'mustache' | 'beard' | 'stubble';
export type HeadgearType =
  | 'none'
  | 'pith_helmet'
  | 'bowler_hat'
  | 'crown_turban'
  | 'astronaut_visor'
  | 'hood'
  | 'cap'
  | 'glasses';
export type OutfitStyle =
  | 'modern_suit'
  | 'historical_tunic'
  | 'lab_coat'
  | 'casual_street'
  | 'armor_uniform'
  | 'worker_vest';
export type HeldPropType =
  | 'none'
  | 'scroll'
  | 'blueprint'
  | 'tablet'
  | 'lantern'
  | 'sword_hilt'
  | 'newspaper'
  | 'flask'
  | 'briefcase'
  | 'bolt';

export type CharacterPose =
  | 'neutral'
  | 'explaining'
  | 'pointing'
  | 'shocked_sweat'
  | 'furious_purple_steam'
  | 'smug'
  | 'worried'
  | 'thinking'
  | 'celebrating'
  | 'terrified_pale';

export type CharacterEntityType = 'human' | 'shadow_entity' | 'ghost_apparition';
export type PacingMode = 'fast_viral' | 'slow_dread' | 'balanced';

export type VisemeCode = 'rest' | 'A' | 'E' | 'I' | 'O' | 'U' | 'M' | 'F' | 'L';

export interface CharacterDNASpec {
  id: string;
  name: string;
  role: string;
  entityType?: CharacterEntityType;
  bodyBuild: BodyBuild;
  skinTone: string;
  hairStyle: HairStyle;
  hairColor: string;
  facialHair: FacialHair;
  headgear: HeadgearType;
  outfitStyle: OutfitStyle;
  primaryColor: string;
  secondaryColor: string;
  accentColor: string;
  heldProp: HeldPropType;
  rimLightColor?: string;
}

export type TerrainModule =
  | 'cobblestone_street'
  | 'wooden_hall'
  | 'canyon_earth'
  | 'marble_palace'
  | 'sci_fi_deck'
  | 'grass_hill'
  | 'water_dock';

export type BackdropModule =
  | 'historical_pavilion'
  | 'city_buildings'
  | 'canyon_cliffs'
  | 'laboratory_shelves'
  | 'dark_forest'
  | 'corporate_interior'
  | 'cosmic_horizon';

export type StylePaletteId =
  | 'historical_warm'
  | 'mystery_noir'
  | 'science_vibrant'
  | 'horror_eerie'
  | 'drama_golden';

export interface WorldDesignSpec {
  terrain: TerrainModule;
  backdrop: BackdropModule;
  stylePalette: StylePaletteId;
  eraLabel: string;
  moodSummary: string;
  seed?: number;
}

export type DynamicPropKind =
  | 'newspaper'
  | 'scroll'
  | 'blueprint'
  | 'warning_sign'
  | 'document'
  | 'chest'
  | 'glowing_artifact';

export interface DynamicPropSpec {
  kind: DynamicPropKind;
  headline: string;
  subtitle?: string;
  accentColor?: string;
  placement?: 'foreground' | 'midground' | 'hero_pedestal';
}

export type CameraMoveType =
  | 'orbit'
  | 'dolly_in'
  | 'glide_past_foreground'
  | 'depth_reveal'
  | 'crane_down';

export type SfxCueType =
  | 'whoosh'
  | 'pop'
  | 'impact'
  | 'paper_flip'
  | 'alarm'
  | 'horror_sting'
  | 'creak'
  | 'heartbeat'
  | 'train_chug'
  | 'metal_groan'
  | 'derail_crash';

export type ShotType =
  | 'establishing_wide'
  | 'action_sequence'
  | 'macro_insert'
  | 'character_beat';

export type ContinuityMode = 'fresh' | 'continue_from_prev';

export type ActionPrefabKind =
  | 'steam_train'
  | 'buckling_rail_track'
  | 'wooden_door_frame'
  | 'sailing_ship'
  | 'retro_car'
  | 'rocket_craft'
  | 'animated_clock_dial'
  | 'custom_svg_actor';

export type PhysicalEventType =
  | 'none'
  | 'derail_tilt'
  | 'buckle_bend'
  | 'hinge_open'
  | 'impact_jolt'
  | 'float_glide'
  | 'fall_drop'
  | 'scale_pop';

export type SpeedCurveType = 'linear' | 'ease_in' | 'ease_out' | 'ease_in_out';

export interface ActionActorSpec {
  id: string;
  prefab: ActionPrefabKind;
  startPos: [number, number, number];
  endPos: [number, number, number];
  rotationY?: number;
  scale?: number;
  speedCurve?: SpeedCurveType;
  bobAmplitude?: number;
  eventType?: PhysicalEventType;
  eventAt?: number; // Normalized scene progress 0.0..1.0
  shakeIntensity?: number;
  shakeDecay?: number;
  customSvg?: string | null;
  colorTint?: string | null;
  initialEventProgress?: number; // Used by continue_from_prev or macro states
}

export type ParticleEmitterKind =
  | 'smoke_puffs'
  | 'sparks_burst'
  | 'fire_embers'
  | 'dust_kickup'
  | 'rain_streaks'
  | 'ghost_wisps';

export interface ParticleEmitterSpec {
  kind: ParticleEmitterKind;
  position?: [number, number, number];
  attachToActorId?: string | null;
  attachOffset?: [number, number, number];
  triggerAt?: number; // Normalized scene progress 0.0..1.0 (default 0)
  durationNorm?: number; // Active normalized window (default 1.0)
  intensity?: number; // 0.3..2.0
  colorHex?: string;
  seed?: number;
}

export type Custom3DBlockShape = 'box' | 'cylinder' | 'cone' | 'sphere' | 'arch' | 'plane';
export type Custom3DBlockMaterial =
  | 'wood'
  | 'stone'
  | 'metal'
  | 'brick'
  | 'plaster'
  | 'water'
  | 'ice'
  | 'foliage'
  | 'organic'
  | 'glow';

export interface Custom3DBlockSpec {
  shape: Custom3DBlockShape;
  position: [number, number, number];
  rotation?: [number, number, number];
  scale: [number, number, number];
  color: string;
  material: Custom3DBlockMaterial;
  castShadow?: boolean;
}

export interface CustomSvgSceneryLayerSpec {
  depth: 'foreground' | 'midground' | 'background';
  svg: string;
  yOffset?: number;
  scale?: number;
}

export interface ActingCue {
  characterId: string;
  pose: CharacterPose;
  triggerSec: number; // Relative to scene start (or global when flattened)
  leadFrames?: number; // Default 2 frames BEFORE spoken trigger word
}

export interface CaptionCue25D {
  text: string;
  startSec: number;
  endSec: number;
  emphasis: boolean;
  speakerId?: string;
}

export interface VisemeCue25D {
  viseme: VisemeCode;
  startSec: number;
  endSec: number;
  speakerId?: string;
}

export interface Scene25DSpec {
  sceneIndex: number;
  title: string;
  narrationText: string;
  startSec: number;
  endSec: number;
  durationSec: number;
  startFrame: number;
  endFrame: number;
  worldSpec: WorldDesignSpec;
  shotType?: ShotType;
  continuity?: ContinuityMode;
  cameraMove: CameraMoveType;
  cameraSeed: number;
  cameraTargetOverride?: [number, number, number] | null;
  featuredCharacterId?: string | null;
  secondaryCharacterId?: string | null;
  actingCues: ActingCue[];
  actionActors?: ActionActorSpec[];
  particles?: ParticleEmitterSpec[];
  custom3DBlocks?: Custom3DBlockSpec[];
  customSvgSceneryLayers?: CustomSvgSceneryLayerSpec[];
  customBackdropUrl?: string | null;
  propSpec?: DynamicPropSpec | null;
  customSvgProp?: string | null;
  customPngUrl?: string | null;
  sfxCue?: {
    type: SfxCueType;
    offsetSec: number;
    volume?: number;
  } | null;
  captions: CaptionCue25D[];
  visemes: VisemeCue25D[];
}

export interface Story25DManifest {
  storyId: string;
  title: string;
  genre: string;
  eraLabel: string;
  stylePalette: StylePaletteId;
  pacingMode?: PacingMode;
  sourceEngine: string; // 'gemini' | 'openai' | 'ollama' | 'local_art_director' | 'free_ai_bridge_import'
  ttsEngineUsed?: 'edge_tts_neural' | 'macos_fallback' | 'none';
  fps: number;
  width: number;
  height: number;
  totalDurationSec: number;
  totalFrames: number;
  audioUrl?: string | null;
  cast: CharacterDNASpec[];
  worldSpec: WorldDesignSpec;
  scenes: Scene25DSpec[];
}
