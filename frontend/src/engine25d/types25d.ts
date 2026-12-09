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
  | 'heartbeat';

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
  cameraMove: CameraMoveType;
  cameraSeed: number;
  featuredCharacterId: string;
  secondaryCharacterId?: string | null;
  actingCues: ActingCue[];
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
