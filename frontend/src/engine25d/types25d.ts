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
  | 'water_dock'
  | 'harbor_dock'
  | 'open_ocean';

export type BackdropModule =
  | 'historical_pavilion'
  | 'city_buildings'
  | 'canyon_cliffs'
  | 'laboratory_shelves'
  | 'dark_forest'
  | 'corporate_interior'
  | 'cosmic_horizon'
  | 'open_sea_horizon';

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

export type AmbienceBedType =
  | 'rain_night_heavy'
  | 'rain_on_window'
  | 'eerie_house_drone'
  | 'wind_canyon'
  | 'city_traffic_distant'
  | 'lab_hum'
  | 'warm_hearth'
  | 'forest_night_crickets'
  // Phase F Maritime & Historical Ambience Beds
  | 'ocean_night_waves'
  | 'harbor_distant'
  | 'wind_howling'
  | 'courtroom_roomtone'
  | 'city_night';

export type MusicMoodType =
  | 'none'
  | 'horror_dread'
  | 'mystery_tension'
  | 'historical_epic'
  | 'science_wonder'
  | 'drama_cinematic';

export type SfxCueType =
  // Legacy aliases (mapped automatically to real film Foley WAVs)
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
  | 'derail_crash'
  // Phase D1 Contextual Action Foley
  | 'footsteps_wood_slow'
  | 'footsteps_gravel_fast'
  | 'door_creak_heavy'
  | 'door_rattle_locked'
  | 'door_slam_heavy'
  | 'wood_slide_floor'
  | 'ceramic_bowl_clink'
  | 'clock_tick_slow'
  | 'clock_chime_midnight'
  | 'paper_rustle'
  | 'match_ignite'
  | 'water_drip'
  | 'thunder_distant'
  | 'thunder_crack'
  | 'train_chug_real'
  | 'metal_groan_deep'
  | 'crash_debris'
  | 'cloth_rustle'
  | 'key_lock_turn'
  // Phase D1 Emotional / Horror / Dramatic Cues
  | 'heartbeat_slow'
  | 'heartbeat_fast'
  | 'tension_riser_strings'
  | 'silence_drop_boom'
  | 'horror_violin_sting'
  | 'muffled_sobbing_distant'
  | 'whisper_eerie'
  | 'whoosh_soft_air'
  | 'reveal_sub_hit'
  | 'piano_dissonant_note'
  | 'breath_gasp_fear'
  // Phase F Maritime & Historical Physical Foley
  | 'brass_bell_triple'
  | 'ship_horn_deep'
  | 'ship_hull_creak'
  | 'ice_scrape_metal_tear'
  | 'telegraph_lever_clank'
  | 'padlock_rattle'
  | 'key_clink_metal'
  | 'sub_bass_impact'
  | 'silence_drop_hit'
  | 'tension_strings_riser'
  | 'soft_air_whoosh'
  | 'footsteps_wood'
  | 'ceramic_clink';

export interface SfxCueItem {
  type: SfxCueType;
  triggerWord?: string | null;
  offsetSec?: number;
  volume?: number;
  pan?: number; // -1.0 (left) .. 0.0 (center) .. +1.0 (right)
  silenceDropBeforeSec?: number; // e.g. 0.55s total silence before climax horror sting
}

export type ShotType =
  | 'establishing_wide'
  | 'action_sequence'
  | 'macro_insert'
  | 'character_beat';

export type FramingPreset =
  | 'wide_establishing'
  | 'medium_chest'
  | 'closeup_face'
  | 'extreme_eyes'
  | 'over_shoulder'
  | 'low_angle_hero'
  | 'dutch_tilt'
  | 'macro_prop';

export type ForegroundFrameStyle = 'none' | 'doorframe' | 'curtain' | 'pillar';

export type MicroBeatAction =
  | 'camera_punch'
  | 'pose_snap'
  | 'light_flicker'
  | 'gaze_shift'
  | 'callout_pop';

