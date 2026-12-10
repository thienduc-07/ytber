import {
  parseAndValidateStoryboardV2,
  StoryboardV2Schema,
  validateStoryboardSemantics,
  type StoryboardV2,
  type VisualBeatV2,
} from '../schema/storyboardV2';

/**
 * Engine V2 Two-Stage AI Director Pipeline (`src/ai/directorPipeline.ts`)
 *
 * Eliminates `Failed to fetch` / proxy timeouts completely on 20–36+ beat stories:
 *   - Stage 1: `POST /api/v1/director/v2/outline` (fast World Map + Cast + Beat Outline)
 *   - Stage 2: `POST /api/v1/director/v2/beats-batch` (6–8 beats/request with per-batch retry)
 *   - Validation: Zod `StoryboardV2Schema` + `validateStoryboardSemantics()` (hard narrator gate!)
 *   - Stage 3: `POST /api/v1/director/v2/audio/stream` (Server-Sent Events streaming live progress
 *     while synthesizing anti-throttled Neural Edge-TTS + 30fps RMS envelopes + -14 LUFS mastering)
 */

export interface PipelineProgressEvent {
  stage: 'outline' | 'beats_batch' | 'validate' | 'audio' | 'done';
  percent: number;
  message: string;
  completedBeats?: number;
  totalBeats?: number;
}

export interface DirectorV2PipelineOptions {
  scriptText: string;
  targetDurationSec?: number;
  pacingMode?: 'fast_viral' | 'slow_dread' | 'balanced';
  synthesizeAudio?: boolean;
  narratorVoice?: string;
  geminiApiKey?: string | null;
  openaiApiKey?: string | null;
  ollamaUrl?: string | null;
  batchSize?: number;
  onProgress?: (ev: PipelineProgressEvent) => void;
}

export interface DirectorV2PipelineResult {
  storyboard: StoryboardV2;
  warnings: string[];
  audioMeta: Record<string, any> | null;
  ttsEngineUsed: string;
}

async function fetchJsonWithRetry<T>(
  url: string,
  body: Record<string, unknown>,
  maxRetries = 2
): Promise<T> {
  let lastErr: unknown = null;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!resp.ok) {
        const txt = await resp.text();
        throw new Error(`HTTP ${resp.status}: ${txt.slice(0, 260)}`);
      }
      return (await resp.json()) as T;
    } catch (err) {
      lastErr = err;
      if (attempt < maxRetries) {
        await new Promise((r) => setTimeout(r, 600 * (attempt + 1)));
      }
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error(String(lastErr));
}

/**
 * Consumes Server-Sent Events from `/api/v1/director/v2/audio/stream` so 25–36+ beat
 * audio synthesis streams live status without ever hitting idle proxy timeouts!
 */
export async function streamV2StoryboardAudio(
  storyboard: StoryboardV2,
  narratorVoice = 'vi-VN-NamMinhNeural',
  onProgress?: (ev: PipelineProgressEvent) => void
): Promise<{ storyboard: StoryboardV2; audioMeta: Record<string, any>; ttsEngineUsed: string }> {
  const resp = await fetch('/api/v1/director/v2/audio/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({
      storyboard,
      narrator_voice: narratorVoice,
      target_lufs: -14.0,
    }),
  });
  if (!resp.ok || !resp.body) {
    const errTxt = await resp.text().catch(() => '');
    throw new Error(`Audio stream HTTP ${resp.status}: ${errTxt.slice(0, 240)}`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let finalStoryboard: StoryboardV2 | null = null;
  let finalAudioMeta: Record<string, any> | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() ?? '';

    for (const block of blocks) {
      const dataLines = block
        .split('\n')
        .filter((l) => l.startsWith('data:'))
        .map((l) => l.slice(5).trim());
      if (dataLines.length === 0) continue;
      let payload: any;
      try {
        payload = JSON.parse(dataLines.join('\n'));
      } catch {
        continue;
      }

      if (payload.event === 'error') {
        throw new Error(payload.message || 'Lỗi SSE audio stream V2');
      }
      if (payload.event === 'progress') {
        const scaledPct = 55 + Math.round((Number(payload.percent) || 0) * 0.45);
        onProgress?.({
          stage: 'audio',
          percent: Math.min(99, scaledPct),
          message: String(payload.message || 'Đang tổng hợp âm thanh...'),
        });
      }
      if (payload.event === 'complete' && payload.storyboard) {
        const validated = parseAndValidateStoryboardV2(payload.storyboard);
        finalStoryboard = validated.storyboard;
        finalAudioMeta = payload.audio_meta || {};
      }
    }
  }

  if (!finalStoryboard || !finalAudioMeta) {
    throw new Error('SSE audio stream kết thúc mà không có kết quả cuối.');
  }

  return {
    storyboard: finalStoryboard,
    audioMeta: finalAudioMeta,
    ttsEngineUsed: String(finalAudioMeta.tts_engine_used || finalStoryboard.ttsEngineUsed || 'edge_tts_neural'),
  };
}

