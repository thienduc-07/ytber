import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Header } from '../components/layout/Header';
import { Story25DEngine, type StoryRenderProgress } from '../engine25d/Story25DEngine';
import { renderCharacterPortraitDataURL } from '../engine25d/cutoutCharacter';
import type { FramingPreset, PacingMode, ShotType, Story25DManifest } from '../engine25d/types25d';
import {
  Sparkles,
  RefreshCw,
  Film,
  Play,
  Pause,
  Sliders,
  Download,
  Cpu,
  Users,
  Layers,
  Copy,
  Check,
  FileJson,
  Upload,
  Image as ImageIcon,
  Zap,
  AlertTriangle,
  Volume2,
  Subtitles,
  MessageSquareQuote,
} from 'lucide-react';

export const SCRIPT_PRESETS: Array<{
  id: string;
  label: string;
  badge: string;
  defaultPacing: PacingMode;
  script: string;
}> = [
  {
    id: 'horror_dialogue_vn',
    label: 'Đôi Mắt Sau Tấm Ảnh Thờ (Narrator + Dialogue)',
    badge: 'Ricks 2.0 · Dialogue',
    defaultPacing: 'slow_dread',
    script: `Đêm mưa bão năm ấy, Minh bước vào gian nhà gỗ cũ kỹ cuối làng để thu dọn di vật, tiếng mưa gõ lộp độp ngoài hiên.
Trong ánh đèn dầu chập chờn trước bàn thờ cổ, Minh khẽ nhíu mày nhìn tấm ảnh thờ phủ bụi trên vách gỗ.
Bà Lão hàng xóm bước tới sau lưng, giọng khàn đặc thì thầm: "Đừng bao giờ nhìn vào đôi mắt sau tấm ảnh thờ sau nửa đêm!"
Minh quay sang, nén nỗi sợ hãi mà hỏi lại: "Bà ơi, rốt cuộc chuyện gì đã xảy ra trong căn phòng này vậy?"
Bỗng tiếng cánh cửa gỗ sau lưng kẹt mở chậm rãi, hơi lạnh ùa vào làm ngọn đèn dầu chao đảo dữ dội.
Bà Lão tái mặt, run rẩy nói nhỏ: "Chạy ngay đi Minh, nó vừa chớp mắt nhìn cậu rồi!"`,
  },
  {
    id: 'horror_vn',
    label: 'Kinh dị / Truyện Ma Việt Nam',
    badge: 'Slow Dread',
    defaultPacing: 'slow_dread',
    script: `Đêm khuya mưa rơi tí tách bên ngôi nhà hoang cuối làng, không một bóng người qua lại.
Lá bùa vàng vẽ chữ đỏ dán trên cánh cửa gỗ mục bỗng rung lên bần bật giữa luồng gió lạnh buốt.
Minh tái mặt soi đèn pin vào tấm gương nứt phủ đầy bụi, nhưng hình phản chiếu lại không hề cử động theo cậu!
Bỗng từ trong màn sương đen đặc phía sau tấm gương, một bóng đen mắt đỏ rực từ từ bước ra.
Đừng bao giờ quay đầu lại khi nghe tiếng gọi tên mình vang lên trong ngôi nhà bỏ hoang lúc nửa đêm.`,
  },
  {
    id: 'historical_vn',
    label: 'Lịch sử Việt Nam / Cổ trang',
    badge: 'Đại Việt 1077',
    defaultPacing: 'fast_viral',
    script: `Năm 1077, ba mươi vạn quân Tống ào ạt áp sát bờ bắc sông Như Nguyệt với tham vọng nuốt trọn Đại Việt.
Thái úy Lý Thường Kiệt bình tĩnh đứng trên lầu son, trải rộng tấm bản đồ phòng tuyến dài trăm dặm.
Sứ giả triều Tống nổi điên gào thét, đe dọa san phẳng kinh thành Thăng Long nếu không đầu hàng ngay lập tức.
Quân sư Đại Việt lo lắng nhìn dòng nước xiết, bởi lương thảo quân địch vẫn còn chất đầy bên kia bờ sông.
Lý Thường Kiệt chỉ mỉm cười, chỉ tay vào hàng nghìn cọc tre vót nhọn và chiến thuyền giấu kín sau rặng lau sậy.
Giữa đêm sương mù mịt, từ trong ngôi đền cổ bên sông bỗng vang lên bài thơ thần Nam Quốc Sơn Hà hào hùng!
Quân Tống kinh hoàng rúng động, tưởng trời đất đang giáng cơn thịnh nộ xuống đại doanh của chúng.
Ngay khoảnh khắc địch rối loạn, Thái úy Lý Thường Kiệt vung kiếm phát lệnh tổng phản công vượt sông trong đêm!
Ngọn lửa chiến thắng bùng cháy rực trời, đánh tan mộng xâm lược và khắc ghi trang sử vàng chói lọi của dân tộc.`,
  },
  {
    id: 'science_space',
    label: 'Khoa học / Vũ trụ',
    badge: 'Vật lý Lỗ đen',
    defaultPacing: 'fast_viral',
    script: `Điều gì thực sự xảy ra nếu phi hành gia vô tình trôi qua chân trời sự kiện của một lỗ đen siêu khối lượng?
Tiến sĩ Thiên văn Minh bước vào phòng thí nghiệm không gian, bật màn hình mô phỏng trường hấp dẫn cực đại.
Phi hành gia trưởng Lan kiểm tra mũ kính không gian, nhìn thấy hành tinh khí khổng lồ đang bị xé toạc ngoài cửa kính!
Giám đốc trạm vũ trụ nổi điên gào thét qua bộ đàm, yêu cầu tắt ngay lò phản ứng trước khi cả con tàu bị hút vào.
Tại ranh giới tử thần này, trọng lực mạnh đến mức ngay cả tia sáng cũng không thể nào thoát ra ngoài.
Theo thuyết tương đối rộng, thời gian của người rơi vào lỗ đen chậm lại một cách kinh hoàng so với Trái Đất!
Chỉ một giờ lơ lửng gần hố đen có thể tương đương với hàng chục năm trôi qua trên hành tinh xanh của chúng ta.
Tiến sĩ Minh chỉ tay vào lõi tinh thể năng lượng lượng tử, phát hiện xung sóng hấp dẫn giúp tàu đổi hướng kịp thời!
Động cơ đẩy bùng sáng rực rỡ giữa tinh vân xanh tím, đưa cả phi hành đoàn thoát hiểm trong sự vỡ òa ngoạn mục.`,
  },
  {
    id: 'business_drama',
    label: 'Drama Kinh doanh / Đời thường',
    badge: 'Thương trường',
    defaultPacing: 'fast_viral',
    script: `Chỉ còn đúng mười phút trước giờ ký hợp đồng sáp nhập tỷ đô, cả phòng họp tập đoàn bỗng chết lặng!
Chủ tịch tập đoàn nổi điên đập bàn quát tháo khi tờ thời báo tài chính bất ngờ tung tin công ty sắp phá sản.
Nhà sáng lập trẻ bình tĩnh bước tới, đặt chiếc cặp da cũ lên bàn gỗ và nhìn thẳng vào mắt hội đồng quản trị.
Chuyên gia tài chính lo lắng lật từng trang hồ sơ mật, phát hiện khoản nợ khổng lồ đã bị ai đó giấu kín suốt ba năm.
Hóa ra chính vị chủ tịch đã âm thầm bán cổ phiếu trước khi công bố báo cáo lỗ để bỏ túi hàng trăm tỷ đồng!
Nhà sáng lập trẻ mỉm cười đầy ẩn ý, chỉ tay vào chữ ký điện tử đã được kiểm toán độc lập xác thực từ tối qua.
Toàn bộ phòng họp sững sờ khi màn hình lớn chiếu công khai bằng chứng giao dịch nội gián không thể chối cãi.
Bản hợp đồng tỷ đô lập tức được ký lại dưới quyền điều hành mới, cứu sống hàng nghìn nhân viên khỏi cơn khủng hoảng.
Thương trường không chỉ là cuộc đua tiền bạc, mà là bản lĩnh đứng vững trước sóng gió bằng sự minh bạch.`,
  },
];

function getShotBadgeStyle(shotType?: ShotType): { label: string; className: string } {
  switch (shotType) {
    case 'establishing_wide':
      return {
        label: 'WIDE',
        className: 'bg-[#193b52]/90 text-[#8ce4ff] border border-[#3aa8d8]/60',
      };
    case 'macro_insert':
      return {
        label: 'MACRO',
        className: 'bg-[#4d264f]/90 text-[#ffb5f4] border border-[#cc5ec7]/60',
      };
    case 'action_sequence':
      return {
        label: 'ACTION',
        className: 'bg-[#5c2618]/90 text-[#ffb878] border border-[#f2783d]/70',
      };
    case 'character_beat':
    default:
      return {
        label: 'CHARACTER',
        className: 'bg-[#2a2448]/90 text-[#d9cff7] border border-[#6a5ca8]/60',
      };
  }
}

