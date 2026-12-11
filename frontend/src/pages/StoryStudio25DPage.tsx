import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Header } from '../components/layout/Header';
import {
  RickClipsEngineV2,
  type EngineV2ExportProgress,
} from '../engine/RickClipsEngineV2';
import {
  buildFreeAiDirectorPromptV2,
  importDirectorV2JsonPipeline,
  runTwoStageDirectorPipeline,
  type PipelineProgressEvent,
} from '../ai/directorPipeline';
import {
  parseAndValidateStoryboardV2,
  type CameraMoveV2,
  type CastMemberV2,
  type FramingPresetV2,
  type StoryboardV2,
} from '../schema/storyboardV2';
import { renderCharacterPortraitDataURL } from '../engine25d/cutoutCharacter';
import type { CharacterDNASpec, PacingMode } from '../engine25d/types25d';
import {
  Sparkles,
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
  AlertTriangle,
  Volume2,
  Subtitles,
  MessageSquareQuote,
  Compass,
  Video,
  ShieldCheck,
  Clapperboard,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Wand2,
} from 'lucide-react';

const TAGGED_SCRIPT_TEMPLATE = `[BỐI CẢNH]: Phòng cấp cứu bệnh viện lúc 3 giờ sáng, ánh đèn huỳnh quang xanh lạnh, máy đo nhịp tim phát sáng giữa màn đêm.
[NHÂN VẬT]: Bác sĩ Hải (áo blouse trắng, đeo kính, ống nghe) | Y tá Linh (đồng phục xanh ngọc, cầm máy tính bảng)
[KỂ]: Đúng 3 giờ sáng tại phòng cấp cứu bệnh viện, hành lang tưởng như im ắng nhưng thực chất là khung giờ căng thẳng nhất trong ngày. (Hình: toàn cảnh phòng cấp cứu ánh đèn xanh | SFX: tiếng máy đo nhịp tim bíp nhẹ)
[KỂ]: Trên màn hình máy đo nhịp tim, nhịp sinh học của cơ thể người rơi xuống mức thấp nhất khiến hàng loạt ca nguy kịch ập đến cùng lúc. (Hình: macro máy đo nhịp tim nhấp nháy | SFX: nhịp tim nhanh)
[THOẠI - Bác sĩ Hải]: "Chuẩn bị máy sốc điện ngay, nhịp tim bệnh nhân giường số ba vừa vọt lên 142 rồi!" (Hình: cận mặt bác sĩ Hải căng thẳng | SFX: tiếng còi báo động)
[THOẠI - Y tá Linh]: "Em đã nạp sẵn máy rồi bác sĩ, huyết áp đang tụt rất nhanh!" (Hình: cận mặt y tá Linh vội vã | SFX: bước chân gấp)
[KỂ]: Chỉ trong mười lăm phút sinh tử giữa ca trực đêm, bảng đếm số ca cấp cứu nhảy vọt không ngừng nghỉ. (Hình: macro bảng đếm số ca cấp cứu | SFX: tiếng lật bảng cơ học)
[KỂ]: Bước ra hành lang hồi sức khi kim đồng hồ nhích qua 3 giờ 30, ánh đèn lạnh hắt dài bóng của những người gác đêm thầm lặng. (Hình: hành lang hồi sức có đồng hồ 3 giờ sáng | SFX: tiếng đồng hồ tích tắc)
[THOẠI - Bác sĩ Hải]: "Qua cơn nguy kịch rồi. Ba giờ sáng không đáng sợ vì ma quỷ, mà vì mỗi giây trễ đều đổi bằng một mạng người." (Hình: cận mặt bác sĩ Hải thở phào | SFX: tiếng thở nhẹ)`;