/**
 * Executes the full Engine V2 Two-Stage Pipeline:
 *   Stage 1 (Outline) -> Stage 2 (Batched Beats 6–8/req) -> Zod + Semantic Validator -> Stage 3 (SSE Audio).
 */
export async function runTwoStageDirectorPipeline(
  opts: DirectorV2PipelineOptions
): Promise<DirectorV2PipelineResult> {
  const batchSize = Math.max(4, Math.min(8, opts.batchSize ?? 6));

  opts.onProgress?.({
    stage: 'outline',
    percent: 8,
    message: 'Giai đoạn 1/3: Đang dựng World Map 3D, Cast & chia Visual Beats (1.5–2.8s)...',
  });

  const stage1 = await fetchJsonWithRetry<{ outline: any }>('/api/v1/director/v2/outline', {
    script_text: opts.scriptText,
    target_duration_sec: opts.targetDurationSec ?? 55,
    pacing_mode: opts.pacingMode ?? null,
    gemini_api_key: opts.geminiApiKey || null,
    openai_api_key: opts.openaiApiKey || null,
    ollama_url: opts.ollamaUrl || null,
  });

  const outline = stage1.outline;
  const totalBeats: number = Number(outline.totalBeats || outline.beatOutline?.length || 0);
  if (totalBeats <= 0) {
    throw new Error('Stage 1 Outline không sinh được Visual Beat nào.');
  }

  opts.onProgress?.({
    stage: 'beats_batch',
    percent: 18,
    completedBeats: 0,
    totalBeats,
    message: `Giai đoạn 2/3: Đã tạo ${outline.world.zones.length} khu vực 3D & ${totalBeats} beats. Đang dựng chi tiết theo lô ${batchSize} beats...`,
  });

  const allBeats: VisualBeatV2[] = [];
  for (let start = 0; start < totalBeats; start += batchSize) {
    const batchResp = await fetchJsonWithRetry<{ beats: VisualBeatV2[] }>(
      '/api/v1/director/v2/beats-batch',
      {
        outline,
        start_index: start,
        batch_size: batchSize,
        gemini_api_key: opts.geminiApiKey || null,
        openai_api_key: opts.openaiApiKey || null,
        ollama_url: opts.ollamaUrl || null,
      }
    );
    allBeats.push(...(batchResp.beats || []));
    const doneCount = Math.min(totalBeats, allBeats.length);
    const pct = 18 + Math.round((doneCount / totalBeats) * 32);
    opts.onProgress?.({
      stage: 'beats_batch',
      percent: pct,
      completedBeats: doneCount,
      totalBeats,
      message: `Giai đoạn 2/3: Đã biên đạo camera & diễn xuất ${doneCount}/${totalBeats} Visual Beats...`,
    });
  }

  opts.onProgress?.({
    stage: 'validate',
    percent: 52,
    message: 'Đang kiểm duyệt Zod Schema & Semantic Validator (khóa Narrator Lip-Sync)...',
  });

  const rawStoryboard = {
    version: '2.0' as const,
    storyId: outline.storyId,
    title: outline.title,
    genre: outline.genre,
    eraLabel: outline.eraLabel,
    pacingMode: outline.pacingMode,
    sourceEngine: outline.sourceEngine,
    ttsEngineUsed: 'none',
    lockedNarratorVoice: opts.narratorVoice || outline.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
    fps: 30,
    width: 1080,
    height: 1920,
    world: outline.world,
    cast: outline.cast,
    beats: allBeats,
  };

  const parsed = StoryboardV2Schema.parse(rawStoryboard);
  const semResult = validateStoryboardSemantics(parsed);
  let storyboard = semResult.storyboard;
  const warnings = [...semResult.warnings];
  let audioMeta: Record<string, any> | null = null;
  let ttsEngineUsed = 'none';

  if (opts.synthesizeAudio !== false) {
    const audioRes = await streamV2StoryboardAudio(
      storyboard,
      opts.narratorVoice || 'vi-VN-NamMinhNeural',
      opts.onProgress
    );
    storyboard = audioRes.storyboard;
    audioMeta = audioRes.audioMeta;
    ttsEngineUsed = audioRes.ttsEngineUsed;
    if (Array.isArray(audioMeta?.warnings)) {
      warnings.push(...audioMeta.warnings);
    }
  }

  opts.onProgress?.({
    stage: 'done',
    percent: 100,
    completedBeats: storyboard.beats.length,
    totalBeats: storyboard.beats.length,
    message: `Sẵn sàng! ${storyboard.beats.length} beats (${storyboard.totalDurationSec.toFixed(1)}s) · ${storyboard.world.zones.length} zones · TTS: ${ttsEngineUsed}`,
  });

  return { storyboard, warnings, audioMeta, ttsEngineUsed };
}