function getFramingBadgeStyle(framing?: FramingPreset, shotType?: ShotType): { label: string; className: string } {
  if (framing) {
    switch (framing) {
      case 'wide_establishing':
        return { label: 'WIDE', className: 'bg-[#193b52]/90 text-[#8ce4ff] border border-[#3aa8d8]/60' };
      case 'medium_chest':
        return { label: 'CHEST', className: 'bg-[#2a2448]/90 text-[#d9cff7] border border-[#6a5ca8]/60' };
      case 'closeup_face':
        return { label: 'CLOSEUP', className: 'bg-[#4b234d]/90 text-[#ffb5f4] border border-[#cc5ec7]/60' };
      case 'extreme_eyes':
        return { label: 'EYES', className: 'bg-[#5c162b]/90 text-[#ff9bb5] border border-[#e64572]/70' };
      case 'over_shoulder':
        return { label: 'OTS', className: 'bg-[#1b3d3b]/90 text-[#8cffea] border border-[#35b8a4]/60' };
      case 'low_angle_hero':
        return { label: 'LOW', className: 'bg-[#4f3415]/90 text-[#ffd58a] border border-[#e89d3c]/70' };
      case 'dutch_tilt':
        return { label: 'DUTCH', className: 'bg-[#5c2618]/90 text-[#ffb878] border border-[#f2783d]/70' };
      case 'macro_prop':
        return { label: 'MACRO', className: 'bg-[#3d2057]/90 text-[#dcb8ff] border border-[#9a5ce6]/60' };
    }
  }
  return getShotBadgeStyle(shotType);
}

function buildLocationArtPrompt(loc: NonNullable<Story25DManifest['locations']>[number], manifest: Story25DManifest): string {
  const paletteDesc: Record<string, string> = {
    historical_warm: 'warm golden amber key light, rich indigo-violet shadows, painterly historical atmosphere',
    mystery_noir: 'moody midnight blue moonlight, warm amber practical lamps, rain-slicked surfaces, deep teal shadows',
    science_vibrant: 'vibrant cyan-magenta atmospheric glow, deep cosmic indigo shadows, crisp painted technical details',
    horror_eerie: 'deep midnight indigo-teal shadows, warm flickering oil-lamp amber pools, eerie cold moonlight rim, atmospheric mist',
    drama_golden: 'cinematic sunset golden hour key light, soft slate-violet shadows, rich painterly textures',
  };
  const lighting = paletteDesc[loc.worldSpec.stylePalette] || paletteDesc.drama_golden;
  return `Vertical 9:16 (1080x1920) hand-painted 2.5D animated film background illustration in the exact style of @RicksClips3000 / Arcane-meets-graphic-novel:
Scene Location: "${loc.name}" (${manifest.eraLabel || manifest.title}).
Setting details: terrain=${loc.worldSpec.terrain}, backdrop=${loc.worldSpec.backdrop}, mood=${loc.worldSpec.moodSummary || manifest.title}.
Art direction: Bold expressive painterly brushwork, subtle dark ink contour accents (#1A1614), ${lighting}. NEVER pure #000000 black voids, NEVER neon glowing orbs, ZERO characters, ZERO text or watermarks, clear open midground stage for 2D cartoon cutout characters to stand naturally.`;
}

function buildFreeAiDirectorPrompt(script: string, pacingMode: PacingMode): string {
  return `Bạn là Đạo diễn Điện ảnh Hoạt hình 2.5D phong cách @RicksClips3000 (Phase F Ricks Clips 2.0 — High-Density Multi-Camera) cho YouTube Shorts tiếng Việt (9:16, 1080x1920).
Hãy đọc kịch bản tiếng Việt bên dưới và CHỈ TRẢ VỀ DUY NHẤT 1 KHỐI JSON HỢP LỆ (không kèm lời giải thích ngoài JSON) theo đúng kiến trúc \`locations[]\` + \`shots[]\` + \`microBeats[]\` sau:

{
  "title": "Tiêu đề ngắn gọn",
  "genre": "horror_folklore | historical_ancient | historical_modern | science_space | mystery_noir | business_drama | custom_topic",
  "eraLabel": "Tên bối cảnh / thời đại tiếng Việt",
  "stylePalette": "historical_warm | mystery_noir | science_vibrant | horror_eerie | drama_golden",
  "pacingMode": "${pacingMode}",
  "cast": [
    {
      "id": "char_1",
      "name": "Tên nhân vật",
      "role": "protagonist | antagonist | mentor",
      "entityType": "human | shadow_entity | ghost_apparition",
      "bodyBuild": "slim | average | stocky | tall",
      "skinTone": "#F2C29B",
      "hairStyle": "short | long | bun | bald | messy | braid",
      "hairColor": "#231B1E",
      "facialHair": "none | mustache | beard | stubble",
      "headgear": "none | pith_helmet | bowler_hat | crown_turban | astronaut_visor | hood | cap | glasses",
      "outfitStyle": "modern_suit | historical_tunic | lab_coat | casual_street | armor_uniform | worker_vest",
      "primaryColor": "#2B3D46",
      "secondaryColor": "#D6CEBA",
      "accentColor": "#E68A3E",
      "heldProp": "none | scroll | blueprint | tablet | lantern | sword_hilt | newspaper | flask | briefcase | bolt",
      "rimLightColor": "#FFB454"
    }
  ],
  "locations": [
    {
      "id": "loc_1",
      "name": "Tên bối cảnh 3D tái sử dụng (tạo 3–5 locations giàu chi tiết cho toàn bộ phim)",
      "terrain": "cobblestone_street | wooden_hall | canyon_earth | marble_palace | sci_fi_deck | grass_hill | open_ocean | harbor_dock",
      "backdrop": "historical_pavilion | city_buildings | canyon_cliffs | laboratory_shelves | dark_forest | corporate_interior | cosmic_horizon | open_sea_horizon",
      "dioramaMode": "auto | colonial_mansion | enclosed_corridor | enclosed_moonlight_room | none",
      "foregroundFrameStyle": "none | doorframe | curtain | pillar",
      "ambienceBed": "ocean_night_waves | harbor_distant | wind_howling | rain_night_heavy | rain_on_window | eerie_house_drone | wind_canyon | city_traffic_distant | city_night | courtroom_roomtone | lab_hum | warm_hearth | forest_night_crickets",
      "custom3DBlocks": [],
      "customSvgSceneryLayers": []
    }
  ],
  "shots": [
    {
      "title": "Shot 1",
      "locationId": "loc_1",
      "shotType": "establishing_wide | macro_insert | action_sequence | character_beat",
      "framingPreset": "wide_establishing | medium_chest | closeup_face | extreme_eyes | over_shoulder | low_angle_hero | dutch_tilt | macro_prop",
      "continuity": "fresh | continue_from_prev",
      "narrationText": "Nhịp ngắn 6–11 từ (1.8–3.2 giây, tối đa mềm 3.5 giây/shot!).",
      "speechSegments": [
        { "kind": "narrator", "speakerCharacterId": null, "text": "Lời người dẫn chuyện ngôi thứ 3 (nhân vật GIỮ MIỆNG KHÉP KÍN 100%, diễn bằng mắt & chân mày!)." },
        { "kind": "dialogue", "speakerCharacterId": "char_1", "text": "Lời thoại trực tiếp trong ngoặc kép — CHỈ char_1 mấp máy môi nói!", "voicePitchShift": 0.0 }
      ],
      "cameraMove": "glide_past_foreground | orbit | depth_reveal | dolly_in | crane_down",
      "featuredCharacterId": "char_1 (hoặc null cho wide_establishing / macro_prop)",
      "secondaryCharacterId": "char_2 hoặc null",
      "actingCues": [
        { "characterId": "char_1", "pose": "neutral | explaining | pointing | shocked_sweat | furious_purple_steam | smug | worried | thinking | celebrating | terrified_pale", "gazeTarget": "camera | left | right | prop | down", "triggerSec": 0.0, "leadFrames": 2 }
      ],
      "microBeats": [
        { "triggerAt": 0.35, "action": "camera_punch | pose_snap | light_flicker | gaze_shift | callout_pop", "gazeTarget": "camera", "calloutText": "CHỚP MẮT!", "intensity": 1.1 }
      ],
      "actionActors": [
        { "id": "actor_1", "prefab": "ocean_liner | iceberg_mass | steam_train | buckling_rail_track | wooden_door_frame | sailing_ship | retro_car | rocket_craft | animated_clock_dial | custom_svg_actor", "startPos": [0,0,-4], "endPos": [0,0,0], "scale": 1.0, "eventType": "none | impact_jolt | derail_tilt | buckle_bend | hinge_open | float_glide | scale_pop", "eventAt": 0.55 }
      ],
      "particles": [],
      "ambienceBed": "ocean_night_waves",
      "musicMood": "horror_dread | mystery_tension | historical_epic | science_wonder | drama_cinematic | none",
      "sfxCues": [
        { "type": "brass_bell_triple | ship_horn_deep | ship_hull_creak | ice_scrape_metal_tear | telegraph_lever_clank | padlock_rattle | key_clink_metal | footsteps_wood_slow | door_creak_heavy | thunder_distant | match_ignite | clock_chime_midnight | whisper_eerie | heartbeat_fast | horror_violin_sting | silence_drop_boom | breath_gasp_fear", "triggerWord": "từ khóa trong lời thoại", "offsetSec": 0.0, "volume": 0.65, "pan": 0.0 }
      ]
    }
  ]
}

QUY TẮC BẮT BUỘC (PHASE F — @RICKSCLIPS3000 RICKS CLIPS 2.0):
1. MẬT ĐỘ CẮT CẢNH NHANH (20–32 SHOTS / 60 GIÂY, TRUNG BÌNH 1.8–3.0s/SHOT, TỐI ĐA MỀM 3.5s):
   - Câu dài PHẢI tách qua 2–3 shot liên tiếp đổi góc máy tương phản (\`wide_establishing\` -> \`medium_chest\` -> \`macro_prop\` -> \`closeup_face\` -> \`over_shoulder\` -> \`extreme_eyes\` / \`dutch_tilt\`).
   - KHÔNG lặp cùng một \`framingPreset\` ở 2 shot kề nhau!
2. CHUẨN VẬT LÝ & ĐỒ HỌA (ZERO ARTIFACTS):
   - Cảnh biển khơi / Titanic PHẢI dùng \`terrain: "open_ocean"\` + \`backdrop: "open_sea_horizon"\` + \`ocean_liner\` + \`iceberg_mass\` (TUYỆT ĐỐI KHÔNG dùng \`sailing_ship\` hay \`water_dock\` cho tàu biển lớn!).
   - CẤM đặt khối \`material: "glow"\` dạng cầu/phẳng lơ lửng che vật thể; CẤM dùng \`ghost_wisps\` ngoài cảnh ma quái.
3. TÁI SỬ DỤNG 3–5 \`locations[]\` GIÀU CHI TIẾT: Nhóm 3–6 shot liên tiếp chung \`locationId\` để giữ phòng 3D mượt mà, tận dụng \`foregroundFrameStyle\` (\`doorframe\` / \`curtain\` / \`pillar\`).
4. TÁCH BẠCH NGƯỜI KỂ CHUYỆN vs ĐỐI THOẠI (\`speechSegments\`): \`kind: "narrator"\` (miệng KHÉP KÍN 100%, diễn bằng mắt/chân mày) vs \`kind: "dialogue"\` (CHỈ \`speakerCharacterId\` mấp máy môi, người nghe khép miệng).
5. ÂM THANH FOLEY THỰC TẾ ĐÚNG NGỮ CẢNH: \`ambienceBed\` nhất quán theo \`locationId\` + 1–3 \`sfxCues\` gắn \`triggerWord\` (tàu biển dùng \`brass_bell_triple\`/\`ship_horn_deep\`/\`ice_scrape_metal_tear\`, KHÔNG dùng \`train_chug\`). Mọi \`<svg>\` dùng nét mực \`#1A1614\`, cấm \`<script>\` hoặc link ngoài.

KỊCH BẢN TIẾNG VIỆT ĐẦU VÀO:
"""
${script.trim()}
"""`;
}