export const SCRIPT_PRESETS: Array<{
  id: string;
  label: string;
  badge: string;
  defaultPacing: PacingMode;
  script: string;
}> = [
  {
    id: 'test_a_folk_horror_vn',
    label: 'Test A · Truyện Ma Dân Gian (Nhà Gỗ, Bàn Thờ, Đèn Dầu, Bà Lão)',
    badge: 'V2 Horror · Dialogue',
    defaultPacing: 'slow_dread',
    script: `Đêm mưa gió tầm tã cuối làng, Minh bước qua bậc cửa gian nhà gỗ cổ bỏ hoang từ nhiều năm trước.
Tiếng mưa rơi nặng hạt trên mái ngói rêu phong, luồng gió lạnh len qua khe cửa gỗ mục làm cậu khẽ rùng mình.
Bước sâu vào gian chính tối om, trước mắt Minh hiện ra chiếc bàn thờ tổ tiên phủ đầy bụi mạng nhện.
Ngọn đèn dầu cũ kỹ đặt bên góc bàn thờ bỗng cháy lập lòe, hắt thứ ánh sáng vàng vọt lên tấm ảnh thờ mờ đục.
Minh nheo mắt tiến lại gần, cảm giác như có ai đó vẫn đang lặng lẽ dõi theo từng bước chân của mình trong căn phòng kín.
Bất chợt cánh cửa gỗ phía sau kẹt mở chậm rãi, không gian lạnh toát khiến làn khói nhang mỏng cuộn ngược lại.
Bà Lão hàng xóm mặc áo bà ba tối màu xuất hiện ngay ngưỡng cửa, giọng khàn đặc thì thầm: "Đừng bao giờ nhìn thẳng vào đôi mắt trên tấm ảnh thờ sau nửa đêm!"
Minh giật mình quay phắt lại, trán lấm tấm mồ hôi lạnh hỏi gấp: "Bà ơi, rốt cuộc chuyện gì đã xảy ra trong gian nhà gỗ này vậy?"
Ngoài hiên sấm rền vang dội, ánh chớp xanh lóe qua khung cửa sổ làm bóng chiếc bàn thờ đổ dài trên vách gỗ.
Bà Lão hạ thấp ngọn đèn dầu, ánh mắt đầy hoảng sợ nhìn về phía tấm ảnh cổ phía sau lưng Minh.
Bà Lão run rẩy khẽ nói: "Chạy ngay ra khỏi đây đi Minh, ngọn đèn dầu vừa tắt một nửa nghĩa là nó sắp tỉnh dậy rồi!"`,
  },
  {
    id: 'test_b_rick_clips_traffic',
    label: 'Test B · Giải Thích Rick Clips: Sóng Ma Giao Thông (Thành Phố · Xe · Bảng Đếm · 20+ Beats)',
    badge: 'V2 Explainer · 20+ Beats',
    defaultPacing: 'fast_viral',
    script: `Bạn đã bao giờ thắc mắc vì sao cao tốc thành phố bỗng kẹt cứng hàng cây số dù phía trước chẳng hề có tai nạn nào không?
Các nhà vật lý gọi hiện tượng kỳ lạ này là "sóng ma giao thông", một chuỗi phản ứng dây chuyền cực kỳ khó chịu trên đường lớn.
Hãy tưởng tượng một buổi sáng đẹp trời trên đại lộ đông đúc, hàng trăm chiếc ô tô nối đuôi nhau lao đi đều đặn với tốc độ ổn định.
Trên bảng đếm số cơ học khổng lồ bên đường, lưu lượng xe chạy qua mỗi phút đang giữ nhịp mượt mà từng con số một.
Bây giờ hãy nhìn vào bên trong khoang lái của chiếc xe đi đầu, nơi anh Tài Xế đang tập trung xoay vô lăng giữ làn đường.
Chỉ vì một chiếc xe khác tạt ngang bất ngờ, anh Tài Xế giật mình đạp phanh nhẹ đúng nửa giây để giữ khoảng cách an toàn.
Anh Tài Xế nhíu mày lẩm bẩm trong buồng lái: "Ủa, mới nhấp thắng có chút xíu mà sao phía sau còi inh ỏi hết vậy?"
Chính cú đạp phanh chưa tới một giây đó đã buộc xe thứ hai phải thắng gấp hơn, và xe thứ ba phải thắng mạnh hơn nữa!
Nhìn từ ban công tòa nhà văn phòng cao tầng nhìn xuống đại lộ, cả dòng xe dài bất ngờ co cụm lại thành một nút thắt đỏ rực.
Chiếc bảng đếm số cơ học lập tức nhảy số điên cuồng, tốc độ trung bình tụt từ tám mươi xuống thẳng con số không tròn trĩnh!
Điều điên rồ nhất là làn sóng dừng xe này không đứng yên, mà lan ngược về phía sau với vận tốc hai mươi kilômét mỗi giờ.
Ngay cả khi chiếc xe đầu tiên đã phóng đi xa tít tắp, hàng trăm tài xế phía sau vẫn phải chôn chân suốt nửa tiếng đồng hồ.
Chuyên gia trên ban công chỉ tay xuống dòng xe tắc nghẽn giải thích: "Chỉ cần một người giữ khoảng cách đều, cả làn sóng ma sẽ tan biến!"
Vì vậy lần tới khi lái xe ngoài cao tốc, giữ đều chân ga không chỉ giúp bạn đỡ mệt, mà còn cứu cả thành phố khỏi cơn kẹt xe vô hình.`,
  },
  {
    id: 'test_c_er_3am_diorama',
    label: 'Test C · Phòng Cấp Cứu Lúc 3h Sáng (2.5D Diorama Thuần Code · Thẻ [KỂ]/[THOẠI])',
    badge: 'V2 Diorama · Tagged',
    defaultPacing: 'balanced',
    script: TAGGED_SCRIPT_TEMPLATE,
  },
  {
    id: 'historical_vn',
    label: 'Lịch sử Việt Nam / Đại Việt 1077',
    badge: 'Historical · V2',
    defaultPacing: 'fast_viral',
    script: `Năm 1077, ba mươi vạn quân Tống ào ạt áp sát bờ bắc sông Như Nguyệt với tham vọng nuốt trọn Đại Việt.
Trong đại điện gỗ lim rực ánh đuốc, Thái úy Lý Thường Kiệt bình tĩnh trải rộng tấm bản đồ phòng tuyến dài trăm dặm.
Sứ giả phương Bắc bước tới trước bậc thềm, giọng ngạo mạn đe dọa san phẳng kinh thành Thăng Long nếu không quy hàng.
Quân sư Đại Việt trầm ngâm nhìn dòng nước xiết, lo ngại lương thảo quân địch vẫn còn chất đầy bên kia bờ sông.
Lý Thường Kiệt khẽ mỉm cười, chỉ tay vào hàng nghìn cọc tre vót nhọn và chiến thuyền giấu kín sau rặng lau sậy.
Ông cất giọng đanh thép trước ba quân: "Sông núi nước Nam vua Nam ở, tuyệt đối không nhường một tấc đất nào!"
Giữa đêm sương mù mịt, từ trong ngôi đền cổ bên sông bỗng vang lên bài thơ thần Nam Quốc Sơn Hà hào hùng!
Quân Tống kinh hoàng rúng động, tưởng trời đất đang giáng cơn thịnh nộ xuống đại doanh của chúng.
Ngay khoảnh khắc địch rối loạn, Lý Thường Kiệt vung kiếm phát lệnh tổng phản công vượt sông trong đêm, viết nên trang sử chói lọi.`,
  },
  {
    id: 'science_space',
    label: 'Khoa học / Vũ trụ — Chân Trời Sự Kiện Lỗ Đen',
    badge: 'Science · V2',
    defaultPacing: 'fast_viral',
    script: `Điều gì thực sự xảy ra nếu phi hành gia vô tình trôi qua chân trời sự kiện của một lỗ đen siêu khối lượng?
Trong phòng thí nghiệm không gian rực ánh đèn xanh lạnh, Tiến sĩ Minh kích hoạt màn hình mô phỏng trường hấp dẫn cực đại.
Phi hành gia Lan kiểm tra mũ kính không gian, nhìn thấy hành tinh khí khổng lồ đang bị xé toạc thành dải sáng ngoài cửa kính.
Tiến sĩ Minh chỉ tay vào bảng đồng hồ thời gian đang quay chậm bất thường: "Nhìn kìa, một giờ ở đó bằng cả chục năm trên Trái Đất!"
Tại ranh giới tử thần này, trọng lực mạnh đến mức ngay cả tia sáng cũng không thể nào thoát ra ngoài không gian.
Bất chợt con tàu rung lắc dữ dội, lực thủy triều hấp dẫn bắt đầu kéo giãn mọi vật thể tiến quá gần lõi hố đen.
Phi hành gia Lan giữ chặt cần điều khiển, hô lớn qua bộ đàm: "Kích hoạt động cơ đẩy lượng tử ngay lập tức!"
Luồng năng lượng xanh tím bùng sáng rực rỡ giữa tinh vân, đẩy cả phi hành đoàn thoát khỏi vòng xoáy tử thần trong gang tấc.`,
  },
  {
    id: 'maritime_ocean',
    label: 'Hàng Hải / Đại Dương — Con Tàu Đêm Sương Mù',
    badge: 'Maritime · V2',
    defaultPacing: 'balanced',
    script: `Giữa đêm Đại Tây Dương lạnh buốt không một gợn sóng, con tàu khổng lồ bốn ống khói lặng lẽ rẽ màn nước đen thẫm.
Trên đài quan sát cao chót vót, thủy thủ trực canh nheo mắt nhìn vào lớp sương mù dày đặc mà không có ống nhòm.
Dưới boong máy sáng rực ánh đèn vàng, những cỗ máy hơi nước khổng lồ vẫn gầm vang đều đặn đẩy con tàu lao về phía trước.
Bỗng phía chân trời mờ ảo hiện lên một khối núi băng khổng lồ cao hơn cả mũi tàu chỉ cách vài trăm mét!
Thủy thủ giật chuông đồng ba hồi liên tiếp, hét lớn qua ống nói: "Băng trôi ngay chính diện! Bẻ hết lái sang trái!"
Thuyền trưởng lập tức kéo cần điện báo xuống buồng máy, ra lệnh đảo ngược động cơ hết công suất trong tuyệt vọng.
Nhưng quán tính hàng chục nghìn tấn thép là quá lớn, mạn phải con tàu cọ mạnh vào lớp băng sắc lạnh tóe tia lửa.
Chỉ trong vài giây ngắn ngủi, tiếng thép rách trầm đục dưới mực nước đã định đoạt số phận của con tàu huyền thoại.`,
  },
];

