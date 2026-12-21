import { z } from 'zod';
import type { Story25DManifest } from '../engine25d/types25d';

/**
 * Engine V2 ("Rick Clips Standard") Unified Storyboard Schema (`src/schema/storyboardV2.ts`)
 *
 * Key guarantees enforced via Zod + Semantic Validator:
 *  1. ZERO fixed 13-scene / 13-frame cap: supports unlimited Visual Beats (typically 20–36+ beats
 *     at 1.5–2.8s/beat for a 45–60s video).
 *  2. Strict Narrator vs. Dialogue Lip-Sync Lock:
 *       - `speech.mode === 'narrator'` => `speakerId = null`, `lipSyncTargetId = null` (HARD LOCK!).
 *       - `speech.mode === 'dialogue'` => `speakerId` & `lipSyncTargetId` MUST point to a valid cast id.
 *  3. Persistent Shared 3D World (`world.zones[]` placed at real 3D `worldOffset: [x, y, z]`)
 *     enabling continuous `smooth_fly_pan`, `whip_pan`, `dolly_through`, `tracking_follow`, and `punch_zoom`.
 *  4. Generalized Dynamic Themes covering folk horror, historical, maritime, traffic/explainer,
 *     courtroom, science, everyday life, and custom procedural sets.
 *  5. Full V1 backward compatibility (`convertV1ToStoryboardV2`).
 */

export const Vec3Schema = z.tuple([z.number(), z.number(), z.number()]);

export const WorldZoneThemeSchema = z.enum([
  'village_wooden_house',
  'ancestral_altar',
  'city_street',
  'highway_traffic',
  'car_interior',
  'office_balcony',
  'ocean_ship',
  'courtroom',
  'historical_hall',
  'science_lab',
  'canyon_rail',
  'dark_forest',
  'custom_procedural',
  'universal_diorama',
]);
export type WorldZoneTheme = z.infer<typeof WorldZoneThemeSchema>;

export const UniversalStageShellSchema = z.enum([
  'indoor_room',
  'street_exterior',
  'open_nature',
  'water_vessel',
  'vehicle_cabin',
]);
export type UniversalStageShell = z.infer<typeof UniversalStageShellSchema>;

export const DioramaLayerV2Schema = z.object({
  depthBand: z.enum(['far_backdrop', 'mid_architecture', 'set_props', 'foreground_frame']).default('mid_architecture'),
  z: z.number().optional(),
  yOffset: z.number().optional(),
  scale: z.number().min(0.2).max(5.0).optional(),
  svg: z.string().min(10),
});
export type DioramaLayerV2 = z.infer<typeof DioramaLayerV2Schema>;

export const UniversalStageSpecV2Schema = z.object({
  shell: UniversalStageShellSchema.default('indoor_room'),
  floorColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#2F3644'),
  wallColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#222B3B'),
  accentColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#5CE1FF'),
  weather: z.enum(['none', 'rain', 'fog', 'dust', 'sparks']).default('none'),
});
export type UniversalStageSpecV2 = z.infer<typeof UniversalStageSpecV2Schema>;

export const LightingMoodSchema = z.enum([
  'moonlit_cold',
  'oil_lamp_flicker',
  'golden_daylight',
  'night_streetlamps',
  'overcast_dramatic',
  'neon_sci_fi',
  'warm_interior',
  'ocean_moonlight',
]);
export type LightingMood = z.infer<typeof LightingMoodSchema>;

export const SkyStyleSchema = z.enum([
  'day_gradient',
  'sunset_warm',
  'night_stars',
  'storm_overcast',
  'horror_indigo',
  'cosmos_nebula',
  'interior_enclosed',
]);
export type SkyStyle = z.infer<typeof SkyStyleSchema>;

export const OutfitStyleV2Schema = z.enum([
  'modern_suit',
  'historical_tunic',
  'traditional_ao_ba_ba',
  'lab_coat',
  'casual_street',
  'armor_uniform',
  'worker_vest',
  'sailor_uniform',
  'judge_robe',
  'hooded_cloak',
]);
export type OutfitStyleV2 = z.infer<typeof OutfitStyleV2Schema>;

export const CharacterPoseV2Schema = z.enum([
  'neutral',
  'explaining',
  'pointing',
  'shocked_sweat',
  'furious_purple_steam',
  'smug',
  'worried',
  'thinking',
  'celebrating',
  'terrified_pale',
  'angry',
  'happy',
  'proud',
]);
export type CharacterPoseV2 = z.infer<typeof CharacterPoseV2Schema>;

export const BgmMoodV4Schema = z.enum([
  'explainer_bright',
  'reflective_piano',
  'comedy_playful',
  'drama_tension',
  'horror_ambient',
  'none',
]);
export type BgmMoodV4 = z.infer<typeof BgmMoodV4Schema>;

export const BgmPackV4Schema = z.enum([
  'auto_story',
  'explainer_bright',
  'comedy_playful',
  'reflective_piano',
  'drama_tension',
  'horror_ambient',
  'none',
]);
export type BgmPackV4 = z.infer<typeof BgmPackV4Schema>;

export const BeatEnergyV4Schema = z.enum(['normal', 'excited', 'reflective']);
export type BeatEnergyV4 = z.infer<typeof BeatEnergyV4Schema>;

export const CharacterActionV2Schema = z.enum([
  'idle',
  'walk',
  'drive',
  'point',
  'whisper',
  'startled',
  'work_tool',
  'sit',
  'clutch_lantern',
  'look_around',
]);
export type CharacterActionV2 = z.infer<typeof CharacterActionV2Schema>;

export const LookAtTargetSchema = z.enum([
  'camera',
  'left',
  'right',
  'prop',
  'down',
  'up',
  'speaker',
]);
export type LookAtTarget = z.infer<typeof LookAtTargetSchema>;

export const CameraMoveV2Schema = z.enum([
  'smooth_fly_pan',
  'whip_pan',
  'dolly_through',
  'tracking_follow',
  'punch_zoom',
  'orbit',
  'dolly_in',
  'static_drift',
  'crash_zoom',
  'rack_focus',
  'dramatic_reveal',
  'over_the_shoulder',
]);
export type CameraMoveV2 = z.infer<typeof CameraMoveV2Schema>;