export interface MicroBeatSpec {
  triggerAt: number; // Normalized 0.0..1.0 within shot
  action: MicroBeatAction;
  pose?: CharacterPose;
  gazeTarget?: GazeTarget;
  calloutText?: string;
  intensity?: number;
}

export interface IllustratedLayersSpec {
  backgroundUrl?: string | null;
  midgroundUrl?: string | null;
  foregroundUrl?: string | null;
}

export interface LocationSpec {
  id: string;
  name: string;
  worldSpec: WorldDesignSpec;
  ambienceBed?: AmbienceBedType;
  musicMood?: MusicMoodType;
  custom3DBlocks?: Custom3DBlockSpec[];
  customSvgSceneryLayers?: CustomSvgSceneryLayerSpec[];
  customBackdropUrl?: string | null;
  illustratedLayers?: IllustratedLayersSpec;
  dioramaMode?: 'auto' | 'colonial_mansion' | 'enclosed_corridor' | 'enclosed_moonlight_room' | 'none';
  foregroundFrameStyle?: ForegroundFrameStyle;
}

export type ContinuityMode = 'fresh' | 'continue_from_prev';

export type ActionPrefabKind =
  | 'steam_train'
  | 'buckling_rail_track'
  | 'wooden_door_frame'
  | 'sailing_ship'
  | 'ocean_liner'
  | 'iceberg_mass'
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

export type SpeechSegmentKind = 'narrator' | 'dialogue';
export type GazeTarget = 'camera' | 'left' | 'right' | 'prop' | 'down';

export interface SpeechSegmentSpec {
  kind: SpeechSegmentKind;
  speakerCharacterId: string | null;
  text: string;
  startSec?: number;
  endSec?: number;
  voicePitchShift?: number;
  voiceName?: string | null;
}

export interface ActingCue {
  characterId: string;
  pose: CharacterPose;
  triggerSec: number; // Relative to scene start (or global when flattened)
  leadFrames?: number; // Default 2 frames BEFORE spoken trigger word
  gazeTarget?: GazeTarget;
}

export interface CaptionCue25D {
  text: string;
  startSec: number;
  endSec: number;
  emphasis: boolean;
  speakerId?: string;
  kind?: SpeechSegmentKind;
  speakerName?: string | null;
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
  speechSegments?: SpeechSegmentSpec[];
  startSec: number;
  endSec: number;
  durationSec: number;
  startFrame: number;
  endFrame: number;
  locationId?: string | null;
  framingPreset?: FramingPreset;
  microBeats?: MicroBeatSpec[];
  worldSpec: WorldDesignSpec;
  shotType?: ShotType;
  continuity?: ContinuityMode;
  cameraMove: CameraMoveType;
  cameraSeed: number;
  cameraTargetOverride?: [number, number, number] | null;
  cameraPunchAtSec?: number | null;
  featuredCharacterId?: string | null;
  secondaryCharacterId?: string | null;
  actingCues: ActingCue[];
  actionActors?: ActionActorSpec[];
  particles?: ParticleEmitterSpec[];
  custom3DBlocks?: Custom3DBlockSpec[];
  customSvgSceneryLayers?: CustomSvgSceneryLayerSpec[];
  customBackdropUrl?: string | null;
  customForegroundUrl?: string | null;
  propSpec?: DynamicPropSpec | null;
  customSvgProp?: string | null;
  customPngUrl?: string | null;
  sfxCue?: SfxCueItem | null;
  sfxCues?: SfxCueItem[];
  ambienceBed?: AmbienceBedType;
  musicMood?: MusicMoodType;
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
  lockedVoice?: string;
  showCaptions?: boolean;
  musicMood?: MusicMoodType;
  fps: number;
  width: number;
  height: number;
  totalDurationSec: number;
  totalFrames: number;
  audioUrl?: string | null;
  cast: CharacterDNASpec[];
  worldSpec: WorldDesignSpec;
  locations?: LocationSpec[];
  shots?: Scene25DSpec[];
  scenes: Scene25DSpec[];
}