declare global {
  interface Window {
    __STORY_25D_HARNESS__?: {
      loadManifest: (manifest: Story25DManifest) => Promise<{ thumbnails: number; castCount: number }>;
      renderFrameToPng: (frameIndex: number) => string;
      exportMp4ToUrl: (uploadUrl: string) => Promise<{
        ok: boolean;
        size: number;
        totalFrames: number;
        durationSec: number;
        codecUsed: string;
        renderSeconds: number;
        peakMemoryMb: number;
      }>;
    };
  }
}

export const StoryStudio25DPage: React.FC = () => {
  const [scriptText, setScriptText] = useState<string>(SCRIPT_PRESETS[0].script);
  const [pacingMode, setPacingMode] = useState<PacingMode>('slow_dread');
  const [synthesizeAudio, setSynthesizeAudio] = useState<boolean>(true);
  const [showCaptions, setShowCaptions] = useState<boolean>(true);
  const [activeTab, setActiveTab] = useState<'auto' | 'free_bridge'>('auto');

  // Optional direct API keys
  const [showLlmConfig, setShowLlmConfig] = useState<boolean>(false);
  const [geminiKey, setGeminiKey] = useState<string>('');
  const [openaiKey, setOpenaiKey] = useState<string>('');
  const [ollamaUrl, setOllamaUrl] = useState<string>('');

  // Free AI Bridge (0đ — Copy Prompt -> Paste JSON)
  const [pastedJson, setPastedJson] = useState<string>('');
  const [copiedPrompt, setCopiedPrompt] = useState<boolean>(false);
  const [copiedLocationId, setCopiedLocationId] = useState<string | null>(null);
  const [importWarnings, setImportWarnings] = useState<string[]>([]);

  const [manifest, setManifest] = useState<Story25DManifest | null>(null);
  const [ttsEngineUsed, setTtsEngineUsed] = useState<string>('none');
  const [audioMetaSummary, setAudioMetaSummary] = useState<{
    lockedVoice?: string;
    narratorSegments?: number;
    dialogueSegments?: number;
    sfxEvents?: number;
    integratedLufs?: number;
    truePeakDbtp?: number;
  } | null>(null);
  const [thumbnails, setThumbnails] = useState<Record<number, string>>({});
  const [thumbModes, setThumbModes] = useState<Record<number, 'start' | 'peak'>>({});
  const [selectedSceneIdx, setSelectedSceneIdx] = useState<number>(0);

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [regenLoadingIdx, setRegenLoadingIdx] = useState<number | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>(
    'Chọn kịch bản mẫu (bao gồm Truyện Ma slow_dread) hoặc dùng Free AI Bridge (0đ) để nhập JSON từ Gemini/Claude/ChatGPT.'
  );

  // Track uploaded custom PNG ObjectURLs for clean revocation (M3 8GB RAM discipline)
  const uploadedPngUrlsRef = useRef<string[]>([]);

  // Live preview & MP4 export state
  const previewCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const engineRef = useRef<Story25DEngine | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);

  const [previewFrame, setPreviewFrame] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [exportProgress, setExportProgress] = useState<StoryRenderProgress | null>(null);
  const [lastExportInfo, setLastExportInfo] = useState<string>('');

  const latestManifestRef = useRef<Story25DManifest | null>(null);
  useEffect(() => {
    latestManifestRef.current = manifest;
  }, [manifest]);

  const castPortraits = useMemo(() => {
    if (!manifest) return {};
    const out: Record<string, string> = {};
    for (const c of manifest.cast) {
      out[c.id] = renderCharacterPortraitDataURL(c, 'neutral');
    }
    return out;
  }, [manifest?.storyId, manifest?.cast]);

  // Sync Kinetic Captions toggle cleanly into live WebGL preview & export engine!
  useEffect(() => {
    const engine = engineRef.current;
    if (!engine) return;
    engine.setShowCaptions(showCaptions);
    const cur = latestManifestRef.current;
    if (cur) {
      const updated = { ...cur, showCaptions };
      latestManifestRef.current = updated;
      engine.renderGlobalFrame(updated, previewFrame);
    }
  }, [showCaptions]);

  // Mount single reusable Story25DEngine
  useEffect(() => {
    const canvas = previewCanvasRef.current;
    if (!canvas) return;
    const engine = new Story25DEngine(canvas, 1080, 1920);
    engineRef.current = engine;

    window.__STORY_25D_HARNESS__ = {
      loadManifest: async (m: Story25DManifest) => {
        latestManifestRef.current = m;
        setManifest(m);
        setTtsEngineUsed(m.ttsEngineUsed || 'none');
        await engine.prepareAllCustomProps(m);
        const thumbs: Record<number, string> = {};
        for (let i = 0; i < m.scenes.length; i++) {
          thumbs[i] = engine.renderSceneThumbnail(m, i);
        }
        setThumbnails(thumbs);
        engine.renderGlobalFrame(m, 0);
        return { thumbnails: Object.keys(thumbs).length, castCount: m.cast.length };
      },
      renderFrameToPng: (frameIndex: number) => {
        const cur = latestManifestRef.current;
        if (!cur) throw new Error('No manifest loaded in Story25D harness');
        engine.renderGlobalFrame(cur, frameIndex);
        return engine.outputCanvas.toDataURL('image/png');
      },
      exportMp4ToUrl: async (uploadUrl: string) => {
        const cur = latestManifestRef.current;
        if (!cur) throw new Error('No manifest loaded in Story25D harness');
        const res = await engine.exportStoryMP4(cur);
        const postRes = await fetch(uploadUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'video/mp4' },
          body: res.blob,
        });
        if (!postRes.ok) {
          throw new Error(`Upload failed: ${postRes.status}`);
        }
        return {
          ok: true,
          size: res.fileSizeBytes,
          totalFrames: res.totalFrames,
          durationSec: res.durationSec,
          codecUsed: res.codecUsed,
          renderSeconds: res.renderSeconds,
          peakMemoryMb: res.peakMemoryMb,
        };
      },
    };

    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      delete window.__STORY_25D_HARNESS__;
      for (const u of uploadedPngUrlsRef.current) {
        URL.revokeObjectURL(u);
      }
      uploadedPngUrlsRef.current = [];
      engine.dispose();
      engineRef.current = null;
    };
  }, []);

  const generateThumbnailsForManifest = async (m: Story25DManifest) => {
    const engine = engineRef.current;
    if (!engine) return;
    await engine.prepareAllCustomProps(m);
    const nextThumbs: Record<number, string> = {};
    for (let i = 0; i < m.scenes.length; i++) {
      nextThumbs[i] = engine.renderSceneThumbnail(m, i);
      if (i % 2 === 1) {
        await new Promise((r) => setTimeout(r, 0));
      }
    }
    setThumbnails(nextThumbs);
    setSelectedSceneIdx(0);
    setPreviewFrame(0);
    engine.renderGlobalFrame(m, 0);
  };

  const handleGenerateStoryboard = async () => {
    if (!scriptText.trim() || scriptText.trim().length < 10) {
      setStatusMessage('Vui lòng nhập kịch bản tiếng Việt ít nhất 10 ký tự.');
      return;
    }
    setIsGenerating(true);
    setIsPlaying(false);
    setImportWarnings([]);
    audioRef.current?.pause();
    setStatusMessage(`Đang thiết kế dàn nhân vật & thế giới 3D (${pacingMode}) + giọng đọc Neural Edge-TTS...`);

    try {
      const resp = await fetch('/api/v1/director/story-25d/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          script_text: scriptText,
          target_duration_sec: 60,
          synthesize_audio: synthesizeAudio,
          pacing_mode: pacingMode,
          gemini_api_key: geminiKey.trim() || null,
          openai_api_key: openaiKey.trim() || null,
          ollama_url: ollamaUrl.trim() || null,
        }),
      });
      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(`HTTP ${resp.status}: ${err.slice(0, 220)}`);
      }
      const data = await resp.json();
      const nextManifest: Story25DManifest = { ...data.manifest, showCaptions };
      const usedEngine = data.tts_engine_used || nextManifest.ttsEngineUsed || 'none';
      setTtsEngineUsed(usedEngine);
      setAudioMetaSummary(
        data.audio_meta
          ? {
              lockedVoice: data.audio_meta.locked_voice || nextManifest.lockedVoice,
              narratorSegments: data.audio_meta.narrator_segments_count,
              dialogueSegments: data.audio_meta.dialogue_segments_count,
              sfxEvents: data.audio_meta.sfx_events_placed,
              integratedLufs: data.audio_meta.integrated_lufs,
              truePeakDbtp: data.audio_meta.true_peak_dbtp,
            }
          : null
      );
      setManifest(nextManifest);
      latestManifestRef.current = nextManifest;
      setStatusMessage(
        `Đã thiết kế ${nextManifest.cast.length} nhân vật & ${nextManifest.scenes.length} cảnh (${nextManifest.totalDurationSec.toFixed(1)}s · ${nextManifest.pacingMode}). Đang kết xuất WebGL...`
      );
      await generateThumbnailsForManifest(nextManifest);
      setStatusMessage(
        `Sẵn sàng! ${nextManifest.scenes.length} cảnh · ${nextManifest.totalDurationSec.toFixed(1)}s · Pacing: ${nextManifest.pacingMode} · TTS: ${usedEngine}`
      );
    } catch (err: any) {
      setStatusMessage(`Lỗi tạo Storyboard: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleCopyDirectorPrompt = async () => {
    const prompt = buildFreeAiDirectorPrompt(scriptText, pacingMode);
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedPrompt(true);
      setStatusMessage('Đã copy Director Prompt! Dán vào Gemini / Claude / ChatGPT miễn phí, rồi dán JSON trả về vào ô bên dưới.');
      setTimeout(() => setCopiedPrompt(false), 2600);
    } catch {
      setStatusMessage('Trình duyệt chặn clipboard tự động — hãy mở console hoặc copy trực tiếp.');
    }
  };

  const handleImportDirectorJson = async () => {
    if (!pastedJson.trim()) {
      setStatusMessage('Vui lòng dán JSON phản hồi từ Gemini / Claude / ChatGPT vào ô Import.');
      return;
    }
    setIsGenerating(true);
    setIsPlaying(false);
    setImportWarnings([]);
    audioRef.current?.pause();
    setStatusMessage('Đang kiểm tra, làm sạch SVG & tổng hợp giọng Neural Edge-TTS cho Director JSON...');

    try {
      const resp = await fetch('/api/v1/director/story-25d/import-json', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          raw_json_text: pastedJson,
          synthesize_audio: synthesizeAudio,
          pacing_mode: pacingMode,
        }),
      });
      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(`HTTP ${resp.status}: ${err.slice(0, 240)}`);
      }
      const data = await resp.json();
      const nextManifest: Story25DManifest = { ...data.manifest, showCaptions };
      const usedEngine = data.tts_engine_used || nextManifest.ttsEngineUsed || 'none';
      setTtsEngineUsed(usedEngine);
      setAudioMetaSummary(
        data.audio_meta
          ? {
              lockedVoice: data.audio_meta.locked_voice || nextManifest.lockedVoice,
              narratorSegments: data.audio_meta.narrator_segments_count,
              dialogueSegments: data.audio_meta.dialogue_segments_count,
              sfxEvents: data.audio_meta.sfx_events_placed,
              integratedLufs: data.audio_meta.integrated_lufs,
              truePeakDbtp: data.audio_meta.true_peak_dbtp,
            }
          : null
      );
      setImportWarnings(data.warnings || []);
      setManifest(nextManifest);
      latestManifestRef.current = nextManifest;
      await generateThumbnailsForManifest(nextManifest);
      setStatusMessage(
        `Import thành công! ${nextManifest.scenes.length} cảnh · ${nextManifest.totalDurationSec.toFixed(1)}s · Pacing: ${nextManifest.pacingMode} · TTS: ${usedEngine}`
      );
    } catch (err: any) {
      setStatusMessage(`Lỗi Import JSON: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleUploadCustomPng = async (sceneIndex: number, file: File | null) => {
    if (!file || !manifest || !engineRef.current) return;
    const objUrl = URL.createObjectURL(file);
    uploadedPngUrlsRef.current.push(objUrl);

    const updatedScenes = manifest.scenes.map((sc) =>
      sc.sceneIndex === sceneIndex ? { ...sc, customPngUrl: objUrl } : sc
    );
    const updatedManifest: Story25DManifest = { ...manifest, scenes: updatedScenes };
    setManifest(updatedManifest);
    latestManifestRef.current = updatedManifest;

    await engineRef.current.prepareSceneCustomProp(updatedScenes[sceneIndex]);
    const thumb = engineRef.current.renderSceneThumbnail(updatedManifest, sceneIndex);
    setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
    const sc = updatedScenes[sceneIndex];
    const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
    setSelectedSceneIdx(sceneIndex);
    setPreviewFrame(midFrame);
    engineRef.current.renderGlobalFrame(updatedManifest, midFrame);
    setStatusMessage(`Đã gắn ảnh PNG tùy chỉnh "${file.name}" vào Cảnh #${sceneIndex + 1}!`);
  };

  const handleUploadBackdropImage = async (sceneIndex: number, file: File | null) => {
    if (!file || !manifest || !engineRef.current) return;
    const objUrl = URL.createObjectURL(file);
    uploadedPngUrlsRef.current.push(objUrl);

    const updatedScenes = manifest.scenes.map((sc) =>
      sc.sceneIndex === sceneIndex ? { ...sc, customBackdropUrl: objUrl } : sc
    );
    const updatedManifest: Story25DManifest = { ...manifest, scenes: updatedScenes };
    setManifest(updatedManifest);
    latestManifestRef.current = updatedManifest;

    await engineRef.current.prepareSceneCustomProp(updatedScenes[sceneIndex]);
    const thumb = engineRef.current.renderSceneThumbnail(updatedManifest, sceneIndex);
    setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
    const sc = updatedScenes[sceneIndex];
    const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
    setSelectedSceneIdx(sceneIndex);
    setPreviewFrame(midFrame);
    engineRef.current.renderGlobalFrame(updatedManifest, midFrame);
    setStatusMessage(`Đã gắn phông nền 3D Cyclorama "${file.name}" vào Cảnh #${sceneIndex + 1}!`);
  };

  const handleUploadForegroundPng = async (sceneIndex: number, file: File | null) => {
    if (!file || !manifest || !engineRef.current) return;
    const objUrl = URL.createObjectURL(file);
    uploadedPngUrlsRef.current.push(objUrl);

    const updatedScenes = manifest.scenes.map((sc) =>
      sc.sceneIndex === sceneIndex ? { ...sc, customForegroundUrl: objUrl } : sc
    );
    const updatedManifest: Story25DManifest = { ...manifest, scenes: updatedScenes };
    setManifest(updatedManifest);
    latestManifestRef.current = updatedManifest;

    await engineRef.current.prepareSceneCustomProp(updatedScenes[sceneIndex]);
    const thumb = engineRef.current.renderSceneThumbnail(updatedManifest, sceneIndex);
    setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
    const sc = updatedScenes[sceneIndex];
    const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
    setSelectedSceneIdx(sceneIndex);
    setPreviewFrame(midFrame);
    engineRef.current.renderGlobalFrame(updatedManifest, midFrame);
    setStatusMessage(`Đã gắn lớp Tiền cảnh 2.5D "${file.name}" vào Cảnh #${sceneIndex + 1}!`);
  };

  const handleCopyLocationArtPrompt = async (loc: NonNullable<Story25DManifest['locations']>[number]) => {
    if (!manifest) return;
    const prompt = buildLocationArtPrompt(loc, manifest);
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedLocationId(loc.id);
      setStatusMessage(`Đã copy Art Prompt @RicksClips3000 cho bối cảnh "${loc.name}"! Tạo ảnh miễn phí (Gemini/Bing) rồi thả vào BG/MG/FG.`);
      setTimeout(() => setCopiedLocationId(null), 2400);
    } catch {
      setStatusMessage('Trình duyệt chặn clipboard tự động.');
    }
  };

  const handleUploadLocationPlate = async (
    locId: string,
    slot: 'backgroundUrl' | 'midgroundUrl' | 'foregroundUrl',
    file: File | null
  ) => {
    if (!file || !manifest || !engineRef.current) return;
    const objUrl = URL.createObjectURL(file);
    uploadedPngUrlsRef.current.push(objUrl);

    const updatedLocations = (manifest.locations || []).map((loc) =>
      loc.id === locId
        ? {
            ...loc,
            illustratedLayers: {
              ...(loc.illustratedLayers || {}),
              [slot]: objUrl,
            },
          }
        : loc
    );
    const updatedManifest: Story25DManifest = { ...manifest, locations: updatedLocations };
    setManifest(updatedManifest);
    latestManifestRef.current = updatedManifest;

    const targetLoc = updatedLocations.find((l) => l.id === locId);
    if (targetLoc) {
      await engineRef.current.prepareLocationIllustratedLayers(targetLoc);
    }
    // Refresh thumbnails for all shots mounted inside this reusable location
    const nextThumbs = { ...thumbnails };
    let firstShotIdx: number | null = null;
    for (const sc of updatedManifest.scenes) {
      if (sc.locationId === locId) {
        if (firstShotIdx === null) firstShotIdx = sc.sceneIndex;
        nextThumbs[sc.sceneIndex] = engineRef.current.renderSceneThumbnail(updatedManifest, sc.sceneIndex);
      }
    }
    setThumbnails(nextThumbs);
    if (firstShotIdx !== null) {
      const sc = updatedManifest.scenes[firstShotIdx];
      const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
      setSelectedSceneIdx(firstShotIdx);
      setPreviewFrame(midFrame);
      engineRef.current.renderGlobalFrame(updatedManifest, midFrame);
    }
    const labelMap = { backgroundUrl: 'BG', midgroundUrl: 'MG', foregroundUrl: 'FG' };
    setStatusMessage(`Đã gắn lớp Illustrated Plate (${labelMap[slot]}) "${file.name}" cho bối cảnh ${locId}!`);
  };

  const handleToggleActionPreview = (sceneIndex: number) => {
    if (!manifest || !engineRef.current) return;
    const nextMode: 'start' | 'peak' = thumbModes[sceneIndex] === 'peak' ? 'start' : 'peak';
    setThumbModes((prev) => ({ ...prev, [sceneIndex]: nextMode }));
    const thumb = engineRef.current.renderSceneThumbnail(manifest, sceneIndex, nextMode);
    setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
    const sc = manifest.scenes[sceneIndex];
    if (sc) {
      const evActor = (sc.actionActors ?? []).find((a) => a.eventType && a.eventType !== 'none');
      const norm = nextMode === 'start' ? 0.1 : evActor?.eventAt != null ? Math.min(0.92, evActor.eventAt + 0.24) : 0.72;
      const sampleFrame = Math.min(sc.endFrame - 1, Math.floor(sc.startFrame + (sc.endFrame - sc.startFrame) * norm));
      setSelectedSceneIdx(sceneIndex);
      setPreviewFrame(sampleFrame);
      engineRef.current.renderGlobalFrame(manifest, sampleFrame);
    }
  };

  const handleRegenerateScene = async (sceneIndex: number) => {
    if (!manifest || regenLoadingIdx !== null) return;
    setRegenLoadingIdx(sceneIndex);
    try {
      const resp = await fetch('/api/v1/director/story-25d/regenerate-scene', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ manifest, scene_index: sceneIndex }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const updated: Story25DManifest = data.manifest;
      // Preserve any local session PNG / Backdrop / Foreground ObjectURLs
      updated.scenes = updated.scenes.map((sc, i) => ({
        ...sc,
        customPngUrl: manifest.scenes[i]?.customPngUrl ?? sc.customPngUrl,
        customBackdropUrl: manifest.scenes[i]?.customBackdropUrl ?? sc.customBackdropUrl,
        customForegroundUrl: manifest.scenes[i]?.customForegroundUrl ?? sc.customForegroundUrl,
      }));
      setManifest(updated);
      latestManifestRef.current = updated;

      if (engineRef.current) {
        await engineRef.current.prepareSceneCustomProp(updated.scenes[sceneIndex]);
        const thumb = engineRef.current.renderSceneThumbnail(updated, sceneIndex);
        setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
        const sc = updated.scenes[sceneIndex];
        const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
        setSelectedSceneIdx(sceneIndex);
        setPreviewFrame(midFrame);
        engineRef.current.renderGlobalFrame(updated, midFrame);
      }
    } catch (err: any) {
      setStatusMessage(`Lỗi Regenerate Scene ${sceneIndex + 1}: ${err?.message || String(err)}`);
    } finally {
      setRegenLoadingIdx(null);
    }
  };

  const jumpToScene = (idx: number) => {
    if (!manifest || !engineRef.current) return;
    const sc = manifest.scenes[idx];
    if (!sc) return;
    const sampleFrame = Math.min(sc.endFrame - 1, Math.floor(sc.startFrame + (sc.endFrame - sc.startFrame) * 0.52));
    setSelectedSceneIdx(idx);
    setPreviewFrame(sampleFrame);
    engineRef.current.renderGlobalFrame(manifest, sampleFrame);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = sampleFrame / (manifest.fps || 30);
    }
  };

  const scrubFrame = (f: number) => {
    if (!manifest || !engineRef.current) return;
    const clamped = Math.max(0, Math.min(manifest.totalFrames - 1, f));
    setPreviewFrame(clamped);
    const { sceneIndex } = engineRef.current.renderGlobalFrame(manifest, clamped);
    setSelectedSceneIdx(sceneIndex);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = clamped / (manifest.fps || 30);
    }
  };

  const togglePlay = async () => {
    if (!manifest || !engineRef.current) return;
    if (isPlaying) {
      setIsPlaying(false);
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      audioRef.current?.pause();
      return;
    }
    const fps = manifest.fps || 30;
    const startF = previewFrame >= manifest.totalFrames - 2 ? 0 : previewFrame;
    const audio = audioRef.current;
    if (audio && manifest.audioUrl) {
      audio.currentTime = startF / fps;
      try {
        await audio.play();
      } catch {
        // fallback to clock
      }
    }
    setIsPlaying(true);
    const wall0 = performance.now() - (startF / fps) * 1000;
    const tick = () => {
      const m = latestManifestRef.current;
      if (!m || !engineRef.current) return;
      const tSec =
        audio && m.audioUrl && !audio.paused
          ? audio.currentTime
          : (performance.now() - wall0) / 1000;
      const f = Math.min(m.totalFrames - 1, Math.floor(tSec * fps));
      setPreviewFrame(f);
      const { sceneIndex } = engineRef.current.renderGlobalFrame(m, f);
      setSelectedSceneIdx(sceneIndex);
      if (f >= m.totalFrames - 1) {
        setIsPlaying(false);
        audio?.pause();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const handleExportMP4 = async () => {
    if (!manifest || !engineRef.current || isExporting) return;
    setIsExporting(true);
    setIsPlaying(false);
    audioRef.current?.pause();
    setLastExportInfo('');

    try {
      const exportManifest: Story25DManifest = { ...manifest, showCaptions };
      engineRef.current.setShowCaptions(showCaptions);
      const res = await engineRef.current.exportStoryMP4(exportManifest, (ev) => {
        setExportProgress(ev);
      });
      // Expose last exported MP4 blob URL for live Web E2E download inspection
      const url = URL.createObjectURL(res.blob);
      (window as any).__LAST_WEB_EXPORTED_MP4__ = {
        blob: res.blob,
        url,
        fileSizeBytes: res.fileSizeBytes,
        totalFrames: res.totalFrames,
        durationSec: res.durationSec,
        codecUsed: res.codecUsed,
        renderSeconds: res.renderSeconds,
        peakMemoryMb: res.peakMemoryMb,
        totalShots: res.totalShots,
        locationBuilds: res.locationBuilds,
      };
      const a = document.createElement('a');
      a.href = url;
      a.download = `${manifest.storyId}.mp4`;
      a.click();
      setLastExportInfo(
        `Xuất thành công ${(res.fileSizeBytes / (1024 * 1024)).toFixed(2)} MB (${res.totalFrames} frames · ${res.durationSec.toFixed(1)}s · ${res.totalShots} shots / ${res.locationBuilds} location builds · ${res.codecUsed}) trong ${res.renderSeconds}s · Peak RAM: ${res.peakMemoryMb} MB`
      );
    } catch (err: any) {
      setLastExportInfo(`Lỗi xuất MP4: ${err?.message || String(err)}`);
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#120f1c] text-[#f5efe6] font-sans flex flex-col">
      <Header />
      {manifest?.audioUrl && <audio ref={audioRef} src={manifest.audioUrl} preload="auto" />}

      <main className="max-w-[1520px] w-full mx-auto px-5 py-6 grid grid-cols-1 xl:grid-cols-12 gap-6 flex-1">
        {/* LEFT COLUMN: Script Input, Free AI Bridge (0đ), Pacing Mode & Preview Player */}
        <section className="xl:col-span-4 space-y-5">
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider px-2.5 py-1 rounded bg-[#ffae4a]/20 text-[#ffd08a]">
                  <Sparkles className="w-3.5 h-3.5" /> Ricks Clips 2.0 · Live Web 2.5D Production
                </span>
                <h1 className="text-lg font-bold text-white mt-1.5">
                  Diễn Xuất Câm · Lip-Sync Đối Thoại · Foley & Bloom 3D
                </h1>
              </div>
            </div>

            {/* Mode Switcher: Auto Local/API vs Free AI Bridge (0đ — No API Key) */}
            <div className="grid grid-cols-2 gap-1.5 bg-[#120f1c] p-1 rounded-xl border border-[#2f2747]">
              <button
                type="button"
                onClick={() => setActiveTab('auto')}
                className={`py-2 rounded-lg text-xs font-bold transition ${
                  activeTab === 'auto'
                    ? 'bg-[#ffae4a] text-[#1a1614]'
                    : 'text-[#b7add0] hover:text-white'
                }`}
              >
                Tạo Tự Động (Local / API)
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('free_bridge')}
                className={`py-2 rounded-lg text-xs font-bold transition flex items-center justify-center gap-1.5 ${
                  activeTab === 'free_bridge'
                    ? 'bg-[#664db2] text-white'
                    : 'text-[#b7add0] hover:text-white'
                }`}
              >
                <FileJson className="w-3.5 h-3.5" />
                Free AI Bridge (0đ)
              </button>
            </div>

            {/* 4 Contrasting Test Presets (including Vietnamese Horror slow_dread!) */}
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-[#b8aed0]">Kịch bản mẫu đối chiếu (4 thể loại):</div>
              <div className="grid grid-cols-1 gap-1.5">
                {SCRIPT_PRESETS.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => {
                      setScriptText(p.script);
                      setPacingMode(p.defaultPacing);
                    }}
                    className="text-left px-3 py-2 rounded-xl bg-[#251f38] hover:bg-[#31294b] border border-[#3b3259] flex items-center justify-between transition"
                  >
                    <span className="text-xs font-semibold text-white">{p.label}</span>
                    <span
                      className={`text-[10px] font-mono px-2 py-0.5 rounded ${
                        p.defaultPacing === 'slow_dread'
                          ? 'bg-[#2ef2c2]/15 text-[#88ffe2]'
                          : 'bg-[#ffae4a]/15 text-[#ffd08a]'
                      }`}
                    >
                      {p.badge}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            {/* Genre-Adaptive Pacing Mode Selector */}
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#b8aed0]">Nhịp điệu & Âm thanh (Pacing Mode):</label>
              <div className="grid grid-cols-3 gap-1.5">
                {(
                  [
                    { id: 'fast_viral', label: 'Fast Viral', sub: '≤0.18s · +6%' },
                    { id: 'slow_dread', label: 'Slow Dread', sub: 'Kinh dị · -10%' },
                    { id: 'balanced', label: 'Balanced', sub: 'Cân bằng · 0%' },
                  ] as const
                ).map((pm) => (
                  <button
                    key={pm.id}
                    type="button"
                    onClick={() => setPacingMode(pm.id)}
                    className={`p-2 rounded-xl border text-left transition ${
                      pacingMode === pm.id
                        ? pm.id === 'slow_dread'
                          ? 'bg-[#19353a] border-[#5eead4] text-white'
                          : 'bg-[#2f2648] border-[#ffae4a] text-white'
                        : 'bg-[#141121] border-[#2d2642] text-[#a69bc4] hover:border-[#493d6b]'
                    }`}
                  >
                    <div className="text-[11px] font-bold">{pm.label}</div>
                    <div className="text-[10px] font-mono opacity-80">{pm.sub}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Script Textarea */}
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#b8aed0]">Kịch bản tiếng Việt:</label>
              <textarea
                rows={6}
                value={scriptText}
                onChange={(e) => setScriptText(e.target.value)}
                placeholder="Dán bất kỳ kịch bản tiếng Việt nào vào đây..."
                className="w-full rounded-xl bg-[#120f1c] border border-[#352c4f] p-3 text-sm text-[#f4eee5] focus:outline-none focus:border-[#ffae4a] leading-relaxed"
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-[#d6cde8] cursor-pointer">
              <input
                type="checkbox"
                checked={synthesizeAudio}
                onChange={(e) => setSynthesizeAudio(e.target.checked)}
                className="accent-[#ffae4a]"
              />
              Tổng hợp giọng Neural Edge-TTS + Master -14 LUFS ({pacingMode})
            </label>

            {activeTab === 'auto' ? (
              <div className="space-y-3">
                <button
                  type="button"
                  onClick={() => setShowLlmConfig((s) => !s)}
                  className="flex items-center gap-1.5 text-xs text-[#9f93bd] hover:text-[#ffd08a] transition"
                >
                  <Sliders className="w-3.5 h-3.5" />
                  {showLlmConfig ? 'Ẩn cấu hình API Key' : 'Cấu hình API Key (Gemini / OpenAI / Ollama — tùy chọn)'}
                </button>

                {showLlmConfig && (
                  <div className="bg-[#131020] border border-[#2f2747] rounded-xl p-3 space-y-2 text-xs">
                    <input
                      type="password"
                      value={geminiKey}
                      onChange={(e) => setGeminiKey(e.target.value)}
                      placeholder="GEMINI_API_KEY (tùy chọn)"
                      className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                    />
                    <input
                      type="password"
                      value={openaiKey}
                      onChange={(e) => setOpenaiKey(e.target.value)}
                      placeholder="OPENAI_API_KEY (tùy chọn)"
                      className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                    />
                    <input
                      type="text"
                      value={ollamaUrl}
                      onChange={(e) => setOllamaUrl(e.target.value)}
                      placeholder="OLLAMA_URL (vd: http://127.0.0.1:11434)"
                      className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                    />
                  </div>
                )}

                <button
                  data-testid="btn-generate-storyboard"
                  onClick={handleGenerateStoryboard}
                  disabled={isGenerating}
                  className="w-full py-3 rounded-xl bg-gradient-to-r from-[#ffae4a] to-[#ff8442] hover:brightness-110 disabled:opacity-50 text-[#1a1614] font-extrabold text-sm shadow-lg transition flex items-center justify-center gap-2"
                >
                  <Sparkles className="w-4 h-4" />
                  {isGenerating ? 'Đang thiết kế Cast & Storyboard 3D...' : 'Generate Storyboard'}
                </button>
              </div>
            ) : (
              /* FREE AI BRIDGE (0đ — Copy Prompt -> Paste JSON) */
              <div className="bg-[#131020] border border-[#3d3163] rounded-xl p-3.5 space-y-3">
                <div className="text-xs text-[#d9d0f2] leading-relaxed">
                  <strong className="text-[#ffd08a]">Quy trình 0đ không cần API Key:</strong> Copy prompt bên dưới → Dán vào Gemini / Claude / ChatGPT web miễn phí → Dán JSON trả về để dựng phim 2.5D kèm SVG đạo cụ độc bản!
                </div>
                <button
                  type="button"
                  onClick={handleCopyDirectorPrompt}
                  className="w-full py-2.5 rounded-xl bg-[#2a2244] hover:bg-[#382d5b] border border-[#524382] text-white font-bold text-xs flex items-center justify-center gap-2 transition"
                >
                  {copiedPrompt ? <Check className="w-4 h-4 text-[#7ef4c2]" /> : <Copy className="w-4 h-4 text-[#ffd08a]" />}
                  {copiedPrompt ? 'Đã Copy Director Prompt!' : '1. Copy Director Prompt (kèm Schema + Kịch bản)'}
                </button>

                <textarea
                  rows={5}
                  value={pastedJson}
                  onChange={(e) => setPastedJson(e.target.value)}
                  placeholder='2. Dán JSON phản hồi từ Gemini / Claude / ChatGPT vào đây (tự động lọc ```json ... ``` và kiểm duyệt SVG)...'
                  className="w-full rounded-xl bg-[#1b162b] border border-[#3b305c] p-2.5 text-xs font-mono text-[#e9e3f8] focus:outline-none focus:border-[#8e74e6]"
                />

                <button
                  data-testid="btn-import-director-json"
                  type="button"
                  onClick={handleImportDirectorJson}
                  disabled={isGenerating}
                  className="w-full py-2.5 rounded-xl bg-gradient-to-r from-[#6c52c2] to-[#9160e6] hover:brightness-110 disabled:opacity-50 text-white font-extrabold text-xs shadow-lg flex items-center justify-center gap-2 transition"
                >
                  <FileJson className="w-4 h-4" />
                  {isGenerating ? 'Đang Import & Tổng hợp Neural TTS...' : '2. Import Director JSON'}
                </button>
              </div>
            )}

            {/* Status + TTS Engine Transparency Badge */}
            <div className="space-y-2">
              {ttsEngineUsed !== 'none' && (
                <div
                  className={`flex items-center gap-2 text-xs font-bold px-3 py-2 rounded-xl border ${
                    ttsEngineUsed === 'edge_tts_neural'
                      ? 'bg-[#122a25] border-[#246656] text-[#7ef4c2]'
                      : 'bg-[#332214] border-[#8c5424] text-[#ffc67a]'
                  }`}
                >
                  {ttsEngineUsed === 'edge_tts_neural' ? (
                    <Volume2 className="w-4 h-4 flex-shrink-0" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 flex-shrink-0" />
                  )}
                  <span>
                    {ttsEngineUsed === 'edge_tts_neural'
                      ? `TTS Locked: ${audioMetaSummary?.lockedVoice || manifest?.lockedVoice || 'vi-VN-NamMinhNeural'} ✓` +
                        (audioMetaSummary?.sfxEvents != null
                          ? ` · ${audioMetaSummary.narratorSegments ?? 0} Narrator / ${audioMetaSummary.dialogueSegments ?? 0} Dialogue · ${audioMetaSummary.sfxEvents} Foley SFX`
                          : '')
                      : 'CẢNH BÁO: Đã chuyển sang macOS Fallback (Linh) do Edge-TTS bị gián đoạn!'}
                  </span>
                </div>
              )}

              {importWarnings.length > 0 && (
                <div className="text-[11px] font-mono text-[#ffd08a] bg-[#2a2216] border border-[#5e4722] rounded-xl p-2.5 space-y-1">
                  {importWarnings.map((w, i) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
              )}

              <p className="text-xs text-[#cfc6e2] font-mono bg-[#131020] border border-[#2d2642] rounded-xl p-3">
                {statusMessage}
              </p>
            </div>
          </div>

          {/* Live 9:16 WebGL Preview Player + Render MP4 */}
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-white flex items-center gap-2">
                <Film className="w-4 h-4 text-[#ffae4a]" />
                Xem Trước WebGL 9:16 & Xuất MP4
              </h2>
              {manifest && (
                <span className="text-[11px] font-mono text-[#ffd08a]">
                  {(previewFrame / (manifest.fps || 30)).toFixed(1)}s / {manifest.totalDurationSec.toFixed(1)}s
                </span>
              )}
            </div>

            <div className="flex justify-center">
              <div className="rounded-xl overflow-hidden border border-[#3e345c] bg-black shadow-2xl">
                <canvas
                  ref={previewCanvasRef}
                  width={1080}
                  height={1920}
                  className="block w-[225px] h-[400px]"
                />
              </div>
            </div>

            {manifest && (
              <div className="space-y-3">
                <input
                  type="range"
                  min={0}
                  max={Math.max(1, manifest.totalFrames - 1)}
                  value={previewFrame}
                  onChange={(e) => scrubFrame(Number(e.target.value))}
                  className="w-full accent-[#ffae4a] cursor-pointer"
                />
                <div className="flex items-center justify-between gap-2 bg-[#131020] border border-[#2f2747] rounded-xl px-3 py-2">
                  <span className="text-[11px] font-semibold text-[#cfc6e2] flex items-center gap-1.5">
                    <Subtitles className="w-3.5 h-3.5 text-[#7ee8ff]" />
                    Kinetic Captions (Narrator vs Dialogue)
                  </span>
                  <button
                    data-testid="btn-toggle-captions"
                    type="button"
                    onClick={() => setShowCaptions((v) => !v)}
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-extrabold font-mono transition ${
                      showCaptions
                        ? 'bg-[#1a4942] text-[#7ef4c2] border border-[#2ca898]/70'
                        : 'bg-[#2a223d] text-[#9b8fbf] border border-[#443861]'
                    }`}
                  >
                    {showCaptions ? 'ON' : 'OFF'}
                  </button>
                </div>

                <div className="flex gap-2">
                  <button
                    onClick={togglePlay}
                    className="flex-1 py-2 rounded-xl bg-[#2d2645] hover:bg-[#3c335c] text-white text-xs font-bold flex items-center justify-center gap-1.5"
                  >
                    {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                    {isPlaying ? 'Tạm dừng' : 'Phát thử'}
                  </button>
                  <button
                    data-testid="btn-render-mp4"
                    onClick={handleExportMP4}
                    disabled={isExporting}
                    className="flex-[1.5] py-2 rounded-xl bg-[#664db2] hover:bg-[#775cc9] disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5"
                  >
                    <Download className="w-4 h-4" />
                    {isExporting ? 'Đang xuất MP4...' : 'Render MP4 (1080×1920)'}
                  </button>
                </div>

                {exportProgress && (
                  <div className="bg-[#131020] rounded-xl p-3 space-y-1.5 text-xs font-mono border border-[#2f2747]">
                    <div className="flex justify-between text-[#ffd08a]">
                      <span>{exportProgress.statusText}</span>
                      <span>{exportProgress.percent}%</span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-[#2a2340] overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-[#ffae4a] to-[#ff7252] transition-all"
                        style={{ width: `${exportProgress.percent}%` }}
                      />
                    </div>
                    <div className="flex justify-between text-[11px] text-[#a69bc4]">
                      <span>Tốc độ: {exportProgress.effectiveFps} fps</span>
                      <span className="flex items-center gap-1">
                        <Cpu className="w-3 h-3" /> RAM: {exportProgress.memoryMb || 'N/A'} MB
                      </span>
                    </div>
                  </div>
                )}

                {lastExportInfo && (
                  <div className="text-xs font-mono text-[#7ef4c2] bg-[#132426] border border-[#254b4d] rounded-xl p-2.5">
                    {lastExportInfo}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {/* RIGHT COLUMN: Generated Cast Sheet + 1-Frame WebGL Storyboard Grid (with Upload Custom PNG) */}
        <section className="xl:col-span-8 space-y-6">
          {!manifest ? (
            <div className="h-full min-h-[540px] bg-[#1b1729]/60 border border-dashed border-[#3b3159] rounded-2xl flex flex-col items-center justify-center p-10 text-center space-y-3">
              <Layers className="w-12 h-12 text-[#ffae4a]/70" />
              <h2 className="text-xl font-bold text-white">
                Dàn Nhân Vật Độc Bản & Bảng Phân Cảnh WebGL 3D
              </h2>
              <p className="text-sm text-[#b4a9cc] max-w-lg">
                Hỗ trợ đầy đủ mọi thể loại kể chuyện — từ Lịch sử, Khoa học, Drama đến Truyện Ma kinh dị (<span className="font-mono text-[#88ffe2]">slow_dread</span>, thực thể bóng đen, linh hồn mờ, đạo cụ SVG lá bùa / gương nứt và upload PNG riêng cho từng cảnh).
              </p>
            </div>
          ) : (
            <>
              {/* Character Cast Sheet */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <Users className="w-4 h-4 text-[#ffae4a]" />
                      Dàn Nhân Vật Độc Bản (Character Cast Sheet)
                    </h2>
                    <p className="text-xs text-[#b8aed0]">
                      {manifest.eraLabel} · Palette: <span className="text-[#ffd08a] font-mono">{manifest.stylePalette}</span> · Pacing: <span className="text-[#88ffe2] font-mono">{manifest.pacingMode || 'fast_viral'}</span> · Source: <span className="font-mono">{manifest.sourceEngine}</span>
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {manifest.cast.map((ch) => (
                    <div
                      key={ch.id}
                      className="bg-[#131020] border border-[#2f2747] rounded-xl p-3 flex items-center gap-3"
                    >
                      <div className="w-20 h-20 rounded-xl bg-gradient-to-b from-[#2b2442] to-[#1a152b] border border-[#3d345c] flex items-center justify-center overflow-hidden flex-shrink-0">
                        {castPortraits[ch.id] && (
                          <img
                            src={castPortraits[ch.id]}
                            alt={ch.name}
                            className="w-full h-full object-contain"
                          />
                        )}
                      </div>
                      <div className="min-w-0 space-y-1">
                        <div className="text-sm font-bold text-white truncate">{ch.name}</div>
                        <div className="text-[11px] font-mono text-[#ffd08a] uppercase">
                          {ch.entityType && ch.entityType !== 'human' ? ch.entityType : ch.role} · {ch.bodyBuild}
                        </div>
                        <div className="text-[11px] text-[#afa3ca] truncate">
                          {ch.outfitStyle} · {ch.headgear}
                        </div>
                        <div className="flex items-center gap-1.5 pt-0.5">
                          {[ch.primaryColor, ch.secondaryColor, ch.accentColor].map((col, idx) => (
                            <span
                              key={idx}
                              className="w-4 h-4 rounded-full border border-white/30"
                              style={{ backgroundColor: col }}
                              title={col}
                            />
                          ))}
                          <span className="text-[10px] font-mono text-[#9689b8] ml-1">
                            prop: {ch.heldProp}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Phase F Reusable 3D Locations Strip + 2.5D Illustrated Backdrop Plate Workflow */}
              {manifest.locations && manifest.locations.length > 0 && (
                <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-4 space-y-3 shadow-xl">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <h2 className="text-sm font-bold text-white flex items-center gap-2">
                      <Layers className="w-4 h-4 text-[#7ef4c2]" />
                      Bối Cảnh 3D & 2.5D Illustrated Plates ({manifest.locations.length} Locations · Zero-Rebuild Cache)
                    </h2>
                    <span className="text-[11px] font-mono text-[#a69bc4]">
                      Avg {(manifest.totalDurationSec / Math.max(1, manifest.scenes.length)).toFixed(2)}s / shot · {manifest.scenes.length} rapid cuts
                    </span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    {manifest.locations.map((loc) => {
                      const count = manifest.scenes.filter((s) => s.locationId === loc.id).length;
                      const layers = loc.illustratedLayers;
                      return (
                        <div
                          key={loc.id}
                          className="bg-[#131020] border border-[#2f2747] rounded-xl p-2.5 text-xs space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-[#18353b] text-[#8cf0ff] border border-[#2c6e7a] flex-shrink-0">
                                {loc.id}
                              </span>
                              <span className="font-semibold text-white truncate">{loc.name}</span>
                              <span className="text-[10px] font-mono text-[#ffd08a] flex-shrink-0">({count} shots)</span>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleCopyLocationArtPrompt(loc)}
                              className="px-2 py-1 rounded-lg bg-[#272040] hover:bg-[#372d59] border border-[#4c3f78] text-[10px] font-bold text-[#ffd08a] flex items-center gap-1 flex-shrink-0 transition"
                              title="Copy Art Prompt @RicksClips3000 cho bối cảnh này (tạo ảnh miễn phí ở Gemini/Bing)"
                            >
                              {copiedLocationId === loc.id ? <Check className="w-3 h-3 text-[#7ef4c2]" /> : <Copy className="w-3 h-3" />}
                              {copiedLocationId === loc.id ? 'Copied!' : 'Copy Art Prompt'}
                            </button>
                          </div>
                          <div className="flex items-center gap-1.5 flex-wrap text-[10px] font-mono text-[#9d92bf]">
                            <span>{loc.worldSpec.terrain}</span>
                            <span>·</span>
                            <span>{loc.worldSpec.backdrop}</span>
                            <div className="ml-auto flex items-center gap-1">
                              {(
                                [
                                  { slot: 'backgroundUrl', label: 'BG' },
                                  { slot: 'midgroundUrl', label: 'MG' },
                                  { slot: 'foregroundUrl', label: 'FG' },
                                ] as const
                              ).map(({ slot, label }) => {
                                const hasImg = Boolean(layers?.[slot]);
                                return (
                                  <label
                                    key={slot}
                                    className={`px-1.5 py-0.5 rounded cursor-pointer border transition ${
                                      hasImg
                                        ? 'bg-[#17403c] text-[#7ef4c2] border-[#2da89b]'
                                        : 'bg-[#1e1830] hover:bg-[#2a2244] text-[#c7bddf] border-[#3d335c]'
                                    }`}
                                    title={`Tải ảnh ${label} (PNG/JPG) cho 2.5D Parallax Plate`}
                                  >
                                    {hasImg ? `✓ ${label}` : `+ ${label}`}
                                    <input
                                      type="file"
                                      accept="image/png,image/jpeg,image/webp"
                                      className="hidden"
                                      onChange={(e) => {
                                        handleUploadLocationPlate(loc.id, slot, e.target.files?.[0] ?? null);
                                        e.target.value = '';
                                      }}
                                    />
                                  </label>
                                );
                              })}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 1-Frame WebGL Storyboard Grid */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <Layers className="w-4 h-4 text-[#ffae4a]" />
                    Bảng Phân Cảnh Multi-Camera ({manifest.scenes.length} shots · {manifest.totalDurationSec.toFixed(1)}s)
                  </h2>
                  <span className="text-xs text-[#b8aed0]">
                    Nhấn cảnh để xem trước · Regenerate Scene hoặc Upload Custom PNG trực tiếp vào cảnh
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
                  {manifest.scenes.map((sc) => {
                    const active = sc.sceneIndex === selectedSceneIdx;
                    const primaryPose = sc.actingCues[sc.actingCues.length - 1]?.pose || 'neutral';
                    const shotBadge = getFramingBadgeStyle(sc.framingPreset, sc.shotType);
                    const hasAction = (sc.actionActors?.length ?? 0) > 0;
                    const currentThumbMode = thumbModes[sc.sceneIndex] ?? 'peak';
                    return (
                      <div
                        key={sc.sceneIndex}
                        onClick={() => jumpToScene(sc.sceneIndex)}
                        className={`rounded-xl overflow-hidden border transition cursor-pointer bg-[#131020] flex flex-col ${
                          active
                            ? 'border-[#ffae4a] ring-2 ring-[#ffae4a]/40'
                            : 'border-[#2f2747] hover:border-[#53467d]'
                        }`}
                      >
                        <div className="relative aspect-[9/16] bg-black overflow-hidden">
                          {thumbnails[sc.sceneIndex] ? (
                            <img
                              src={thumbnails[sc.sceneIndex]}
                              alt={sc.title}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-xs text-gray-500">
                              Rendering WebGL...
                            </div>
                          )}
                          <span className="absolute top-2 left-2 text-[10px] font-bold font-mono px-2 py-0.5 rounded bg-black/75 text-[#ffd08a]">
                            #{sc.sceneIndex + 1} · {sc.durationSec.toFixed(1)}s
                          </span>
                          <span className={`absolute top-2 right-2 text-[9px] font-extrabold font-mono px-1.5 py-0.5 rounded ${shotBadge.className}`}>
                            {shotBadge.label}
                          </span>
                          <div className="absolute bottom-2 left-2 flex flex-wrap gap-1">
                            {sc.continuity === 'continue_from_prev' && (
                              <span className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#4c3014]/90 text-[#ffd08a] border border-[#ff9d42]/50">
                                CONT ↳
                              </span>
                            )}
                            {(sc.customSvgProp || sc.customPngUrl) && (
                              <span className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#143a36]/90 text-[#88ffe2] border border-[#2ca898]/50">
                                {sc.customPngUrl ? 'PNG Custom' : 'SVG Prop'}
                              </span>
                            )}
                            {sc.customBackdropUrl && (
                              <span className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#1b2e4d]/90 text-[#9bd4ff] border border-[#4a8be0]/50">
                                3D Backdrop
                              </span>
                            )}
                            {sc.customForegroundUrl && (
                              <span className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#3b1c4a]/90 text-[#eeb8ff] border border-[#a85ce0]/50">
                                FG Layer
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="p-2.5 space-y-2 flex-1 flex flex-col justify-between">
                          <div className="space-y-1.5">
                            <div className="text-[11px] font-semibold text-white line-clamp-2 leading-snug">
                              {sc.narrationText}
                            </div>

                            {/* Narrator (Silent) vs Dialogue (Lip-Sync: <Name>) badges */}
                            <div className="flex flex-wrap gap-1">
                              {(sc.speechSegments && sc.speechSegments.length > 0
                                ? sc.speechSegments
                                : [{ kind: 'narrator' as const, speakerCharacterId: null, text: sc.narrationText }]
                              ).map((seg, segIdx) => {
                                const spkName = seg.speakerCharacterId
                                  ? manifest.cast.find((c) => c.id === seg.speakerCharacterId)?.name ||
                                    seg.speakerCharacterId
                                  : null;
                                return seg.kind === 'dialogue' ? (
                                  <span
                                    key={segIdx}
                                    className="inline-flex items-center gap-1 text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#143746] text-[#8cf0ff] border border-[#2d88a8]/70"
                                  >
                                    <MessageSquareQuote className="w-2.5 h-2.5 flex-shrink-0" />
                                    DIALOGUE (Lip-Sync: {spkName || 'Char'})
                                  </span>
                                ) : (
                                  <span
                                    key={segIdx}
                                    className="inline-flex items-center text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#27203a] text-[#cfc4eb] border border-[#4a3e6b]"
                                  >
                                    NARRATOR (Silent)
                                  </span>
                                );
                              })}
                            </div>

                            {/* Location ID + Ambience bed + Foley SFX + microBeats badges */}
                            <div className="text-[9px] font-mono text-[#7ef4c2] truncate flex items-center gap-1">
                              <Volume2 className="w-2.5 h-2.5 flex-shrink-0" />
                              {sc.locationId ? `${sc.locationId} · ` : ''}
                              {sc.ambienceBed || 'eerie_house_drone'} · {(sc.sfxCues?.length ?? (sc.sfxCue ? 1 : 0))} SFX
                              {(sc.microBeats?.length ?? 0) > 0 ? ` · ${sc.microBeats!.length}µB` : ''}
                            </div>

                            <div className="text-[10px] font-mono text-[#a69bc4] truncate">
                              {sc.worldSpec.terrain} / {sc.worldSpec.backdrop}
                            </div>
                            <div className="text-[10px] font-mono text-[#ffd08a] truncate">
                              {hasAction
                                ? `actors: ${sc.actionActors!.map((a) => a.prefab).join(', ')}`
                                : `pose: ${primaryPose}`}
                            </div>
                          </div>

                          <div className="space-y-1.5">
                            {hasAction && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleToggleActionPreview(sc.sceneIndex);
                                }}
                                className="w-full py-1.5 rounded-lg bg-[#3c2419] hover:bg-[#523020] border border-[#a85832]/70 text-[10px] font-bold text-[#ffd2a6] flex items-center justify-center gap-1.5 transition"
                              >
                                <Zap className="w-3 h-3 text-[#ffae4a]" />
                                {currentThumbMode === 'peak' ? 'Preview: Start Frame' : 'Preview: Peak Action (eventAt)'}
                              </button>
                            )}

                            <button
                              type="button"
                              disabled={regenLoadingIdx === sc.sceneIndex}
                              onClick={(e) => {
                                e.stopPropagation();
                                handleRegenerateScene(sc.sceneIndex);
                              }}
                              className="w-full py-1.5 rounded-lg bg-[#27203d] hover:bg-[#392f59] disabled:opacity-50 text-[11px] font-bold text-[#ece5fa] flex items-center justify-center gap-1.5 transition"
                            >
                              <RefreshCw
                                className={`w-3 h-3 ${regenLoadingIdx === sc.sceneIndex ? 'animate-spin' : ''}`}
                              />
                              Regenerate Scene
                            </button>

                            <div className="grid grid-cols-3 gap-1">
                              <label
                                onClick={(e) => e.stopPropagation()}
                                title="Upload PNG Prop gắn trên bàn/sàn"
                                className="py-1.5 px-1 rounded-lg bg-[#1c2b36] hover:bg-[#243948] border border-[#2d4a5c] text-[9px] font-bold text-[#9be8ff] flex items-center justify-center gap-0.5 transition cursor-pointer"
                              >
                                <Upload className="w-2.5 h-2.5 flex-shrink-0" />
                                <span className="truncate">Prop</span>
                                <input
                                  type="file"
                                  accept="image/png"
                                  className="hidden"
                                  onChange={(e) =>
                                    handleUploadCustomPng(sc.sceneIndex, e.target.files?.[0] ?? null)
                                  }
                                />
                              </label>

                              <label
                                onClick={(e) => e.stopPropagation()}
                                title="Upload Hậu cảnh 3D Cyclorama (Illustrated Backdrop)"
                                className="py-1.5 px-1 rounded-lg bg-[#23203d] hover:bg-[#2f2b52] border border-[#48407a] text-[9px] font-bold text-[#d0c4ff] flex items-center justify-center gap-0.5 transition cursor-pointer"
                              >
                                <ImageIcon className="w-2.5 h-2.5 flex-shrink-0" />
                                <span className="truncate">BG</span>
                                <input
                                  type="file"
                                  accept="image/png,image/jpeg,image/webp"
                                  className="hidden"
                                  onChange={(e) =>
                                    handleUploadBackdropImage(sc.sceneIndex, e.target.files?.[0] ?? null)
                                  }
                                />
                              </label>

                              <label
                                onClick={(e) => e.stopPropagation()}
                                title="Upload Tiền cảnh 2.5D (Foreground Overlay PNG)"
                                className="py-1.5 px-1 rounded-lg bg-[#301e3b] hover:bg-[#412852] border border-[#673e82] text-[9px] font-bold text-[#f0c4ff] flex items-center justify-center gap-0.5 transition cursor-pointer"
                              >
                                <Layers className="w-2.5 h-2.5 flex-shrink-0" />
                                <span className="truncate">FG</span>
                                <input
                                  type="file"
                                  accept="image/png"
                                  className="hidden"
                                  onChange={(e) =>
                                    handleUploadForegroundPng(sc.sceneIndex, e.target.files?.[0] ?? null)
                                  }
                                />
                              </label>
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </section>
      </main>
    </div>
  );
};

export default StoryStudio25DPage;