export const CameraShotStyleV42Schema = z.enum([
  'standard',
  'crash_zoom',
  'whip_pan',
  'rack_focus',
  'dramatic_reveal',
  'over_the_shoulder',
  'dutch_tension',
  'spotlight_dramatic',
  'split_screen_vs',
  'freeze_intro',
  // Engine V6 Full-Screen Cutaways & Multi-Panel Layouts
  'cutaway_card',
  'comic_trio',
  'pip_monitor',
]);
export type CameraShotStyleV42 = z.infer<typeof CameraShotStyleV42Schema>;

export const CutawayThemeV6Schema = z.enum([
  'tv_news',
  'polaroid_flash',
  'blueprint_chart',
  'cctv_monitor',
]);
export type CutawayThemeV6 = z.infer<typeof CutawayThemeV6Schema>;

export const TransitionTypeV5Schema = z.enum([
  'none',
  'cut',
  'crossfade',
  'whip_pan',
  'iris_wipe',
  'fade_black',
  'diagonal_wipe',
  'zoom_blur_transition',
]);
export type TransitionTypeV5 = z.infer<typeof TransitionTypeV5Schema>;

export const CrowdArchetypeV42Schema = z.enum([
  'business_tycoon',
  'feudal_soldier',
  'villager',
  'office_worker',
  'modern_crowd',
  'student',
  'police',
  'reporter',
]);
export type CrowdArchetypeV42 = z.infer<typeof CrowdArchetypeV42Schema>;

export const CrowdFormationV42Schema = z.enum([
  'semicircle',
  'line_row',
  'two_rows',
  'cluster_behind',
  'surrounding',
]);
export type CrowdFormationV42 = z.infer<typeof CrowdFormationV42Schema>;

export const CrowdReactionV42Schema = z.enum([
  'idle',
  'murmur',
  'shocked_lean',
  'pointing',
  'cheering',
  'fleeing',
  'nodding',
]);
export type CrowdReactionV42 = z.infer<typeof CrowdReactionV42Schema>;