/**
 * Free AI Bridge V2 Import Pipeline: accepts BOTH native V2 JSON (`world.zones` + `beats`)
 * AND legacy V1 JSON (`locations`/`shots` or `scenes`), runs backend + Zod Semantic Validator,
 * and optionally synthesizes SSE streaming audio with real 30fps RMS lip-sync envelopes.
 */
export async function importDirectorV2JsonPipeline(params: {
  rawJsonText: string;
  pacingMode?: 'fast_viral' | 'slow_dread' | 'balanced';
  synthesizeAudio?: boolean;
  narratorVoice?: string;
  onProgress?: (ev: PipelineProgressEvent) => void;
}): Promise<DirectorV2PipelineResult> {
  params.onProgress?.({
    stage: 'validate',
    percent: 20,
    message: 'Đang kiểm duyệt JSON V2/V1, làm sạch SVG & chạy Semantic Validator...',
  });

  const imp = await fetchJsonWithRetry<{ storyboard: unknown; warnings: string[] }>(
    '/api/v1/director/v2/import-json',
    {
      raw_json_text: params.rawJsonText,
      pacing_mode: params.pacingMode ?? null,
    }
  );

  const zodChecked = parseAndValidateStoryboardV2(imp.storyboard);
  let storyboard = zodChecked.storyboard;
  const warnings = [...(imp.warnings || []), ...zodChecked.warnings];
  let audioMeta: Record<string, any> | null = null;
  let ttsEngineUsed = 'none';

  if (params.synthesizeAudio !== false) {
    const audioRes = await streamV2StoryboardAudio(
      storyboard,
      params.narratorVoice || 'vi-VN-NamMinhNeural',
      params.onProgress
    );
    storyboard = audioRes.storyboard;
    audioMeta = audioRes.audioMeta;
    ttsEngineUsed = audioRes.ttsEngineUsed;
  }

  params.onProgress?.({
    stage: 'done',
    percent: 100,
    completedBeats: storyboard.beats.length,
    totalBeats: storyboard.beats.length,
    message: `Import V2 thành công! ${storyboard.beats.length} beats · ${storyboard.world.zones.length} zones · TTS: ${ttsEngineUsed}`,
  });

  return { storyboard, warnings, audioMeta, ttsEngineUsed };
}