function castMemberToPortraitDna(ch: CastMemberV2): CharacterDNASpec {
  const outfitMap: Record<CastMemberV2['outfitStyle'], CharacterDNASpec['outfitStyle']> = {
    traditional_ao_ba_ba: 'historical_tunic',
    casual_street: 'casual_street',
    historical_tunic: 'historical_tunic',
    modern_suit: 'modern_suit',
    sailor_uniform: 'armor_uniform',
    lab_coat: 'lab_coat',
    armor_uniform: 'armor_uniform',
    worker_vest: 'worker_vest',
    judge_robe: 'historical_tunic',
    hooded_cloak: 'historical_tunic',
  };
  const roleMap: Record<CastMemberV2['role'], CharacterDNASpec['role']> = {
    protagonist: 'protagonist',
    antagonist: 'antagonist',
    mentor: 'mentor',
    supporting: 'mentor',
  };
  const heldPropMap: Partial<Record<CastMemberV2['heldProp'], CharacterDNASpec['heldProp']>> = {
    flashlight: 'lantern',
    stethoscope: 'none',
    key: 'none',
  };
  return {
    id: ch.id,
    name: ch.name,
    role: roleMap[ch.role] || 'protagonist',
    entityType: ch.entityType || 'human',
    bodyBuild: ch.bodyBuild || 'average',
    skinTone: ch.skinTone || '#F0C29B',
    hairStyle: ch.hairStyle || 'short',
    hairColor: ch.hairColor || '#231B1E',
    facialHair: ch.facialHair || 'none',
    headgear: ch.headgear || 'none',
    outfitStyle: outfitMap[ch.outfitStyle] || 'casual_street',
    primaryColor: ch.primaryColor || '#3B4C59',
    secondaryColor: ch.secondaryColor || '#E5DCCB',
    accentColor: ch.accentColor || '#D98A3C',
    heldProp: heldPropMap[ch.heldProp] ?? (ch.heldProp as CharacterDNASpec['heldProp']) ?? 'none',
    rimLightColor: '#FFD08A',
  };
}

function getFramingBadge(framing: FramingPresetV2): { label: string; className: string } {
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
    default:
      return { label: 'SHOT', className: 'bg-[#2a2448]/90 text-[#d9cff7] border border-[#6a5ca8]/60' };
  }
}

function getCameraMoveLabel(move: CameraMoveV2): string {
  switch (move) {
    case 'smooth_fly_pan':
      return 'FLY_PAN';
    case 'whip_pan':
      return 'WHIP_PAN';
    case 'dolly_through':
      return 'DOLLY_THRU';
    case 'tracking_follow':
      return 'TRACKING';
    case 'punch_zoom':
      return 'PUNCH_ZOOM';
    case 'orbit':
      return 'ORBIT';
    case 'dolly_in':
      return 'DOLLY_IN';
    case 'static_drift':
    default:
      return 'DRIFT';
  }
}

declare global {
  interface Window {
    __STORY_25D_HARNESS__?: {
      loadStoryboardV2: (raw: unknown) => Promise<{ thumbnails: number; castCount: number; beatsCount: number; zonesCount: number }>;
      renderFrameToPng: (frameIndex: number) => string;
      exportMp4ToUrl: (uploadUrl: string) => Promise<{
        ok: boolean;
        size: number;
        totalFrames: number;
        durationSec: number;
        codecUsed: string;
        renderSeconds: number;
        peakMemoryMb: number;
        totalBeats: number;
        zonesCount: number;
      }>;
    };
    __E2E_V2_STORYBOARD__?: StoryboardV2 | null;
    __LAST_WEB_EXPORTED_MP4__?: {
      blob: Blob;
      url: string;
      fileSizeBytes: number;
      totalFrames: number;
      durationSec: number;
      codecUsed: string;
      renderSeconds: number;
      peakMemoryMb: number;
      totalBeats: number;
      zonesCount: number;
    };
  }
}

const PIPELINE_STAGES: Array<{ id: PipelineProgressEvent['stage']; label: string }> = [
  { id: 'outline', label: '1. Outline' },
  { id: 'beats_batch', label: '2. Beats Batch' },
  { id: 'validate', label: '3. Semantic Check' },
  { id: 'audio', label: '4. SSE Audio RMS' },
  { id: 'done', label: '5. WebGL Ready' },
];