export const CrowdGroupV42Schema = z.object({
  count: z.number().int().min(1).max(10).default(3),
  archetype: CrowdArchetypeV42Schema.catch('modern_crowd').default('modern_crowd'),
  formation: CrowdFormationV42Schema.catch('semicircle').default('semicircle'),
  anchorPos: Vec3Schema.default([0.6, 0, -0.4]),
  facing: z.enum(['left', 'right', 'camera', 'focus']).catch('focus').default('focus'),
  reaction: CrowdReactionV42Schema.catch('idle').default('idle'),
  outfitPalette: z.array(z.string().regex(/^#[0-9a-fA-F]{6}$/)).optional(),
  seed: z.number().int().optional(),
  resolvedSlots: z
    .array(
      z.object({
        id: z.string(),
        x: z.number(),
        z: z.number(),
        row: z.number().int().optional(),
        scale: z.number().optional(),
      })
    )
    .optional(),
});
export type CrowdGroupV42 = z.infer<typeof CrowdGroupV42Schema>;

export const BackdropLayersV46Schema = z.object({
  far_bg: z.string().nullable().optional(),
  mid_bg: z.string().nullable().optional(),
  floor_stage: z.string().nullable().optional(),
  fg_frame: z.string().nullable().optional(),
});
export type BackdropLayersV46 = z.infer<typeof BackdropLayersV46Schema>;

export const FramingPresetV2Schema = z.enum([
  'wide_establishing',
  'medium_chest',
  'closeup_face',
  'extreme_eyes',
  'over_shoulder',
  'low_angle_hero',
  'dutch_tilt',
  'macro_prop',
]);
export type FramingPresetV2 = z.infer<typeof FramingPresetV2Schema>;

export const ShellTypeV3Schema = z.enum([
  'enclosed_room',
  'outdoor_urban',
  'outdoor_nature',
  'vehicle_interior',
  'open_water',
  'stage_minimal',
]);
export type ShellTypeV3 = z.infer<typeof ShellTypeV3Schema>;

export const ZonePaletteV3Schema = z.object({
  wall: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  floor: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  trim: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  accent: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
});
export type ZonePaletteV3 = z.infer<typeof ZonePaletteV3Schema>;

export const FaceEffectV3Schema = z.enum([
  'none',
  'sweat_drop',
  'tear_drop',
  'pale_shock',
  'angry_vein',
  'blush',
  'dizzy_stars',
  'smudge_dirt',
]);
export type FaceEffectV3 = z.infer<typeof FaceEffectV3Schema>;

export const AppearanceOverrideV3Schema = z.object({
  hairStyle: z.string().optional(),
  customHairSvg: z.string().nullable().optional(),
  headgear: z.string().optional(),
  customAccessorySvg: z.string().nullable().optional(),
  outfitStyle: z.string().optional(),
  outfitTint: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  heldPropSvg: z.string().nullable().optional(),
  heldPropLabel: z.string().nullable().optional(),
  faceEffect: FaceEffectV3Schema.optional(),
});
export type AppearanceOverrideV3 = z.infer<typeof AppearanceOverrideV3Schema>;

export const CustomParticleV3Schema = z.object({
  kind: z
    .enum(['strand', 'shard', 'droplet', 'smoke_puff', 'spark', 'paper_note', 'leaf', 'heart', 'star', 'custom_svg'])
    .default('spark'),
  svgMarkup: z.string().nullable().optional(),
  color: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#1E1A1D'),
  motion: z.enum(['fall_gravity', 'burst_out', 'float_up', 'swirl']).default('fall_gravity'),
  originTargetId: z.string().nullable().optional(),
  count: z.number().int().min(1).max(64).default(16),
  intensity: z.number().min(0.1).max(2.0).default(0.8),
});
export type CustomParticleV3 = z.infer<typeof CustomParticleV3Schema>;

export const ComicTextOverlayV3Schema = z.object({
  kind: z.literal('comic_text'),
  text: z.string().min(1),
  style: z.enum(['impact_burst', 'tremble', 'slide_pop', 'whisper_float']).default('impact_burst'),
  color: z.string().default('#FFD166'),
  strokeColor: z.string().default('#111111'),
  anchorTargetId: z.string().nullable().optional(),
  offsetNorm: z.tuple([z.number(), z.number()]).optional(),
  triggerNorm: z.number().min(0).max(1).default(0.18),
  durationNorm: z.number().min(0.1).max(1).default(0.6),
});

export const CalloutBubbleOverlayV3Schema = z.object({
  kind: z.literal('callout_bubble'),
  title: z.string().optional(),
  svgMarkup: z.string().nullable().optional(),
  anchorTargetId: z.string().nullable().optional(),
  position: z.enum(['top_right', 'top_left', 'center_top']).default('top_right'),
  motion: z.enum(['pop_zoom', 'shake_impact']).default('pop_zoom'),
  triggerNorm: z.number().min(0).max(1).default(0.15),
  durationNorm: z.number().min(0.1).max(1).default(0.75),
});

export const ActionOverlayV3Schema = z.discriminatedUnion('kind', [
  ComicTextOverlayV3Schema,
  CalloutBubbleOverlayV3Schema,
]);
export type ActionOverlayV3 = z.infer<typeof ActionOverlayV3Schema>;

export const PropAnimationTypeSchema = z.enum([
  'hinge_door',
  'flip_counter',
  'chair_slide',
  'clock_hands',
  'wheel_spin',
  'gravity_shatter',
  'oil_lamp_flicker',
  'floating_bob',
  'scale_pop',
  'ship_pitch',
  'needle_sweep',
  // Engine V3 universal physical actions (work on ANY prop / SVG state!)
  'swap_state',
  'swing_use',
  'shake_vibrate',
  'pop_in',
  'fade_out',
  'detach_fall',
  'move_to',
  'scale_pulse',
  // Engine V5.1 real spatial prop motions
  'exit_offscreen',
  'enter_from_side',
  'pass_across',
]);
export type PropAnimationType = z.infer<typeof PropAnimationTypeSchema>;

export const EntryMotionV51Schema = z.enum([
  'none',
  'enter_from_side',
  'exit_offscreen',
  'pass_across',
]);
export type EntryMotionV51 = z.infer<typeof EntryMotionV51Schema>;

export const PropOverrideV51Schema = z.object({
  propId: z.string().min(1),
  visible: z.boolean().optional(),
  localPos: Vec3Schema.optional(),
  scale: z.number().min(0.15).max(4.0).optional(),
});
export type PropOverrideV51 = z.infer<typeof PropOverrideV51Schema>;

export const VfxKindV2Schema = z.enum([
  'slanted_rain',
  'drifting_fog',
  'light_dust_motes',
  'metal_glint',
  'vehicle_exhaust_smoke',
  'ship_funnel_smoke',
  'incense_smoke',
  'sparks_burst',
  'whip_motion_blur',
]);
export type VfxKindV2 = z.infer<typeof VfxKindV2Schema>;

export const Custom3DBlockV2Schema = z.object({
  shape: z.enum(['box', 'cylinder', 'cone', 'sphere', 'arch', 'plane']).default('box'),
  position: Vec3Schema.default([0, 1, -3]),
  rotation: Vec3Schema.optional(),
  scale: Vec3Schema.default([1, 1, 1]),
  color: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#6B584C'),
  material: z
    .enum(['wood', 'stone', 'metal', 'brick', 'plaster', 'water', 'ice', 'foliage', 'organic', 'glow'])
    .default('wood'),
  castShadow: z.boolean().optional(),
});

export const CustomSvgLayerV2Schema = z.object({
  depth: z.enum(['foreground', 'midground', 'background']).default('midground'),
  svg: z.string().min(10),
  scale: z.number().min(0.2).max(3.0).optional(),
  yOffset: z.number().min(-5).max(8).optional(),
});

export const ZoneInteractivePropSchema = z.object({
  id: z.string().min(1),
  // Engine V3: accepts ANY free-form string kind (default `custom_svg_prop`) alongside all V2 built-ins!
  kind: z.string().min(1).default('custom_svg_prop'),
  label: z.string().optional(),
  localPos: Vec3Schema.default([0, 0, 0]),
  rotationY: z.number().default(0),
  scale: z.number().min(0.1).max(6).default(1),
  initialValue: z.string().optional(),
  targetValue: z.string().optional(),
  customSvg: z.string().nullable().optional(),
  svgMarkup: z.string().nullable().optional(),
  svgStates: z.record(z.string(), z.string()).optional(),
  currentState: z.string().optional(),
  layerDepth: z.enum(['back', 'mid', 'front']).optional(),
  billboard: z.boolean().optional(),
  width: z.number().min(0.15).max(8).optional(),
  height: z.number().min(0.15).max(8).optional(),
  visible: z.boolean().optional(),
});
export type ZoneInteractiveProp = z.infer<typeof ZoneInteractivePropSchema>;

export const WorldZoneSpecV2Schema = z.object({
  id: z.string().min(1).max(40),
  name: z.string().min(1).max(80),
  theme: WorldZoneThemeSchema.catch('universal_diorama'),
  shellType: ShellTypeV3Schema.optional(),
  palette: ZonePaletteV3Schema.optional(),
  worldOffset: Vec3Schema.default([0, 0, 0]),
  lightingMood: LightingMoodSchema.default('warm_interior'),
  skyStyle: SkyStyleSchema.default('interior_enclosed'),
  ambienceBed: z.string().default('eerie_house_drone'),
  accentHex: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  universalStage: UniversalStageSpecV2Schema.optional(),
  dioramaLayers: z.array(DioramaLayerV2Schema).max(4).optional(),
  props: z.array(ZoneInteractivePropSchema).default([]),
  custom3DBlocks: z.array(Custom3DBlockV2Schema).max(30).optional(),
  customSvgLayers: z.array(CustomSvgLayerV2Schema).max(3).optional(),
  illustratedLayers: z
    .object({
      backgroundUrl: z.string().nullable().optional(),
      midgroundUrl: z.string().nullable().optional(),
      foregroundUrl: z.string().nullable().optional(),
    })
    .optional(),
  // V4.6 Universal Infinite Scenery Engine (3-Tier Multi-Layer Parallax Backdrops)
  visualPrompt: z.string().optional(),
  horizonYNorm: z.number().min(0.55).max(0.78).optional(),
  backdropImagePath: z.string().nullable().optional(),
  backdropLayers: BackdropLayersV46Schema.optional(),
});
export type WorldZoneSpecV2 = z.infer<typeof WorldZoneSpecV2Schema>;

export const CastMemberV2Schema = z.object({
  id: z.string().min(1).max(40),
  name: z.string().min(1).max(48),
  role: z.string().default('protagonist'),
  entityType: z.enum(['human', 'shadow_entity', 'ghost_apparition']).default('human'),
  bodyBuild: z.enum(['slim', 'average', 'stocky', 'tall']).default('average'),
  skinTone: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#EBC09A'),
  hairStyle: z.enum(['short', 'long', 'bun', 'bald', 'messy', 'braid', 'custom_svg']).catch('short').default('short'),
  hairColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#231B1E'),
  facialHair: z.enum(['none', 'mustache', 'beard', 'stubble']).default('none'),
  headgear: z
    .enum([
      'none',
      'pith_helmet',
      'bowler_hat',
      'crown_turban',
      'astronaut_visor',
      'hood',
      'cap',
      'glasses',
      'conical_soldier_hat',
      'mandarin_hat',
      'conical_leaf_hat',
      'royal_crown',
    ])
    .catch('none')
    .default('none'),
  outfitStyle: OutfitStyleV2Schema.catch('casual_street').default('casual_street'),
  primaryColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#364958'),
  secondaryColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#E5DCCB'),
  accentColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).default('#D98A3C'),
  heldProp: z.string().default('none'),
  heldPropSvg: z.string().nullable().optional(),
  heldPropLabel: z.string().nullable().optional(),
  customPropSvg: z.string().nullable().optional(),
  customPropAnchor: z.enum(['hand', 'head']).optional(),
  voiceId: z.string().default('vi-VN-NamMinhNeural'),
  voicePitchShift: z.number().min(-6).max(6).default(0),
  rimLightColor: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
});
export type CastMemberV2 = z.infer<typeof CastMemberV2Schema>;

export const SpeechSpecV2Schema = z
  .object({
    mode: z.enum(['narrator', 'dialogue']).default('narrator'),
    speakerId: z.string().nullable().default(null),
    lipSyncTargetId: z.string().nullable().default(null),
    text: z.string().min(1),
    voiceId: z.string().optional(),
    voicePitchShift: z.number().min(-6).max(6).optional(),
    startSec: z.number().min(0).optional(),
    endSec: z.number().min(0).optional(),
  })
  .transform((val) => {
    // HARD ENGINE LAW: Narrator mode NEVER drives ANY character's mouth!
    if (val.mode === 'narrator') {
      return {
        ...val,
        speakerId: null,
        lipSyncTargetId: null,
      };
    }
    const target = val.lipSyncTargetId || val.speakerId || null;
    return {
      ...val,
      speakerId: target,
      lipSyncTargetId: target,
    };
  });
export type SpeechSpecV2 = z.infer<typeof SpeechSpecV2Schema>;

export const CameraDirectiveV2Schema = z.object({
  moveType: CameraMoveV2Schema.catch('smooth_fly_pan').default('smooth_fly_pan'),
  shotStyle: CameraShotStyleV42Schema.optional(),
  cutawayTheme: CutawayThemeV6Schema.optional(),
  cutawayLabel: z.string().nullable().optional(),
  comparison: z.object({
    left: z.object({ entityId: z.string().min(1), label: z.string().min(1) }),
    right: z.object({ entityId: z.string().min(1), label: z.string().min(1) }),
  }).optional(),
  framing: FramingPresetV2Schema.default('medium_chest'),
  transitionDurationSec: z.number().min(0.08).max(2.0).default(0.45),
  focusTargetId: z.string().nullable().optional(), // characterId or propId
  localOffset: Vec3Schema.optional(),
  fov: z.number().min(22).max(68).optional(),
  dutchDeg: z.number().min(-18).max(18).optional(),
  shakeIntensity: z.number().min(0).max(0.35).optional(),
  punchAtNorm: z.number().min(0).max(1).optional(),
  motionBlurStrength: z.number().min(0).max(1).optional(),
});
export type CameraDirectiveV2 = z.infer<typeof CameraDirectiveV2Schema>;

export const CharacterStagingV2Schema = z.object({
  characterId: z.string().min(1),
  action: CharacterActionV2Schema.default('idle'),
  pose: CharacterPoseV2Schema.default('neutral'),
  localPos: Vec3Schema.default([0, 0, 0.8]),
  endLocalPos: Vec3Schema.optional(),
  facingYaw: z.number().default(0),
  lookAtTarget: LookAtTargetSchema.default('camera'),
  attachedTo: z.string().nullable().optional(), // propId (e.g. 'sedan_car_1', 'altar_table_1', 'balcony_1', 'barber_chair_1')
  attachSlot: z
    .enum(['driver_seat', 'passenger_seat', 'behind_desk', 'on_balcony', 'sitting_chair', 'standing'])
    .optional(),
  expressionTriggerNorm: z.number().min(0).max(1).optional(),
  secondaryPose: CharacterPoseV2Schema.optional(),
  heldPropSvg: z.string().nullable().optional(),
  heldPropLabel: z.string().nullable().optional(),
  customPropSvg: z.string().nullable().optional(),
  customPropAnchor: z.enum(['hand', 'head']).optional(),
  appearanceOverride: AppearanceOverrideV3Schema.optional(),
  entryMotion: EntryMotionV51Schema.optional(),
  entryDirection: z.enum(['left', 'right']).optional(),
});
export type CharacterStagingV2 = z.infer<typeof CharacterStagingV2Schema>;

export const PropAnimationV2Schema = z.object({
  propId: z.string().min(1),
  type: PropAnimationTypeSchema,
  triggerNorm: z.number().min(0).max(1).default(0.25),
  durationNorm: z.number().min(0.05).max(1.0).default(0.6),
  fromValue: z.union([z.number(), z.string()]).optional(),
  toValue: z.union([z.number(), z.string()]).optional(),
  targetState: z.string().optional(),
  targetPos: Vec3Schema.optional(),
  intensity: z.number().min(0.1).max(3.0).default(1.0),
});
export type PropAnimationV2 = z.infer<typeof PropAnimationV2Schema>;

export const VfxCueV2Schema = z.object({
  kind: VfxKindV2Schema,
  intensity: z.number().min(0.1).max(2.0).default(0.8),
  colorHex: z.string().regex(/^#[0-9a-fA-F]{6}$/).optional(),
  attachToId: z.string().nullable().optional(),
  triggerNorm: z.number().min(0).max(1).default(0),
});
export type VfxCueV2 = z.infer<typeof VfxCueV2Schema>;

export const SfxCueV2Schema = z.object({
  type: z.string().min(1),
  triggerWord: z.string().nullable().optional(),
  offsetSec: z.number().min(0).default(0),
  volume: z.number().min(0.05).max(1.2).default(0.62),
  pan: z.number().min(-1).max(1).default(0),
  silenceDropBeforeSec: z.number().min(0).max(1.0).optional(),
});
export type SfxCueV2 = z.infer<typeof SfxCueV2Schema>;

export const CaptionWordV2Schema = z.object({
  word: z.string(),
  startSec: z.number().min(0),
  endSec: z.number().min(0),
  speakerId: z.string().nullable().optional(),
  isDialogue: z.boolean().optional(),
});
export type CaptionWordV2 = z.infer<typeof CaptionWordV2Schema>;

export const VisualBeatV2Schema = z.object({
  beatId: z.string().min(1),
  beatIndex: z.number().int().min(0),
  title: z.string().default('Visual Beat'),
  zoneId: z.string().min(1),
  durationSec: z.number().min(0.3).max(12.0).default(2.2),
  startSec: z.number().min(0).default(0),
  endSec: z.number().min(0).default(2.2),
  audioEndSec: z.number().min(0).optional(),
  startFrame: z.number().int().min(0).default(0),
  endFrame: z.number().int().min(1).default(66),
  speech: SpeechSpecV2Schema,
  speechSegments: z.array(SpeechSpecV2Schema).optional(),
  camera: CameraDirectiveV2Schema.default({
    moveType: 'smooth_fly_pan',
    framing: 'medium_chest',
    transitionDurationSec: 0.45,
  }),
  staging: z.array(CharacterStagingV2Schema).default([]),
  crowdGroups: z.array(CrowdGroupV42Schema).optional(),
  propOverrides: z.array(PropOverrideV51Schema).optional(),
  propAnimations: z.array(PropAnimationV2Schema).default([]),
  vfx: z.array(VfxCueV2Schema).default([]),
  customParticles: z.array(CustomParticleV3Schema).default([]),
  actionOverlays: z.array(ActionOverlayV3Schema).default([]),
  highlightWords: z.array(z.string()).optional(),
  explainerOverlays: z.array(z.record(z.string(), z.any())).optional(),
  moodPreset: z.string().optional(),
  moodVfx: z.record(z.string(), z.any()).optional(),
  sfx: z.array(SfxCueV2Schema).default([]),
  bgmMood: BgmMoodV4Schema.optional(),
  energy: BeatEnergyV4Schema.optional(),
  transitionType: TransitionTypeV5Schema.optional(),
  captions: z.array(CaptionWordV2Schema).default([]),
  /** Real 30fps normalized [0..1] audio RMS amplitude envelope per frame of this beat (0 for narrator!). */
  rmsEnvelope: z.array(z.number().min(0).max(1)).optional(),
  visemes: z
    .array(
      z.object({
        viseme: z.enum(['rest', 'A', 'E', 'I', 'O', 'U', 'M', 'F', 'L']),
        startSec: z.number().min(0),
        endSec: z.number().min(0),
        speakerId: z.string().nullable().optional(),
      })
    )
    .optional(),
});
export type VisualBeatV2 = z.infer<typeof VisualBeatV2Schema>;

const PRESERVE_NULL_KEYS = new Set(['speakerId', 'lipSyncTargetId', 'attachedTo', 'audioUrl', 'focusTargetId']);

function stripNullOptionals(input: unknown): unknown {
  if (Array.isArray(input)) {
    return input.map(stripNullOptionals);
  }
  if (input && typeof input === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(input as Record<string, unknown>)) {
      if (v === null && !PRESERVE_NULL_KEYS.has(k)) continue;
      out[k] = stripNullOptionals(v);
    }
    return out;
  }
  return input;
}

const StoryboardV2ObjectSchema = z.object({
  version: z
    .union([
      z.literal('2.0'),
      z.literal('3.0'),
      z.literal('4.0'),
      z.literal('4.6'),
      z.literal('5.0'),
      z.literal('5.1'),
      z.literal('6.0'),
    ])
    .default('2.0'),
  storyId: z.string().min(1),
  title: z.string().min(1),
  genre: z.string().default('explainer_general'),
  eraLabel: z.string().default(''),
  pacingMode: z.enum(['fast_viral', 'slow_dread', 'balanced']).default('fast_viral'),
  bgmPack: BgmPackV4Schema.optional(),
  sourceEngine: z.string().default('director_v2_two_stage'),
  ttsEngineUsed: z.string().default('none'),
  lockedNarratorVoice: z.string().default('vi-VN-NamMinhNeural'),
  fps: z.number().int().min(24).max(60).default(30),
  width: z.number().int().default(1080),
  height: z.number().int().default(1920),
  totalDurationSec: z.number().min(0).default(0),
  totalFrames: z.number().int().min(0).default(0),
  expectedVoiceEndSec: z.number().min(0).optional(),
  audioUrl: z.string().nullable().optional(),
  showCaptions: z.boolean().optional(),
  world: z.object({
    zones: z.array(WorldZoneSpecV2Schema).min(1),
  }),
  cast: z.array(CastMemberV2Schema).min(1),
  beats: z.array(VisualBeatV2Schema).min(1),
});

export const StoryboardV2Schema = z.preprocess(stripNullOptionals, StoryboardV2ObjectSchema);
export type StoryboardV2 = z.infer<typeof StoryboardV2ObjectSchema>;

export interface SemanticValidationResult {
  storyboard: StoryboardV2;
  warnings: string[];
  repairsApplied: number;
}

const HORROR_BANNED_OUTFITS = new Set<OutfitStyleV2>(['modern_suit', 'lab_coat']);
const HORROR_BANNED_THEMES = new Set<WorldZoneTheme>(['office_balcony', 'science_lab']);
const HISTORICAL_BANNED_THEMES = new Set<WorldZoneTheme>(['office_balcony', 'highway_traffic', 'car_interior', 'science_lab']);

/**
 * Semantic Validator & Auto-Repair Gate (runs BEFORE render on every generated or imported V2 storyboard):
 *  1. Guarantees `speech.mode === 'narrator'` ALWAYS enforces `lipSyncTargetId = null` (0% narrator lip-sync).
 *  2. Blocks thematic mismatches (e.g. no `modern_suit`, `office_balcony`, or cartoon `furious_purple_steam`
 *     in Vietnamese folk horror / historical stories).
 *  3. Verifies every `zoneId` and `characterId` reference resolves cleanly to `world.zones` / `cast`.
 */
export function validateStoryboardSemantics(input: StoryboardV2): SemanticValidationResult {
  const warnings: string[] = [];
  let repairsApplied = 0;

  const sb: StoryboardV2 = structuredClone(input);
  const genreLow = `${sb.genre} ${sb.eraLabel} ${sb.title}`.toLowerCase();
  const isHorror =
    genreLow.includes('horror') ||
    genreLow.includes('kinh dị') ||
    genreLow.includes('truyện ma') ||
    genreLow.includes('dân gian') ||
    genreLow.includes('bàn thờ') ||
    sb.pacingMode === 'slow_dread';
  const isHistorical =
    genreLow.includes('historical_ancient') ||
    genreLow.includes('cổ trang') ||
    genreLow.includes('đại việt');

  // 1. Validate world.zones themes against genre
  const zoneIds = new Set<string>();
  for (const z of sb.world.zones) {
    zoneIds.add(z.id);
    if (isHorror && HORROR_BANNED_THEMES.has(z.theme)) {
      warnings.push(`Semantic Repair: Zone "${z.name}" đổi theme '${z.theme}' -> 'village_wooden_house' để khớp tông kinh dị.`);
      z.theme = 'village_wooden_house';
      z.lightingMood = 'oil_lamp_flicker';
      repairsApplied++;
    } else if (isHistorical && HISTORICAL_BANNED_THEMES.has(z.theme)) {
      warnings.push(`Semantic Repair: Zone "${z.name}" đổi theme '${z.theme}' -> 'historical_hall' để khớp bối cảnh cổ trang.`);
      z.theme = 'historical_hall';
      repairsApplied++;
    }
    // Engine V3 Enclosed-Room Hard Law: skyStyle === 'interior_enclosed' <-> shellType === 'enclosed_room'
    if (z.skyStyle === 'interior_enclosed' || z.shellType === 'enclosed_room') {
      z.shellType = 'enclosed_room';
      z.skyStyle = 'interior_enclosed';
    }
  }

  // 2. Validate cast outfits against genre
  const castIds = new Set<string>();
  for (const c of sb.cast) {
    castIds.add(c.id);
    const nameLow = c.name.toLowerCase();
    if (isHorror && HORROR_BANNED_OUTFITS.has(c.outfitStyle)) {
      const targetOutfit: OutfitStyleV2 =
        nameLow.includes('bà') || nameLow.includes('cụ') || nameLow.includes('lão')
          ? 'traditional_ao_ba_ba'
          : 'casual_street';
      warnings.push(`Semantic Repair: Nhân vật "${c.name}" đổi trang phục '${c.outfitStyle}' -> '${targetOutfit}' (cấm vest trong truyện ma).`);
      c.outfitStyle = targetOutfit;
      repairsApplied++;
    }
    if (isHistorical && (c.outfitStyle === 'modern_suit' || c.outfitStyle === 'lab_coat' || c.outfitStyle === 'casual_street')) {
      warnings.push(`Semantic Repair: Nhân vật "${c.name}" đổi trang phục '${c.outfitStyle}' -> 'historical_tunic'.`);
      c.outfitStyle = 'historical_tunic';
      repairsApplied++;
    }
  }

  const defaultZoneId = sb.world.zones[0].id;
  const defaultCharId = sb.cast[0].id;

  // 3. Validate every Visual Beat (NO cap on beat count!)
  let cursorFrame = 0;
  const fps = sb.fps || 30;
  for (let i = 0; i < sb.beats.length; i++) {
    const b = sb.beats[i];
    b.beatIndex = i;
    if (!zoneIds.has(b.zoneId)) {
      warnings.push(`Beat #${i + 1}: zoneId '${b.zoneId}' không tồn tại -> fallback '${defaultZoneId}'.`);
      b.zoneId = defaultZoneId;
      repairsApplied++;
    }

    // Enforce HARD Narrator vs Dialogue Lip-Sync Gate on primary speech AND all speechSegments
    const repairSpeech = (sp: SpeechSpecV2) => {
      if (sp.mode === 'narrator') {
        if (sp.lipSyncTargetId !== null || sp.speakerId !== null) {
          sp.speakerId = null;
          sp.lipSyncTargetId = null;
          repairsApplied++;
        }
      } else {
        const tgt = sp.lipSyncTargetId || sp.speakerId;
        if (!tgt || !castIds.has(tgt)) {
          const stagedId = b.staging[0]?.characterId;
          const resolved = stagedId && castIds.has(stagedId) ? stagedId : defaultCharId;
          sp.speakerId = resolved;
          sp.lipSyncTargetId = resolved;
          warnings.push(`Beat #${i + 1}: dialogue thiếu speakerId hợp lệ -> gán '${resolved}'.`);
          repairsApplied++;
        } else {
          sp.speakerId = tgt;
          sp.lipSyncTargetId = tgt;
        }
      }
    };
    repairSpeech(b.speech);
    if (b.speechSegments && b.speechSegments.length > 0) {
      for (const seg of b.speechSegments) repairSpeech(seg);
    }

    // Validate staging character references & ban cartoon steam poses in serious horror!
    for (const st of b.staging) {
      if (!castIds.has(st.characterId)) {
        st.characterId = defaultCharId;
        repairsApplied++;
      }
      if (isHorror && (st.pose === 'furious_purple_steam' || st.pose === 'celebrating')) {
        warnings.push(`Semantic Repair: Beat #${i + 1} đổi pose hài '${st.pose}' -> 'terrified_pale' để giữ tông kinh dị.`);
        st.pose = 'terrified_pale';
        repairsApplied++;
      }
      if (isHorror && st.secondaryPose === 'furious_purple_steam') {
        st.secondaryPose = 'worried';
        repairsApplied++;
      }
    }

    // Ensure consistent frame bounds
    const dur = Math.max(0.9, b.durationSec || 2.2);
    const fc = Math.max(27, Math.round(dur * fps));
    b.startFrame = cursorFrame;
    b.endFrame = cursorFrame + fc;
    b.startSec = Number((cursorFrame / fps).toFixed(3));
    b.endSec = Number(((cursorFrame + fc) / fps).toFixed(3));
    b.durationSec = Number((fc / fps).toFixed(3));
    cursorFrame += fc;
  }

  sb.totalFrames = cursorFrame;
  sb.totalDurationSec = Number((cursorFrame / fps).toFixed(3));

  return { storyboard: sb, warnings, repairsApplied };
}

function mapLegacyTerrainToTheme(terrain: string, backdrop: string, genre: string): WorldZoneTheme {
  const g = genre.toLowerCase();
  if (terrain === 'open_ocean' || terrain === 'harbor_dock' || terrain === 'water_dock') return 'ocean_ship';
  if (terrain === 'canyon_earth' || backdrop === 'canyon_cliffs') return 'canyon_rail';
  if (terrain === 'sci_fi_deck' || backdrop === 'laboratory_shelves' || backdrop === 'cosmic_horizon') return 'science_lab';
  if (g.includes('horror') || backdrop === 'dark_forest') {
    return terrain === 'wooden_hall' ? 'ancestral_altar' : 'village_wooden_house';
  }
  if (terrain === 'marble_palace' || backdrop === 'historical_pavilion') return 'historical_hall';
  if (terrain === 'cobblestone_street' || backdrop === 'city_buildings') return 'city_street';
  return 'office_balcony';
}

/**
 * Converts a legacy Phase B/E/F `Story25DManifest` (V1) cleanly into a full `StoryboardV2`
 * with spatial `worldOffset` zones and strict Narrator/Dialogue lip-sync locking.
 */
export function convertV1ToStoryboardV2(v1: Story25DManifest): StoryboardV2 {
  const rawLocs = v1.locations && v1.locations.length > 0
    ? v1.locations
    : [
        {
          id: 'loc_1',
          name: v1.eraLabel || 'Bối cảnh chính',
          worldSpec: v1.worldSpec,
          ambienceBed: v1.scenes[0]?.ambienceBed || 'eerie_house_drone',
        },
      ];

  const zones: WorldZoneSpecV2[] = rawLocs.map((loc, idx) => {
    const theme = mapLegacyTerrainToTheme(loc.worldSpec.terrain, loc.worldSpec.backdrop, v1.genre || '');
    const isHorror = v1.stylePalette === 'horror_eerie' || v1.pacingMode === 'slow_dread';
    return {
      id: loc.id,
      name: loc.name,
      theme,
      // Place zones along a continuous 3D spatial world rail so CameraDirector can fly seamlessly!
      worldOffset: [idx * 18, 0, (idx % 2 === 0 ? 0 : -6)],
      lightingMood: isHorror
        ? 'oil_lamp_flicker'
        : theme === 'ocean_ship'
          ? 'ocean_moonlight'
          : theme === 'science_lab'
            ? 'neon_sci_fi'
            : theme === 'city_street'
              ? 'night_streetlamps'
              : 'warm_interior',
      skyStyle: isHorror
        ? 'horror_indigo'
        : theme === 'ocean_ship'
          ? 'night_stars'
          : theme === 'science_lab'
            ? 'cosmos_nebula'
            : 'sunset_warm',
      ambienceBed: loc.ambienceBed || 'eerie_house_drone',
      props: [],
      custom3DBlocks: loc.custom3DBlocks as any,
      customSvgLayers: loc.customSvgSceneryLayers as any,
      illustratedLayers: loc.illustratedLayers,
    };
  });

  const cast: CastMemberV2[] = (v1.cast || []).map((c) => ({
    id: c.id,
    name: c.name,
    role: c.role || 'protagonist',
    entityType: c.entityType || 'human',
    bodyBuild: c.bodyBuild || 'average',
    skinTone: /^#[0-9a-fA-F]{6}$/.test(c.skinTone) ? c.skinTone : '#EBC09A',
    hairStyle: c.hairStyle || 'short',
    hairColor: /^#[0-9a-fA-F]{6}$/.test(c.hairColor) ? c.hairColor : '#231B1E',
    facialHair: c.facialHair || 'none',
    headgear: c.headgear || 'none',
    outfitStyle: (c.outfitStyle as OutfitStyleV2) || 'casual_street',
    primaryColor: /^#[0-9a-fA-F]{6}$/.test(c.primaryColor) ? c.primaryColor : '#364958',
    secondaryColor: /^#[0-9a-fA-F]{6}$/.test(c.secondaryColor) ? c.secondaryColor : '#E5DCCB',
    accentColor: /^#[0-9a-fA-F]{6}$/.test(c.accentColor) ? c.accentColor : '#D98A3C',
    heldProp: c.heldProp || 'none',
    voiceId: 'vi-VN-NamMinhNeural',
    voicePitchShift: 0,
    rimLightColor: c.rimLightColor,
  }));

  const defaultZoneId = zones[0]?.id || 'loc_1';

  const beats: VisualBeatV2[] = (v1.scenes || []).map((sc, idx) => {
    const segs = (sc.speechSegments || []).map((s) =>
      SpeechSpecV2Schema.parse({
        mode: s.kind === 'dialogue' ? 'dialogue' : 'narrator',
        speakerId: s.kind === 'dialogue' ? s.speakerCharacterId ?? null : null,
        lipSyncTargetId: s.kind === 'dialogue' ? s.speakerCharacterId ?? null : null,
        text: s.text || sc.narrationText,
        voiceId: s.voiceName,
        voicePitchShift: s.voicePitchShift,
        startSec: s.startSec,
        endSec: s.endSec,
      })
    );
    const primarySpeech =
      segs.find((s) => s.mode === 'dialogue') ||
      segs[0] ||
      SpeechSpecV2Schema.parse({
        mode: 'narrator',
        speakerId: null,
        lipSyncTargetId: null,
        text: sc.narrationText || `Beat ${idx + 1}`,
        startSec: sc.startSec,
        endSec: sc.endSec,
      });

    const staging: CharacterStagingV2[] = [];
    if (sc.featuredCharacterId) {
      const cue = (sc.actingCues || []).find((c) => c.characterId === sc.featuredCharacterId);
      staging.push({
        characterId: sc.featuredCharacterId,
        action: cue?.pose === 'pointing' ? 'point' : cue?.pose === 'terrified_pale' ? 'startled' : 'idle',
        pose: (cue?.pose as CharacterPoseV2) || 'neutral',
        localPos: [-0.25, 0, 1.2],
        facingYaw: 0,
        lookAtTarget: (cue?.gazeTarget as LookAtTarget) || 'camera',
      });
    }
    if (sc.secondaryCharacterId) {
      const cue2 = (sc.actingCues || []).find((c) => c.characterId === sc.secondaryCharacterId);
      staging.push({
        characterId: sc.secondaryCharacterId,
        action: 'idle',
        pose: (cue2?.pose as CharacterPoseV2) || 'neutral',
        localPos: [0.65, 0, -0.4],
        facingYaw: -0.2,
        lookAtTarget: 'left',
      });
    }

    const moveType: CameraMoveV2 =
      sc.framingPreset === 'dutch_tilt' || sc.framingPreset === 'extreme_eyes'
        ? 'punch_zoom'
        : sc.cameraMove === 'glide_past_foreground'
          ? 'dolly_through'
          : sc.cameraMove === 'depth_reveal'
            ? 'whip_pan'
            : 'smooth_fly_pan';

    return {
      beatId: `beat_${idx + 1}`,
      beatIndex: idx,
      title: sc.title || `Beat ${idx + 1}`,
      zoneId: sc.locationId || defaultZoneId,
      durationSec: sc.durationSec,
      startSec: sc.startSec,
      endSec: sc.endSec,
      startFrame: sc.startFrame,
      endFrame: sc.endFrame,
      speech: primarySpeech,
      speechSegments: segs.length > 0 ? segs : [primarySpeech],
      camera: {
        moveType,
        framing: (sc.framingPreset as FramingPresetV2) || 'medium_chest',
        transitionDurationSec: 0.42,
        focusTargetId: sc.featuredCharacterId || null,
      },
      staging,
      propAnimations: [],
      vfx: [],
      customParticles: [],
      actionOverlays: [],
      sfx: (sc.sfxCues || (sc.sfxCue ? [sc.sfxCue] : [])).map((c) => ({
        type: c.type,
        triggerWord: c.triggerWord ?? null,
        offsetSec: c.offsetSec ?? 0,
        volume: c.volume ?? 0.62,
        pan: c.pan ?? 0,
        silenceDropBeforeSec: c.silenceDropBeforeSec,
      })),
      captions: (sc.captions || []).map((cp) => ({
        word: cp.text,
        startSec: cp.startSec,
        endSec: cp.endSec,
        speakerId: cp.speakerId ?? null,
        isDialogue: cp.kind === 'dialogue',
      })),
      visemes: sc.visemes,
    };
  });

  const parsed = StoryboardV2Schema.parse({
    version: '2.0',
    storyId: v1.storyId,
    title: v1.title,
    genre: v1.genre || 'explainer_general',
    eraLabel: v1.eraLabel || '',
    pacingMode: v1.pacingMode || 'fast_viral',
    sourceEngine: v1.sourceEngine || 'v1_upgraded',
    ttsEngineUsed: v1.ttsEngineUsed || 'none',
    lockedNarratorVoice: v1.lockedVoice || 'vi-VN-NamMinhNeural',
    fps: v1.fps || 30,
    width: v1.width || 1080,
    height: v1.height || 1920,
    totalDurationSec: v1.totalDurationSec,
    totalFrames: v1.totalFrames,
    audioUrl: v1.audioUrl ?? null,
    showCaptions: v1.showCaptions,
    world: { zones },
    cast,
    beats,
  });

  return validateStoryboardSemantics(parsed).storyboard;
}

/**
 * Validates raw JSON (accepting BOTH V2 and legacy V1 manifests) through Zod + Semantic Validator.
 */
export function parseAndValidateStoryboardV2(raw: unknown): SemanticValidationResult {
  if (raw && typeof raw === 'object' && 'world' in raw && 'beats' in raw) {
    const parsed = StoryboardV2Schema.parse(raw);
    return validateStoryboardSemantics(parsed);
  }
  // Legacy V1 manifest fallback
  const converted = convertV1ToStoryboardV2(raw as Story25DManifest);
  return validateStoryboardSemantics(converted);
}
