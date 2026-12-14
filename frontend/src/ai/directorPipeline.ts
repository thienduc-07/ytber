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
  personaId?: string;
  bgmPack?: string;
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
  onProgress?: (ev: PipelineProgressEvent) => void,
  personaId?: string,
  bgmPack?: string
): Promise<{ storyboard: StoryboardV2; audioMeta: Record<string, any>; ttsEngineUsed: string }> {
  const resp = await fetch('/api/v1/director/v2/audio/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({
      storyboard,
      narrator_voice: narratorVoice,
      persona_id: personaId || null,
      bgm_pack: bgmPack || storyboard.bgmPack || 'auto_story',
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
    version: '4.0' as const,
    storyId: outline.storyId,
    title: outline.title,
    genre: outline.genre,
    eraLabel: outline.eraLabel,
    pacingMode: outline.pacingMode,
    bgmPack: (opts.bgmPack as any) || 'auto_story',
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
      opts.onProgress,
      opts.personaId,
      opts.bgmPack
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
  personaId?: string;
  bgmPack?: string;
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
      params.onProgress,
      params.personaId,
      params.bgmPack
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
 * Generates the Universal Engine V4 (0đ Free AI Bridge) Prompt for Gemini / Claude / ChatGPT:
 * includes Active Zone Isolation, bright daylight shells, Expressive Rig V4 historical headgears
 * (`conical_soldier_hat`, `mandarin_hat`, `conical_leaf_hat`, `royal_crown`), Multi-Mood BGM
 * (`bgmMood`, `energy`), non-sticky `faceEffect`, and zero duplicate callout_bubble text rules!
 */
export function buildFreeAiDirectorPromptV4(
  script: string,
  pacingMode: 'fast_viral' | 'slow_dread' | 'balanced',
  bgmPack: string = 'auto_story'
): string {
  return `Bạn là Đạo diễn Hoạt hình 2.5D chuẩn kênh YouTube Shorts viral (Universal Engine V4) cho video dọc 9:16 tiếng Việt.
Đọc kịch bản bên dưới và CHỈ TRẢ VỀ DUY NHẤT 1 KHỐI JSON HỢP LỆ (tương thích V4/V3/V2, không viết thêm chữ ngoài JSON):

{
  "version": "4.0",
  "title": "Tiêu đề ngắn gọn",
  "genre": "everyday_comedy | historical_ancient | explainer_traffic_city | horror_folklore | medical_drama | culinary_life | courtroom_legal | science_space | business_drama | universal_diorama",
  "eraLabel": "Tên bối cảnh / chủ đề tiếng Việt",
  "pacingMode": "${pacingMode}",
  "bgmPack": "${bgmPack}",
  "world": {
    "zones": [
      {
        "id": "zone_1",
        "name": "Tên khu vực 3D",
        "theme": "universal_diorama | village_wooden_house | ancestral_altar | city_street | highway_traffic | car_interior | office_balcony | ocean_ship | courtroom | historical_hall | science_lab | canyon_rail | dark_forest",
        "shellType": "enclosed_room | outdoor_urban | outdoor_nature | vehicle_interior | open_water | stage_minimal",
        "palette": { "wall": "#F2E5CE", "floor": "#B88A5C", "trim": "#6A432B", "accent": "#E6953A" },
        "worldOffset": [0, 0, 0],
        "lightingMood": "golden_daylight | warm_interior | oil_lamp_flicker | moonlit_cold | night_streetlamps | overcast_dramatic | neon_sci_fi | ocean_moonlight",
        "skyStyle": "day_gradient | interior_enclosed | sunset_warm | night_stars | storm_overcast | horror_indigo | cosmos_nebula",
        "ambienceBed": "warm_hearth | eerie_house_drone | city_traffic_distant | rain_night_heavy | lab_hum | courtroom_roomtone | forest_night_crickets",
        "props": [
          {
            "id": "prop_custom_1",
            "kind": "tên_đạo_cụ_bất_kỳ (vd: village_gate, palace_throne, frying_pan, mirror_station, stethoscope...)",
            "label": "Tên hiển thị tiếng Việt",
            "localPos": [0, 0.0, -2.2],
            "rotationY": 0,
            "scale": 1.0,
            "width": 1.5,
            "height": 1.5,
            "layerDepth": "back | mid | front",
            "billboard": true,
            "visible": true,
            "svgMarkup": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>",
            "svgStates": {
              "state_before": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>",
              "state_after": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>"
            },
            "currentState": "state_before"
          }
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
      "skinTone": "#E8BA94",
      "hairStyle": "short | long | bun | bald | messy | braid | custom_svg",
      "hairColor": "#231B1E",
      "facialHair": "none | mustache | beard | stubble",
      "headgear": "none | conical_soldier_hat | mandarin_hat | conical_leaf_hat | royal_crown | glasses | cap | hood | pith_helmet | bowler_hat | crown_turban | astronaut_visor",
      "outfitStyle": "casual_street | traditional_ao_ba_ba | historical_tunic | modern_suit | lab_coat | worker_vest | sailor_uniform | armor_uniform | judge_robe | hooded_cloak",
      "primaryColor": "#364958",
      "secondaryColor": "#DFD6C5",
      "accentColor": "#D98A3C",
      "heldProp": "none",
      "heldPropSvg": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>",
      "heldPropLabel": "Tên vật cầm tay",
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
      "durationSec": 2.2,
      "bgmMood": "explainer_bright | reflective_piano | comedy_playful | drama_tension | horror_ambient",
      "energy": "normal | excited | reflective",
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
        "focusTargetId": "char_1 (HOẶC char_2 HOẶC prop_id cụ thể!)"
      },
      "staging": [
        {
          "characterId": "char_1",
          "action": "idle | walk | drive | point | whisper | startled | work_tool | sit | clutch_lantern | look_around",
          "pose": "neutral | explaining | happy | proud | smug | worried | angry | shocked_sweat | thinking | celebrating | terrified_pale",
          "localPos": [-0.35, 0, 1.0],
          "lookAtTarget": "camera | left | right | prop | down | speaker",
          "attachedTo": null,
          "attachSlot": "standing | sitting_chair | driver_seat | behind_desk | on_balcony",
          "heldPropSvg": null,
          "appearanceOverride": {
            "hairStyle": "custom_svg",
            "customHairSvg": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>",
            "headgear": "mandarin_hat",
            "customAccessorySvg": null,
            "outfitTint": "#364958",
            "heldPropSvg": null,
            "faceEffect": "none | sweat_drop | tear_drop | pale_shock | angry_vein | blush | dizzy_stars | smudge_dirt"
          }
        }
      ],
      "propAnimations": [
        {
          "propId": "prop_custom_1",
          "type": "swap_state | swing_use | shake_vibrate | pop_in | fade_out | detach_fall | move_to | scale_pulse | hinge_door | wheel_spin | chair_slide | clock_hands | oil_lamp_flicker",
          "targetState": "state_after",
          "targetPos": [0, 1.2, -1.8],
          "triggerNorm": 0.2,
          "durationNorm": 0.65,
          "intensity": 1.0
        }
      ],
      "customParticles": [
        {
          "kind": "strand | shard | droplet | smoke_puff | spark | paper_note | leaf | heart | star | custom_svg",
          "svgMarkup": null,
          "color": "#1E1A1D",
          "motion": "fall_gravity | burst_out | float_up | swirl",
          "originTargetId": "char_1",
          "count": 16,
          "intensity": 0.85
        }
      ],
      "actionOverlays": [
        {
          "kind": "comic_text",
          "text": "RẦM!",
          "style": "impact_burst | tremble | slide_pop | whisper_float",
          "color": "#FFD166",
          "strokeColor": "#111111",
          "anchorTargetId": "char_1",
          "offsetNorm": [0.18, -0.15],
          "triggerNorm": 0.22,
          "durationNorm": 0.58
        },
        {
          "kind": "callout_bubble",
          "title": "Chi tiết cận cảnh!",
          "svgMarkup": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 128 128'>...</svg>",
          "anchorTargetId": "char_1",
          "position": "top_right | top_left | center_top",
          "motion": "pop_zoom | shake_impact",
          "triggerNorm": 0.15,
          "durationNorm": 0.75
        }
      ],
      "vfx": [
        { "kind": "light_dust_motes | slanted_rain | drifting_fog | incense_smoke | sparks_burst | whip_motion_blur", "intensity": 0.5 }
      ],
      "sfx": [
        { "type": "pop_soft | whoosh_clean | wood_impact | stamp_thud | chime_bright | crowd_murmur | footsteps_wood_slow | door_creak_heavy | clock_tick_slow", "triggerWord": "từ khóa", "volume": 0.55, "pan": 0 }
      ]
    }
  ]
}

LUẬT CỨNG BẮT BUỘC (UNIVERSAL ENGINE V4 — CHUẨN SHORTS THƯƠNG MẠI):
1. KHÔNG GIỚI HẠN 13 CẢNH: Chia kịch bản thành **20–32 Visual Beats** (mỗi beat 1.5–2.8s).
2. BỐI CẢNH SÁNG SỦA & ĐÚNG SHELLTYPE:
   - Cảnh ngoài trời đồng quê/chợ ban ngày: dùng \`"shellType": "outdoor_nature"\`, \`"lightingMood": "golden_daylight"\`, \`"skyStyle": "day_gradient"\` (trời xanh thoáng đãng, không khung nhà tối).
   - Cảnh phố ban ngày: \`"shellType": "outdoor_urban"\`, \`"lightingMood": "golden_daylight"\`, \`"skyStyle": "day_gradient"\`.
   - Cảnh trong nhà/phủ quan/cung điện: \`"shellType": "enclosed_room"\`, \`"skyStyle": "interior_enclosed"\`, \`palette\` màu sáng ấm rõ nét (tuyệt đối không nền đen trời sao).
3. TẠO HÌNH & MŨ LỊCH SỬ + NON-STICKY FACE EFFECT:
   - Với truyện cổ trang/lịch sử VN, dùng đúng \`headgear\`: \`conical_soldier_hat\` (nón chóp lính), \`mandarin_hat\` (mũ cánh chuồn), \`conical_leaf_hat\` (nón lá), \`royal_crown\` (mũ miện).
   - Thay đổi vật lý (\`hairStyle\`, \`customHairSvg\`, \`outfitStyle\`, \`outfitTint\`, \`headgear\`) tự kế thừa sang các beat sau; còn \`faceEffect\` (\`sweat_drop\`, \`tear_drop\`, \`angry_vein\`, \`pale_shock\`) & \`heldPropSvg\` theo beat chỉ hiện ở beat đó rồi tự reset — hãy khai báo đúng beat cần biểu cảm!
   - Dùng đa dạng \`pose\`: \`happy\`, \`proud\`, \`smug\`, \`worried\`, \`angry\`, \`shocked_sweat\`, \`explaining\` để biểu cảm mắt/miệng sinh động.
4. KHÔNG LẶP CHỮ TRÊN \`callout_bubble\` & KHÔNG LẠM DỤNG \`flip_counter_board\`:
   - Nếu \`callout_bubble.svgMarkup\` ĐÃ vẽ sẵn thẻ \`<text>\` chứa chữ rồi thì KHÔNG điền trùng \`title\` (để \`title: null\` hoặc chỉ vẽ hình trong SVG rồi đặt chữ vào \`title\`).
   - CHỈ dùng \`flip_counter_board\` khi kịch bản có số liệu thực (năm, tiền, tỉ số, số lượng).
5. NHẠC NỀN ĐA HỒI (\`bgmMood\`) & KHÓA LIP-SYNC:
   - 75–80% đầu dùng \`bgmMood: "explainer_bright"\` (hoặc \`"comedy_playful"\`), 20% cuối đoạn kết/bài học chuyển sang \`bgmMood: "reflective_piano"\` kèm \`energy: "reflective"\` (hệ thống tự crossfade 1.2s mượt mà!).
   - Với kịch bản không phải kinh dị, dùng SFX sạch (\`pop_soft\`, \`whoosh_clean\`, \`wood_impact\`, \`stamp_thud\`, \`chime_bright\`, \`crowd_murmur\`), KHÔNG dùng \`horror_violin_sting\`.
   - Mọi đoạn dẫn chuyện ngôi thứ 3 BẮT BUỘC \`"mode": "narrator", "speakerId": null, "lipSyncTargetId": null\` (khóa cứng miệng khép 100%).

KỊCH BẢN ĐẦU VÀO:
"""
${script.trim()}
"""`;
}

/** Backward-compatible aliases pointing to Universal Engine V4 Director Prompt. */
export const buildFreeAiDirectorPromptV3 = buildFreeAiDirectorPromptV4;
export const buildFreeAiDirectorPromptV2 = buildFreeAiDirectorPromptV4;