export const StoryStudio25DPage: React.FC = () => {
  const [scriptText, setScriptText] = useState<string>(SCRIPT_PRESETS[0].script);
  const [pacingMode, setPacingMode] = useState<PacingMode>('slow_dread');
  const [synthesizeAudio, setSynthesizeAudio] = useState<boolean>(true);
  const [showCaptions, setShowCaptions] = useState<boolean>(true);
  const [activeTab, setActiveTab] = useState<'auto' | 'free_bridge'>('auto');

  // Optional direct API keys & Script Format Helper state
  const [showFormatGuide, setShowFormatGuide] = useState<boolean>(false);
  const [showLlmConfig, setShowLlmConfig] = useState<boolean>(false);
  const [geminiKey, setGeminiKey] = useState<string>('');
  const [openaiKey, setOpenaiKey] = useState<string>('');
  const [ollamaUrl, setOllamaUrl] = useState<string>('');

  // Free AI Bridge (0đ — Copy Prompt V2 -> Paste JSON V2 or legacy V1)
  const [pastedJson, setPastedJson] = useState<string>('');
  const [copiedPrompt, setCopiedPrompt] = useState<boolean>(false);
  const [semanticWarnings, setSemanticWarnings] = useState<string[]>([]);

  // Engine V2 Storyboard state
  const [storyboard, setStoryboard] = useState<StoryboardV2 | null>(null);
  const [ttsEngineUsed, setTtsEngineUsed] = useState<string>('none');
  const [audioMetaSummary, setAudioMetaSummary] = useState<{
    lockedVoice?: string;
    narratorBeats?: number;
    dialogueBeats?: number;
    sfxEvents?: number;
    integratedLufs?: number;
    truePeakDbtp?: number;
  } | null>(null);
  const [thumbnails, setThumbnails] = useState<Record<number, string>>({});
  const [selectedBeatIdx, setSelectedBeatIdx] = useState<number>(0);

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [pipelineProgress, setPipelineProgress] = useState<PipelineProgressEvent | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>(
    'Engine V2 (Rick Clips Standard) đang sẵn sàng! Chọn Test A / Test B hoặc dán kịch bản tiếng Việt để sinh 20–32 Visual Beats liền mạch.'
  );

  // Live preview & MP4 export state
  const previewCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const engineRef = useRef<RickClipsEngineV2 | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);

  const [previewFrame, setPreviewFrame] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [exportProgress, setExportProgress] = useState<EngineV2ExportProgress | null>(null);
  const [lastExportInfo, setLastExportInfo] = useState<string>('');

  const latestStoryboardRef = useRef<StoryboardV2 | null>(null);
  useEffect(() => {
    latestStoryboardRef.current = storyboard;
    window.__E2E_V2_STORYBOARD__ = storyboard;
  }, [storyboard]);

  const castPortraits = useMemo(() => {
    if (!storyboard) return {};
    const out: Record<string, string> = {};
    for (const c of storyboard.cast) {
      out[c.id] = renderCharacterPortraitDataURL(castMemberToPortraitDna(c), 'neutral');
    }
    return out;
  }, [storyboard?.storyId, storyboard?.cast]);

  // Sync Kinetic Captions toggle cleanly into live WebGL preview & export engine
  useEffect(() => {
    const engine = engineRef.current;
    if (!engine) return;
    engine.setShowCaptions(showCaptions);
    const cur = latestStoryboardRef.current;
    if (cur) {
      const updated: StoryboardV2 = { ...cur, showCaptions };
      latestStoryboardRef.current = updated;
      engine.renderGlobalFrame(updated, previewFrame);
    }
  }, [showCaptions]);

  const renderAllBeatThumbnails = async (sb: StoryboardV2) => {
    const engine = engineRef.current;
    if (!engine) return;
    await engine.loadStoryboard(sb);
    const nextThumbs: Record<number, string> = {};
    for (let i = 0; i < sb.beats.length; i++) {
      nextThumbs[i] = engine.renderBeatThumbnail(sb, i);
      if (i % 4 === 3) {
        await new Promise((r) => setTimeout(r, 0));
      }
    }
    setThumbnails(nextThumbs);
    setSelectedBeatIdx(0);
    setPreviewFrame(0);
    engine.renderGlobalFrame(sb, 0);
  };

  // Mount single reusable RickClipsEngineV2 instance (M3 8GB RAM discipline)
  useEffect(() => {
    const canvas = previewCanvasRef.current;
    if (!canvas) return;
    const engine = new RickClipsEngineV2(canvas, 1080, 1920);
    engineRef.current = engine;

    window.__STORY_25D_HARNESS__ = {
      loadStoryboardV2: async (raw: unknown) => {
        const checked = parseAndValidateStoryboardV2(raw);
        const sb: StoryboardV2 = { ...checked.storyboard, showCaptions };
        latestStoryboardRef.current = sb;
        setStoryboard(sb);
        setTtsEngineUsed(sb.ttsEngineUsed || 'none');
        await engine.loadStoryboard(sb);
        const thumbs: Record<number, string> = {};
        for (let i = 0; i < sb.beats.length; i++) {
          thumbs[i] = engine.renderBeatThumbnail(sb, i);
        }
        setThumbnails(thumbs);
        engine.renderGlobalFrame(sb, 0);
        return {
          thumbnails: Object.keys(thumbs).length,
          castCount: sb.cast.length,
          beatsCount: sb.beats.length,
          zonesCount: sb.world.zones.length,
        };
      },
      renderFrameToPng: (frameIndex: number) => {
        const cur = latestStoryboardRef.current;
        if (!cur) throw new Error('No StoryboardV2 loaded in harness');
        engine.renderGlobalFrame(cur, frameIndex);
        return engine.outputCanvas.toDataURL('image/png');
      },
      exportMp4ToUrl: async (uploadUrl: string) => {
        const cur = latestStoryboardRef.current;
        if (!cur) throw new Error('No StoryboardV2 loaded in harness');
        const res = await engine.exportMP4(cur);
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
          totalBeats: res.totalBeats,
          zonesCount: res.zonesCount,
        };
      },
    };

    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      delete window.__STORY_25D_HARNESS__;
      window.__E2E_V2_STORYBOARD__ = null;
      engine.dispose();
      engineRef.current = null;
    };
  }, []);

  const applyPipelineResult = async (
    nextSb: StoryboardV2,
    warnings: string[],
    audioMeta: Record<string, any> | null,
    usedEngine: string
  ) => {
    const sbWithCaptions: StoryboardV2 = { ...nextSb, showCaptions };
    setSemanticWarnings(warnings);
    setTtsEngineUsed(usedEngine);

    const narratorBeats = sbWithCaptions.beats.filter((b) => b.speech.mode === 'narrator').length;
    const dialogueBeats = sbWithCaptions.beats.filter((b) => b.speech.mode === 'dialogue').length;
    setAudioMetaSummary({
      lockedVoice: audioMeta?.locked_voice || sbWithCaptions.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
      narratorBeats,
      dialogueBeats,
      sfxEvents: audioMeta?.sfx_events_placed,
      integratedLufs: audioMeta?.integrated_lufs,
      truePeakDbtp: audioMeta?.true_peak_dbtp,
    });

    setStoryboard(sbWithCaptions);
    latestStoryboardRef.current = sbWithCaptions;
    setStatusMessage(
      `Đang dựng Thế giới 3D Liên hoàn (${sbWithCaptions.world.zones.length} zones) & kết xuất ${sbWithCaptions.beats.length} Visual Beats...`
    );
    await renderAllBeatThumbnails(sbWithCaptions);
    setStatusMessage(
      `Sẵn sàng! ${sbWithCaptions.beats.length} Visual Beats (${sbWithCaptions.totalDurationSec.toFixed(1)}s · ${sbWithCaptions.world.zones.length} Zones · ${narratorBeats} Narrator / ${dialogueBeats} Dialogue) · TTS: ${usedEngine}`
    );
  };

  const handleGenerateStoryboard = async () => {
    if (!scriptText.trim() || scriptText.trim().length < 10) {
      setStatusMessage('Vui lòng nhập kịch bản tiếng Việt ít nhất 10 ký tự.');
      return;
    }
    setIsGenerating(true);
    setIsPlaying(false);
    setSemanticWarnings([]);
    setLastExportInfo('');
    audioRef.current?.pause();
    setPipelineProgress({
      stage: 'outline',
      percent: 5,
      message: 'Khởi chạy Two-Stage Director Pipeline (Outline → Beats Batch → SSE Audio RMS)...',
    });

    try {
      const res = await runTwoStageDirectorPipeline({
        scriptText,
        targetDurationSec: 55,
        pacingMode,
        synthesizeAudio,
        geminiApiKey: geminiKey.trim() || null,
        openaiApiKey: openaiKey.trim() || null,
        ollamaUrl: ollamaUrl.trim() || null,
        batchSize: 6,
        onProgress: (ev) => {
          setPipelineProgress(ev);
          setStatusMessage(ev.message);
        },
      });
      await applyPipelineResult(res.storyboard, res.warnings, res.audioMeta, res.ttsEngineUsed);
    } catch (err: any) {
      setStatusMessage(`Lỗi Two-Stage Pipeline V2: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleCopyDirectorPrompt = async () => {
    const prompt = buildFreeAiDirectorPromptV2(scriptText, pacingMode);
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedPrompt(true);
      setStatusMessage(
        'Đã copy Director Prompt V2! Dán vào Gemini / Claude / ChatGPT miễn phí, rồi dán JSON V2 (hoặc JSON V1 cũ) vào ô Import.'
      );
      setTimeout(() => setCopiedPrompt(false), 2600);
    } catch {
      setStatusMessage('Trình duyệt chặn clipboard tự động — vui lòng copy thủ công.');
    }
  };

  const handleImportDirectorJson = async () => {
    if (!pastedJson.trim()) {
      setStatusMessage('Vui lòng dán JSON V2 (hoặc JSON V1 cũ) từ Gemini / Claude / ChatGPT vào ô Import.');
      return;
    }
    setIsGenerating(true);
    setIsPlaying(false);
    setSemanticWarnings([]);
    setLastExportInfo('');
    audioRef.current?.pause();

    try {
      const res = await importDirectorV2JsonPipeline({
        rawJsonText: pastedJson,
        pacingMode,
        synthesizeAudio,
        onProgress: (ev) => {
          setPipelineProgress(ev);
          setStatusMessage(ev.message);
        },
      });
      await applyPipelineResult(res.storyboard, res.warnings, res.audioMeta, res.ttsEngineUsed);
    } catch (err: any) {
      setStatusMessage(`Lỗi Import JSON V2/V1: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const jumpToBeat = (idx: number) => {
    if (!storyboard || !engineRef.current) return;
    const beat = storyboard.beats[idx];
    if (!beat) return;
    const sampleFrame = Math.min(
      Math.max(0, beat.endFrame - 1),
      Math.floor(beat.startFrame + (beat.endFrame - beat.startFrame) * 0.5)
    );
    setSelectedBeatIdx(idx);
    setPreviewFrame(sampleFrame);
    engineRef.current.renderGlobalFrame(storyboard, sampleFrame);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = sampleFrame / (storyboard.fps || 30);
    }
  };

  const scrubFrame = (f: number) => {
    if (!storyboard || !engineRef.current) return;
    const clamped = Math.max(0, Math.min(Math.max(0, storyboard.totalFrames - 1), f));
    setPreviewFrame(clamped);
    engineRef.current.renderGlobalFrame(storyboard, clamped);
    const fps = storyboard.fps || 30;
    const tSec = clamped / fps;
    const foundIdx = storyboard.beats.findIndex((b) => tSec >= b.startSec && tSec < b.endSec);
    if (foundIdx >= 0) setSelectedBeatIdx(foundIdx);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = tSec;
    }
  };

  const togglePlay = async () => {
    if (!storyboard || !engineRef.current) return;
    if (isPlaying) {
      setIsPlaying(false);
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      audioRef.current?.pause();
      return;
    }
    const fps = storyboard.fps || 30;
    const startF = previewFrame >= storyboard.totalFrames - 2 ? 0 : previewFrame;
    const audio = audioRef.current;
    if (audio && storyboard.audioUrl) {
      audio.currentTime = startF / fps;
      try {
        await audio.play();
      } catch {
        // fallback to wall clock
      }
    }
    setIsPlaying(true);
    const wall0 = performance.now() - (startF / fps) * 1000;
    const tick = () => {
      const sb = latestStoryboardRef.current;
      if (!sb || !engineRef.current) return;
      const tSec =
        audio && sb.audioUrl && !audio.paused
          ? audio.currentTime
          : (performance.now() - wall0) / 1000;
      const f = Math.min(Math.max(0, sb.totalFrames - 1), Math.floor(tSec * fps));
      setPreviewFrame(f);
      engineRef.current.renderGlobalFrame(sb, f);
      const bIdx = sb.beats.findIndex((b) => tSec >= b.startSec && tSec < b.endSec);
      if (bIdx >= 0) setSelectedBeatIdx(bIdx);
      if (f >= sb.totalFrames - 1) {
        setIsPlaying(false);
        audio?.pause();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const handleExportMP4 = async () => {
    if (!storyboard || !engineRef.current || isExporting) return;
    setIsExporting(true);
    setIsPlaying(false);
    audioRef.current?.pause();
    setLastExportInfo('');

    try {
      const exportSb: StoryboardV2 = { ...storyboard, showCaptions };
      engineRef.current.setShowCaptions(showCaptions);
      const res = await engineRef.current.exportMP4(exportSb, (ev) => {
        setExportProgress(ev);
      });
      const url = URL.createObjectURL(res.blob);
      window.__LAST_WEB_EXPORTED_MP4__ = {
        blob: res.blob,
        url,
        fileSizeBytes: res.fileSizeBytes,
        totalFrames: res.totalFrames,
        durationSec: res.durationSec,
        codecUsed: res.codecUsed,
        renderSeconds: res.renderSeconds,
        peakMemoryMb: res.peakMemoryMb,
        totalBeats: res.totalBeats,
        zonesCount: res.zonesCount,
      };
      const a = document.createElement('a');
      a.href = url;
      a.download = `${storyboard.storyId}_v2.mp4`;
      a.click();
      // Persist non-blocking copy to Dashboard Unified Video Library
      try {
        const fd = new FormData();
        fd.append('file', res.blob, `${storyboard.storyId}_v2.mp4`);
        fd.append('storyId', storyboard.storyId || 'story_25d');
        fetch('/api/v1/dashboard/videos/save-25d', { method: 'POST', body: fd }).catch(() => {});
      } catch {
        // Non-fatal background library save
      }
      setLastExportInfo(
        `Xuất MP4 V2 thành công ${(res.fileSizeBytes / (1024 * 1024)).toFixed(2)} MB (${res.totalFrames} frames · ${res.durationSec.toFixed(1)}s · ${res.totalBeats} beats / ${res.zonesCount} zones · ${res.codecUsed}) trong ${res.renderSeconds}s · Peak RAM: ${res.peakMemoryMb} MB`
      );
    } catch (err: any) {
      setLastExportInfo(`Lỗi xuất MP4 V2: ${err?.message || String(err)}`);
    } finally {
      setIsExporting(false);
    }
  };

  const activeStageIdx = pipelineProgress
    ? PIPELINE_STAGES.findIndex((s) => s.id === pipelineProgress.stage)
    : -1;

  return (
    <div className="min-h-screen bg-[#120f1c] text-[#f5efe6] font-sans flex flex-col">
      <Header />
      {storyboard?.audioUrl && <audio ref={audioRef} src={storyboard.audioUrl} preload="auto" />}

      <main className="max-w-[1560px] w-full mx-auto px-5 py-6 grid grid-cols-1 xl:grid-cols-12 gap-6 flex-1">
        {/* LEFT COLUMN: Script Input, Free AI Bridge V2 (0đ), SSE Progress & Live 9:16 WebGL Player */}
        <section className="xl:col-span-4 space-y-5">
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider px-2.5 py-1 rounded bg-[#ffae4a]/20 text-[#ffd08a]">
                  <Clapperboard className="w-3.5 h-3.5" /> Engine V2 · Rick Clips Standard (Default)
                </span>
                <h1 className="text-lg font-bold text-white mt-1.5">
                  Multi-Zone 3D · 20–32 Beats · Khóa Lip-Sync RMS
                </h1>
              </div>
            </div>

            {/* Mode Switcher: Two-Stage Auto vs Free AI Bridge V2/V1 (0đ) */}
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
                Two-Stage V2 (Auto / API)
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
                Free AI Bridge (V2 / V1)
              </button>
            </div>

            {/* Multi-Genre Presets (Test A & Test B first, plus Historical, Science, Maritime) */}
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-[#b8aed0]">
                Kịch bản mẫu đa chủ đề (không giới hạn 13 cảnh):
              </div>
              <div className="grid grid-cols-1 gap-1.5">
                {SCRIPT_PRESETS.map((p, idx) => (
                  <button
                    key={p.id}
                    data-testid={`preset-btn-${idx}`}
                    onClick={() => {
                      setScriptText(p.script);
                      setPacingMode(p.defaultPacing);
                    }}
                    className="text-left px-3 py-2 rounded-xl bg-[#251f38] hover:bg-[#31294b] border border-[#3b3259] flex items-center justify-between gap-2 transition"
                  >
                    <span className="text-xs font-semibold text-white truncate">{p.label}</span>
                    <span
                      className={`text-[10px] font-mono px-2 py-0.5 rounded flex-shrink-0 ${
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
                    { id: 'fast_viral', label: 'Fast Viral', sub: '1.5–2.5s · +6%' },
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

            {/* Script Textarea + Collapsible Dual-Mode Format Guide & Insert Template Button */}
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <label className="text-xs font-semibold text-[#b8aed0]">
                  Kịch bản tiếng Việt (Văn xuôi tự do hoặc Thẻ chuẩn):
                </label>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="btn-toggle-format-guide"
                    onClick={() => setShowFormatGuide((v) => !v)}
                    className="px-2 py-1 rounded-lg bg-[#251f38] hover:bg-[#332b4d] border border-[#433966] text-[10px] font-bold text-[#9be8ff] flex items-center gap-1 transition"
                  >
                    <BookOpen className="w-3 h-3" />
                    Hướng dẫn thẻ
                    {showFormatGuide ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                  </button>
                  <button
                    type="button"
                    data-testid="btn-insert-tagged-template"
                    onClick={() => {
                      setScriptText(TAGGED_SCRIPT_TEMPLATE);
                      setPacingMode('balanced');
                      setShowFormatGuide(true);
                    }}
                    className="px-2 py-1 rounded-lg bg-[#ffae4a]/20 hover:bg-[#ffae4a]/30 border border-[#ffae4a]/50 text-[10px] font-bold text-[#ffd08a] flex items-center gap-1 transition"
                  >
                    <Wand2 className="w-3 h-3" />
                    Chèn mẫu kịch bản chuẩn
                  </button>
                </div>
              </div>

              {showFormatGuide && (
                <div
                  data-testid="script-format-guide"
                  className="rounded-xl bg-[#131020] border border-[#3a305c] p-3 text-[11px] space-y-1.5 text-[#d9d0f2]"
                >
                  <div className="font-bold text-[#ffd08a]">
                    Hỗ trợ nhập văn xuôi tự do HOẶC 4 thẻ hướng dẫn nhẹ (ưu tiên tuân thủ 100%):
                  </div>
                  <div className="font-mono text-[10px] space-y-1 text-[#b7add0]">
                    <div><span className="text-[#88ffe2]">[BỐI CẢNH]:</span> Mô tả không gian (tự dựng 2.5D Diorama nếu là bối cảnh lạ)</div>
                    <div><span className="text-[#88ffe2]">[NHÂN VẬT]:</span> Tên (trang phục, đạo cụ) | Tên 2 (...)</div>
                    <div><span className="text-[#ffd08a]">[KỂ]:</span> Lời dẫn chuyện → Khóa cứng miệng khép 100% (`lipSyncTargetId = null`)</div>
                    <div><span className="text-[#9be8ff]">[THOẠI - Tên]:</span> Lời thoại → Khóa lip-sync RMS & ép góc máy cận mặt người nói</div>
                    <div><span className="text-[#ffb5f4]">(Hình: ... | SFX: ...)</span> Chỉ đạo góc máy, đạo cụ, hiệu ứng âm thanh cuối dòng (tùy chọn)</div>
                  </div>
                </div>
              )}

              <textarea
                rows={6}
                value={scriptText}
                onChange={(e) => setScriptText(e.target.value)}
                placeholder="Dán văn xuôi tự do HOẶC dùng thẻ [BỐI CẢNH], [NHÂN VẬT], [KỂ], [THOẠI - Tên] + (Hình: ... | SFX: ...)..."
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
              Tổng hợp giọng Neural Edge-TTS (SSE + RMS 30fps + Master -14 LUFS)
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
                  {isGenerating ? 'Đang chạy Two-Stage Engine V2...' : 'Generate Storyboard V2 (20–32 Beats)'}
                </button>
              </div>
            ) : (
              /* FREE AI BRIDGE V2 (0đ — Copy Prompt V2 -> Paste V2 or legacy V1 JSON) */
              <div className="bg-[#131020] border border-[#3d3163] rounded-xl p-3.5 space-y-3">
                <div className="text-xs text-[#d9d0f2] leading-relaxed">
                  <strong className="text-[#ffd08a]">Quy trình 0đ (Hỗ trợ cả JSON V2 & V1 cũ):</strong> Copy Prompt V2 → Dán vào Gemini / Claude / ChatGPT miễn phí → Dán JSON trả về để chạy thẳng Engine V2 + Semantic Validator + SSE Audio!
                </div>
                <button
                  type="button"
                  onClick={handleCopyDirectorPrompt}
                  className="w-full py-2.5 rounded-xl bg-[#2a2244] hover:bg-[#382d5b] border border-[#524382] text-white font-bold text-xs flex items-center justify-center gap-2 transition"
                >
                  {copiedPrompt ? <Check className="w-4 h-4 text-[#7ef4c2]" /> : <Copy className="w-4 h-4 text-[#ffd08a]" />}
                  {copiedPrompt ? 'Đã Copy Director Prompt V2!' : '1. Copy Director Prompt V2 (20–32 Beats + Multi-Zone)'}
                </button>

                <textarea
                  rows={5}
                  value={pastedJson}
                  onChange={(e) => setPastedJson(e.target.value)}
                  placeholder='2. Dán JSON V2 (world.zones + beats) hoặc JSON V1 cũ vào đây — tự động kiểm duyệt Zod & khóa Narrator Lip-Sync...'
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
                  {isGenerating ? 'Đang Import & Stream SSE Audio...' : '2. Import Director JSON (V2 / V1)'}
                </button>
              </div>
            )}

            {/* Live SSE Multi-Stage Progress Bar */}
            {pipelineProgress && (
              <div
                data-testid="sse-pipeline-progress"
                className="bg-[#131020] border border-[#362c54] rounded-xl p-3 space-y-2"
              >
                <div className="flex items-center justify-between text-[11px] font-mono">
                  <span className="text-[#ffd08a] font-bold">
                    {pipelineProgress.stage.toUpperCase()}
                    {pipelineProgress.totalBeats
                      ? ` (${pipelineProgress.completedBeats ?? 0}/${pipelineProgress.totalBeats} beats)`
                      : ''}
                  </span>
                  <span className="text-[#7ef4c2] font-bold">{Math.round(pipelineProgress.percent)}%</span>
                </div>
                <div className="w-full h-2 rounded-full bg-[#251f3a] overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-[#ffae4a] via-[#7ef4c2] to-[#7c64e6] transition-all duration-300"
                    style={{ width: `${Math.max(4, Math.min(100, pipelineProgress.percent))}%` }}
                  />
                </div>
                <div className="grid grid-cols-5 gap-1 pt-0.5">
                  {PIPELINE_STAGES.map((st, idx) => {
                    const done = activeStageIdx > idx || pipelineProgress.stage === 'done';
                    const cur = activeStageIdx === idx && pipelineProgress.stage !== 'done';
                    return (
                      <div
                        key={st.id}
                        className={`text-center text-[9px] font-mono py-1 rounded border truncate px-1 ${
                          done
                            ? 'bg-[#13352f] border-[#287a6a] text-[#7ef4c2]'
                            : cur
                            ? 'bg-[#3d2c19] border-[#ffae4a] text-[#ffd08a] font-bold'
                            : 'bg-[#1a1529] border-[#2c2542] text-[#7b709c]'
                        }`}
                      >
                        {st.label}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Status + TTS Engine Lock + Semantic Validator Warnings */}
            <div className="space-y-2">
              {ttsEngineUsed !== 'none' && (
                <div
                  data-testid="tts-engine-badge"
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
                      ? `TTS Locked: ${audioMetaSummary?.lockedVoice || 'vi-VN-NamMinhNeural'} ✓` +
                        (audioMetaSummary
                          ? ` · ${audioMetaSummary.narratorBeats ?? 0} Narrator (Silent) / ${audioMetaSummary.dialogueBeats ?? 0} Dialogue (RMS)` +
                            (audioMetaSummary.sfxEvents != null ? ` · ${audioMetaSummary.sfxEvents} Foley` : '')
                          : '')
                      : `CẢNH BÁO TTS: ${ttsEngineUsed}`}
                  </span>
                </div>
              )}

              {semanticWarnings.length > 0 && (
                <div className="text-[11px] font-mono text-[#ffd08a] bg-[#2a2216] border border-[#5e4722] rounded-xl p-2.5 space-y-1">
                  <div className="font-bold flex items-center gap-1 text-[#ffb85c]">
                    <ShieldCheck className="w-3.5 h-3.5" /> Semantic Validator Repairs ({semanticWarnings.length}):
                  </div>
                  {semanticWarnings.slice(0, 6).map((w, i) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
              )}

              <p className="text-xs text-[#cfc6e2] font-mono bg-[#131020] border border-[#2d2642] rounded-xl p-3">
                {statusMessage}
              </p>
            </div>
          </div>

          {/* Live 9:16 WebGL Preview Player + WebCodecs MP4 Export */}
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-white flex items-center gap-2">
                <Film className="w-4 h-4 text-[#ffae4a]" />
                Xem Trước WebGL V2 (9:16) & Xuất MP4
              </h2>
              {storyboard && (
                <span className="text-[11px] font-mono text-[#ffd08a]">
                  {(previewFrame / (storyboard.fps || 30)).toFixed(1)}s / {storyboard.totalDurationSec.toFixed(1)}s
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

            {storyboard && (
              <div className="space-y-3">
                <input
                  type="range"
                  min={0}
                  max={Math.max(1, storyboard.totalFrames - 1)}
                  value={previewFrame}
                  onChange={(e) => scrubFrame(Number(e.target.value))}
                  className="w-full accent-[#ffae4a] cursor-pointer"
                />
                <div className="flex items-center justify-between gap-2 bg-[#131020] border border-[#2f2747] rounded-xl px-3 py-2">
                  <span className="text-[11px] font-semibold text-[#cfc6e2] flex items-center gap-1.5">
                    <Subtitles className="w-3.5 h-3.5 text-[#7ee8ff]" />
                    Kinetic Subtitles (Word-by-Word 9:16)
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
                    {isExporting ? 'Đang xuất MP4 V2...' : 'Render MP4 (1080×1920)'}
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
                  <div
                    data-testid="export-result-banner"
                    className="text-xs font-mono text-[#7ef4c2] bg-[#132426] border border-[#254b4d] rounded-xl p-2.5"
                  >
                    {lastExportInfo}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {/* RIGHT COLUMN: Cast Sheet + Persistent Multi-Zone World Map + 20–36+ Visual Beats Grid */}
        <section className="xl:col-span-8 space-y-6">
          {!storyboard ? (
            <div className="h-full min-h-[560px] bg-[#1b1729]/60 border border-dashed border-[#3b3159] rounded-2xl flex flex-col items-center justify-center p-10 text-center space-y-3">
              <Layers className="w-12 h-12 text-[#ffae4a]/70" />
              <h2 className="text-xl font-bold text-white">
                Xưởng Phim 2.5D Chuẩn Rick Clips (Engine V2)
              </h2>
              <p className="text-sm text-[#b4a9cc] max-w-xl leading-relaxed">
                Thế giới 3D đa khu vực liên hoàn (<span className="font-mono text-[#88ffe2]">world.zones[]</span>), camera bay nối tiếp giữa <strong>20–32 Visual Beats</strong>, nhân vật 2.5D có khớp tay/chân & Z-depth occlusion (<span className="font-mono text-[#ffd08a]">attachedTo</span>), và khóa tuyệt đối 0% nhép miệng khi người kể chuyện dẫn lời.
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
                      Dàn Nhân Vật 2.5D Có Khớp ({storyboard.cast.length} Cast · Articulated Rig)
                    </h2>
                    <p className="text-xs text-[#b8aed0]">
                      {storyboard.eraLabel} · Genre: <span className="text-[#ffd08a] font-mono">{storyboard.genre}</span> · Pacing:{' '}
                      <span className="text-[#88ffe2] font-mono">{storyboard.pacingMode}</span>
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {storyboard.cast.map((ch) => (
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
                        <div className="text-[10px] font-mono text-[#7ee8ff] truncate">
                          voice: {ch.voiceId}
                        </div>
                        <div className="flex items-center gap-1.5 pt-0.5">
                          {[ch.primaryColor, ch.secondaryColor, ch.accentColor].map((col, idx) => (
                            <span
                              key={idx}
                              className="w-3.5 h-3.5 rounded-full border border-white/30"
                              style={{ backgroundColor: col }}
                              title={col}
                            />
                          ))}
                          <span className="text-[10px] font-mono text-[#9689b8] ml-1 truncate">
                            prop: {ch.heldProp}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Persistent Multi-Zone 3D World Map */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-4 space-y-3 shadow-xl">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <h2 className="text-sm font-bold text-white flex items-center gap-2">
                    <Compass className="w-4 h-4 text-[#7ef4c2]" />
                    Bản Đồ Thế Giới 3D Liên Hoàn ({storyboard.world.zones.length} Persistent Zones · 0 Scene Teardown)
                  </h2>
                  <span className="text-[11px] font-mono text-[#a69bc4]">
                    Avg {(storyboard.totalDurationSec / Math.max(1, storyboard.beats.length)).toFixed(2)}s / beat ·{' '}
                    {storyboard.beats.length} visual beats
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {storyboard.world.zones.map((z) => {
                    const beatCount = storyboard.beats.filter((b) => b.zoneId === z.id).length;
                    return (
                      <div
                        key={z.id}
                        className="bg-[#131020] border border-[#2f2747] rounded-xl p-2.5 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-[#18353b] text-[#8cf0ff] border border-[#2c6e7a]">
                            {z.id}
                          </span>
                          <span className="font-semibold text-white truncate flex-1">{z.name}</span>
                          <span className="text-[10px] font-mono text-[#ffd08a]">{beatCount} beats</span>
                        </div>
                        <div className="text-[10px] font-mono text-[#b0a4cf]">
                          theme: <span className="text-[#88ffe2]">{z.theme}</span> · {z.lightingMood}
                        </div>
                        <div className="text-[10px] font-mono text-[#8e82b0]">
                          offset: [{z.worldOffset.join(', ')}] · {z.ambienceBed}
                        </div>
                        {z.props.length > 0 && (
                          <div className="flex flex-wrap gap-1 pt-0.5">
                            {z.props.map((pr) => (
                              <span
                                key={pr.id}
                                className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-[#251f3b] text-[#ffd08a] border border-[#433669]"
                              >
                                {pr.kind}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* High-Density Visual Beats Grid (20–36+ Beats) */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <Video className="w-4 h-4 text-[#ffae4a]" />
                    Timeline Visual Beats ({storyboard.beats.length} beats · {storyboard.totalDurationSec.toFixed(1)}s)
                  </h2>
                  <span className="text-xs text-[#b8aed0]">
                    Nhấn beat bất kỳ để tua tới khung hình WebGL thực tế · Liên kết camera mượt xuyên zone
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3.5">
                  {storyboard.beats.map((beat, idx) => {
                    const active = idx === selectedBeatIdx;
                    const frameBadge = getFramingBadge(beat.camera.framing);
                    const isDialogue = beat.speech.mode === 'dialogue';
                    const spkName = beat.speech.lipSyncTargetId
                      ? storyboard.cast.find((c) => c.id === beat.speech.lipSyncTargetId)?.name ||
                        beat.speech.lipSyncTargetId
                      : null;

                    return (
                      <div
                        key={beat.beatId}
                        onClick={() => jumpToBeat(idx)}
                        className={`rounded-xl overflow-hidden border transition cursor-pointer bg-[#131020] flex flex-col ${
                          active
                            ? 'border-[#ffae4a] ring-2 ring-[#ffae4a]/40'
                            : 'border-[#2f2747] hover:border-[#53467d]'
                        }`}
                      >
                        <div className="relative aspect-[9/16] bg-black overflow-hidden">
                          {thumbnails[idx] ? (
                            <img
                              src={thumbnails[idx]}
                              alt={beat.title}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-xs text-gray-500">
                              Rendering WebGL...
                            </div>
                          )}
                          <span className="absolute top-2 left-2 text-[10px] font-bold font-mono px-1.5 py-0.5 rounded bg-black/75 text-[#ffd08a]">
                            #{idx + 1} · {beat.durationSec.toFixed(1)}s
                          </span>
                          <span
                            className={`absolute top-2 right-2 text-[9px] font-extrabold font-mono px-1.5 py-0.5 rounded ${frameBadge.className}`}
                          >
                            {frameBadge.label}
                          </span>
                          <div className="absolute bottom-2 left-2 right-2 flex flex-wrap gap-1">
                            <span className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-black/75 text-[#9be8ff] border border-[#3aa8d8]/40">
                              {getCameraMoveLabel(beat.camera.moveType)}
                            </span>
                            {beat.propAnimations.map((pa, pi) => (
                              <span
                                key={pi}
                                className="text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#4c2f14]/90 text-[#ffd08a] border border-[#ff9d42]/50"
                              >
                                {pa.type}
                              </span>
                            ))}
                          </div>
                        </div>

                        <div className="p-2.5 space-y-1.5 flex-1 flex flex-col justify-between">
                          <div className="space-y-1.5">
                            <div className="text-[11px] font-semibold text-white line-clamp-2 leading-snug">
                              {beat.speech.text}
                            </div>

                            {/* Strict Narrator vs Dialogue Lip-Sync Badge */}
                            <div>
                              {isDialogue ? (
                                <span className="inline-flex items-center gap-1 text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#143746] text-[#8cf0ff] border border-[#2d88a8]/70">
                                  <MessageSquareQuote className="w-2.5 h-2.5 flex-shrink-0" />
                                  DIALOGUE (RMS: {spkName || 'Char'})
                                </span>
                              ) : (
                                <span className="inline-flex items-center text-[9px] font-bold font-mono px-1.5 py-0.5 rounded bg-[#27203a] text-[#cfc4eb] border border-[#4a3e6b]">
                                  NARRATOR (Miệng Khép 100%)
                                </span>
                              )}
                            </div>

                            <div className="text-[9px] font-mono text-[#7ef4c2] truncate">
                              {beat.zoneId} · {beat.sfx.length} SFX · {beat.vfx.length} VFX
                            </div>

                            {beat.staging.length > 0 && (
                              <div className="text-[9px] font-mono text-[#ffd08a] truncate">
                                {beat.staging
                                  .map(
                                    (s) =>
                                      `${s.characterId}:${s.action}${
                                        s.attachedTo ? `@${s.attachSlot}` : ''
                                      }`
                                  )
                                  .join(' · ')}
                              </div>
                            )}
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