/**
 * Generates the upgraded Free AI Bridge (0đ) prompt for Gemini / Claude / ChatGPT
 * outputting native Rick Clips Engine V2 JSON (20–32 Visual Beats, Persistent Multi-Zone World,
 * Strict Narrator Lip-Sync Lock, Articulated Actions & Prop Animations).
 */
export function buildFreeAiDirectorPromptV2(
  script: string,
  pacingMode: 'fast_viral' | 'slow_dread' | 'balanced'
): string {
  return `Bạn là Đạo diễn Hoạt hình 2.5D chuẩn kênh YouTube Rick Clips (Engine V2) cho video dọc 9:16 tiếng Việt.
Đọc kịch bản bên dưới và CHỈ TRẢ VỀ DUY NHẤT 1 KHỐI JSON V2 HỢP LỆ (không viết thêm chữ ngoài JSON):

{
  "version": "2.0",
  "title": "Tiêu đề ngắn gọn",
  "genre": "horror_folklore | explainer_traffic_city | maritime_disaster | historical_ancient | historical_modern | courtroom_legal | science_space | business_drama",
  "eraLabel": "Tên thời đại / bối cảnh tiếng Việt",
  "pacingMode": "${pacingMode}",
  "world": {
    "zones": [
      {
        "id": "zone_1",
        "name": "Tên khu vực 3D",
        "theme": "village_wooden_house | ancestral_altar | city_street | highway_traffic | car_interior | office_balcony | ocean_ship | courtroom | historical_hall | science_lab | canyon_rail | dark_forest | custom_procedural",
        "worldOffset": [0, 0, 0],
        "lightingMood": "moonlit_cold | oil_lamp_flicker | golden_daylight | night_streetlamps | overcast_dramatic | neon_sci_fi | warm_interior | ocean_moonlight",
        "skyStyle": "day_gradient | sunset_warm | night_stars | storm_overcast | horror_indigo | cosmos_nebula | interior_enclosed",
        "ambienceBed": "rain_night_heavy | eerie_house_drone | city_traffic_distant | ocean_night_waves | wind_howling | warm_hearth | courtroom_roomtone | lab_hum | forest_night_crickets",
        "props": [
          { "id": "prop_1", "kind": "wooden_door | ancestral_altar_table | oil_lamp | framed_altar_portrait | flip_counter_board | sedan_car | office_chair | grandfather_clock | ocean_liner_hull | iceberg | judge_bench | balcony_railing | custom_svg_prop", "label": "Tên đạo cụ", "localPos": [0, 0, -2.5], "rotationY": 0, "scale": 1.0, "initialValue": "001", "targetValue": "148" }
        ]
      }
    ]
  },
  "cast": [
    {
      "id": "char_1",
      "name": "Tên nhân vật",
      "role": "protagonist | mentor | supporting | antagonist",
      "entityType": "human | shadow_entity | ghost_apparition",
      "bodyBuild": "slim | average | stocky | tall",
      "skinTone": "#EBC09A",
      "hairStyle": "short | long | bun | bald | messy | braid",
      "hairColor": "#231B1E",
      "facialHair": "none | mustache | beard | stubble",
      "headgear": "none | pith_helmet | bowler_hat | crown_turban | astronaut_visor | hood | cap | glasses",
      "outfitStyle": "traditional_ao_ba_ba | casual_street | historical_tunic | modern_suit | sailor_uniform | lab_coat | armor_uniform | worker_vest | judge_robe | hooded_cloak",
      "primaryColor": "#364958",
      "secondaryColor": "#E5DCCB",
      "accentColor": "#D98A3C",
      "heldProp": "none | lantern | scroll | blueprint | tablet | sword_hilt | newspaper | flask | briefcase | bolt",
      "voiceId": "vi-VN-NamMinhNeural | vi-VN-HoaiMyNeural",
      "voicePitchShift": 0
    }
  ],
  "beats": [
    {
      "beatId": "beat_01",
      "beatIndex": 0,
      "title": "Tên nhịp hình ảnh",
      "zoneId": "zone_1",
      "durationSec": 2.1,
      "speech": {
        "mode": "narrator | dialogue",
        "speakerId": null,
        "lipSyncTargetId": null,
        "text": "1 mệnh đề ngắn 5–9 từ (1.5–2.8 giây)."
      },
      "camera": {
        "moveType": "smooth_fly_pan | whip_pan | dolly_through | tracking_follow | punch_zoom | orbit | dolly_in",
        "framing": "wide_establishing | medium_chest | closeup_face | extreme_eyes | over_shoulder | low_angle_hero | dutch_tilt | macro_prop",
        "transitionDurationSec": 0.42,
        "focusTargetId": "char_1"
      },
      "staging": [
        {
          "characterId": "char_1",
          "action": "idle | walk | drive | point | whisper | startled | work_tool | sit | clutch_lantern | look_around",
          "pose": "neutral | explaining | pointing | shocked_sweat | smug | worried | thinking | terrified_pale",
          "localPos": [-0.25, 0, 1.0],
          "lookAtTarget": "camera | left | right | prop | down | speaker",
          "attachedTo": null,
          "attachSlot": "standing | driver_seat | behind_desk | on_balcony"
        }
      ],
      "propAnimations": [
        { "propId": "prop_1", "type": "hinge_door | flip_counter | chair_slide | clock_hands | wheel_spin | gravity_shatter | oil_lamp_flicker | ship_pitch", "triggerNorm": 0.2, "durationNorm": 0.65 }
      ],
      "vfx": [
        { "kind": "slanted_rain | drifting_fog | light_dust_motes | metal_glint | vehicle_exhaust_smoke | ship_funnel_smoke | incense_smoke | sparks_burst | whip_motion_blur", "intensity": 0.8 }
      ],
      "sfx": [
        { "type": "footsteps_wood_slow | door_creak_heavy | thunder_distant | match_ignite | heartbeat_fast | horror_violin_sting | silence_drop_boom | brass_bell_triple | ship_horn_deep | ice_scrape_metal_tear | clock_tick_slow", "triggerWord": "từ khóa", "volume": 0.65, "pan": 0 }
      ]
    }
  ]
}

LUẬT CỨNG BẮT BUỘC (ENGINE V2 — RICK CLIPS STANDARD):
1. KHÔNG GIỚI HẠN 13 CẢNH: Chia kịch bản thành **20–32 Visual Beats** (mỗi beat 1.5–2.8 giây, đúng 1 mệnh đề 5–9 từ).
2. KHÓA LIP-SYNC TUYỆT ĐỐI:
   - Mọi đoạn dẫn chuyện ngôi thứ 3 PHẢI ghi \`"mode": "narrator", "speakerId": null, "lipSyncTargetId": null\` (nhân vật KHÉP MIỆNG 100%, chỉ diễn bằng mắt, chân mày, hành động!).
   - CHỈ lời thoại trực tiếp nhân vật mới ghi \`"mode": "dialogue"\` với \`speakerId\` và \`lipSyncTargetId\` trỏ đúng ID nhân vật nói.
3. THẾ GIỚI 3D LIÊN HOÀN (\`world.zones[]\`): Đặt 2–4 khu vực ở tọa độ \`worldOffset\` khác nhau (vd \`[0,0,0]\`, \`[0,0,-14]\`, \`[20,0,-6]\`) và liên kết các beat bằng \`smooth_fly_pan\`, \`dolly_through\` (xuyên cửa/kính xe), \`whip_pan\`, \`tracking_follow\`.
4. CẤM LỆCH TÔNG TRUYỆN: Truyện ma dân gian / cổ trang TUYỆT ĐỐI KHÔNG dùng \`modern_suit\`, \`office_balcony\`, hay \`furious_purple_steam\`.

KỊCH BẢN ĐẦU VÀO:
"""
${script.trim()}
"""`;
}
