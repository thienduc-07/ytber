import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Header } from '../components/layout/Header';
import { EngineV7Panel } from '../components/studio/EngineV7Panel';
import {
  UnifiedVoicePanel,
  type UnifiedVoiceConfig,
  type UnifiedVoicePersona,
} from '../components/voice/UnifiedVoicePanel';
import {
  RickClipsEngineV2,
  type EngineV2ExportProgress,
} from '../engine/RickClipsEngineV2';
import {
  buildFreeAiDirectorPromptV4,
  importDirectorV2JsonPipeline,
  runTwoStageDirectorPipeline,
  type PipelineProgressEvent,
} from '../ai/directorPipeline';
import {
  DEFAULT_WATERMARK,
  downloadVideoViaBlob,
  resolveApiUrl,
  safeReadJson,
  type WatermarkConfig,
} from '../utils/safeFetch';
import {
  parseAndValidateStoryboardV2,
  type BgmPackV4,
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
  Music,
  Upload,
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
  const allowedDnaProps = new Set<CharacterDNASpec['heldProp']>([
    'none', 'scroll', 'blueprint', 'tablet', 'lantern', 'sword_hilt', 'newspaper', 'flask', 'briefcase', 'bolt',
  ]);
  const mappedHeldProp: CharacterDNASpec['heldProp'] =
    ch.heldProp === 'flashlight'
      ? 'lantern'
      : allowedDnaProps.has(ch.heldProp as CharacterDNASpec['heldProp'])
      ? (ch.heldProp as CharacterDNASpec['heldProp'])
      : 'none';
  const safeHairStyle: CharacterDNASpec['hairStyle'] =
    ch.hairStyle === 'custom_svg' ? 'short' : (ch.hairStyle || 'short');
  const headgearPortraitMap: Record<string, CharacterDNASpec['headgear']> = {
    conical_soldier_hat: 'pith_helmet',
    conical_leaf_hat: 'pith_helmet',
    mandarin_hat: 'crown_turban',
    royal_crown: 'crown_turban',
  };
  const safeHeadgear: CharacterDNASpec['headgear'] =
    headgearPortraitMap[ch.headgear] ||
    ((ch.headgear as CharacterDNASpec['headgear']) || 'none');
  return {
    id: ch.id,
    name: ch.name,
    role: roleMap[ch.role] || 'protagonist',
    entityType: ch.entityType || 'human',
    bodyBuild: ch.bodyBuild || 'average',
    skinTone: ch.skinTone || '#F0C29B',
    hairStyle: safeHairStyle,
    hairColor: ch.hairColor || '#231B1E',
    facialHair: ch.facialHair || 'none',
    headgear: safeHeadgear,
    outfitStyle: outfitMap[ch.outfitStyle] || 'casual_street',
    primaryColor: ch.primaryColor || '#3B4C59',
    secondaryColor: ch.secondaryColor || '#E5DCCB',
    accentColor: ch.accentColor || '#D98A3C',
    heldProp: mappedHeldProp,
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
    case 'crash_zoom':
      return 'CRASH_ZOOM';
    case 'rack_focus':
      return 'RACK_FOCUS';
    case 'dramatic_reveal':
      return 'REVEAL';
    case 'over_the_shoulder':
      return 'OTS_MOVE';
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

const BGM_PACK_OPTIONS: Array<{ id: BgmPackV4; label: string }> = [
  { id: 'auto_story', label: 'Tự động theo truyện (Tươi → Chiêm nghiệm)' },
  { id: 'explainer_bright', label: 'Giải thích sôi động (Bright)' },
  { id: 'reflective_piano', label: 'Piano chiêm nghiệm (Reflective)' },
  { id: 'comedy_playful', label: 'Hài hước nhí nhảnh (Playful)' },
  { id: 'drama_tension', label: 'Kịch tính dồn dập (Drama)' },
  { id: 'horror_ambient', label: 'Kinh dị rùng rợn (Horror)' },
  { id: 'none', label: 'Tắt nhạc nền' },
];

interface ExportQaReport {
  passed: boolean;
  videoDurationSec: number;
  audioDurationSec: number;
  driftSec: number;
  maxVolumeDb: number;
  summary: string;
  errors?: string[];
}

function buildScriptTextFromV2Storyboard(sb: StoryboardV2): string {
  const castNameById = new Map<string, string>();
  for (const cm of sb.cast || []) {
    if (cm?.id) castNameById.set(cm.id, cm.name || cm.id);
  }
  const lines: string[] = [];
  for (const beat of sb.beats || []) {
    const txt = String(beat.speech?.text || '').trim();
    if (!txt) continue;
    if (beat.speech?.mode === 'dialogue' && (beat.speech.speakerId || beat.speech.lipSyncTargetId)) {
      const spkId = beat.speech.speakerId || beat.speech.lipSyncTargetId || '';
      const spkName = castNameById.get(spkId) || spkId;
      lines.push(`[THOẠI - ${spkName}]: "${txt}"`);
    } else {
      lines.push(`[KỂ]: ${txt}`);
    }
  }
  return lines.join('\n');
}

export const StoryStudio25DPage: React.FC = () => {
  const [activePresetId, setActivePresetId] = useState<string | null>(SCRIPT_PRESETS[0].id);
  const [scriptText, setScriptText] = useState<string>(SCRIPT_PRESETS[0].script);
  const [pacingMode, setPacingMode] = useState<PacingMode>('slow_dread');
  const [bgmPack, setBgmPack] = useState<BgmPackV4>('auto_story');
  const [synthesizeAudio, setSynthesizeAudio] = useState<boolean>(true);
  const [autoDirector2d, setAutoDirector2d] = useState<boolean>(true);
  const [enableExplainer2d, setEnableExplainer2d] = useState<boolean>(true);
  const [importReport2d, setImportReport2d] = useState<Record<string, any> | null>(null);
  const [unifiedVoiceId, setUnifiedVoiceId] = useState<string>('vi-VN-NamMinhNeural');
  const [unifiedPersonaId, setUnifiedPersonaId] = useState<string>('adam_viral_free');
  const [showCaptions, setShowCaptions] = useState<boolean>(true);
  const [engineMode, setEngineMode] = useState<'v7_3d' | 'v6_legacy'>('v7_3d');
  const [studioTab, setStudioTab] = useState<'script' | 'beats' | 'export'>('script');
  const [useWatermark, setUseWatermark] = useState<boolean>(true);
  const [watermark, setWatermark] = useState<WatermarkConfig>(() => {
    try {
      const cached = localStorage.getItem('ytber_channel_watermark');
      if (cached) return { ...DEFAULT_WATERMARK, ...(JSON.parse(cached) as Partial<WatermarkConfig>) };
    } catch {
      // ignore storage errors
    }
    return DEFAULT_WATERMARK;
  });

  // Optional direct API keys, Script Format Helper & Raw JSON Accordion (collapsed by default)
  const [showFormatGuide, setShowFormatGuide] = useState<boolean>(false);
  const [showLlmConfig, setShowLlmConfig] = useState<boolean>(false);
  const [showRawJsonAccordion, setShowRawJsonAccordion] = useState<boolean>(false);
  const [rawJsonDraft, setRawJsonDraft] = useState<string>('');
  const [rawJsonError, setRawJsonError] = useState<string | null>(null);
  const [geminiKey, setGeminiKey] = useState<string>('');
  const [openaiKey, setOpenaiKey] = useState<string>('');
  const [ollamaUrl, setOllamaUrl] = useState<string>('');

  // Free AI Bridge V3 (0đ — Copy Prompt V3 -> Paste JSON V3 / V2 / V1)
  const [pastedJson, setPastedJson] = useState<string>('');
  const [copiedPrompt, setCopiedPrompt] = useState<boolean>(false);
  const [semanticWarnings, setSemanticWarnings] = useState<string[]>([]);

  // Engine V3 Storyboard state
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
  const [zoneThumbs, setZoneThumbs] = useState<Record<string, string>>({});
  const [uploadingZoneId, setUploadingZoneId] = useState<string | null>(null);
  const [selectedBeatIdx, setSelectedBeatIdx] = useState<number>(0);
  const [previewingBeatId, setPreviewingBeatId] = useState<string | null>(null);
  const beatPreviewAudioRef = useRef<HTMLAudioElement | null>(null);

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [pipelineProgress, setPipelineProgress] = useState<PipelineProgressEvent | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>(
    'Engine V4 sẵn sàng! Chọn mẫu, nhập kịch bản hoặc dán JSON V4/V3/V2 từ AI miễn phí.'
  );

  // Live preview & MP4 export state
  const previewCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const engineRef = useRef<RickClipsEngineV2 | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const activeV6ExportJobIdRef = useRef<string | null>(null);
  const cancelV6ExportRequestedRef = useRef(false);

  const [previewFrame, setPreviewFrame] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [exportProgress, setExportProgress] = useState<EngineV2ExportProgress | null>(null);
  const [lastExportInfo, setLastExportInfo] = useState<string>('');
  const [exportQaReport, setExportQaReport] = useState<ExportQaReport | null>(null);
  const [exportedVideoUrl, setExportedVideoUrl] = useState<string | null>(null);
  const [exportedDownloadUrl, setExportedDownloadUrl] = useState<string | null>(null);
  const [exportedFilename, setExportedFilename] = useState<string>('story_25d_v6.mp4');
  const [isDownloadingV6, setIsDownloadingV6] = useState<boolean>(false);

  const latestStoryboardRef = useRef<StoryboardV2 | null>(null);
  useEffect(() => {
    latestStoryboardRef.current = storyboard;
    window.__E2E_V2_STORYBOARD__ = storyboard;
    if (storyboard) {
      setRawJsonDraft(JSON.stringify(storyboard, null, 2));
    }
  }, [storyboard]);

  // Live-sync Channel Watermark saved on Dashboard (mount + focus + storage + pre-export)
  const syncWatermarkFromDashboard = async (): Promise<WatermarkConfig> => {
    try {
      const resp = await fetch('/api/v1/threads/watermark', { cache: 'no-store' });
      const res = await safeReadJson<WatermarkConfig>(resp);
      if (res.ok && res.data) {
        setWatermark(res.data);
        setUseWatermark(Boolean(res.data.enabled));
        try {
          localStorage.setItem('ytber_channel_watermark', JSON.stringify(res.data));
        } catch {
          // ignore quota error
        }
        return res.data;
      }
    } catch {
      // Keep cached/default
    }
    return watermark;
  };

  useEffect(() => {
    void syncWatermarkFromDashboard();
    const onFocus = () => {
      void syncWatermarkFromDashboard();
    };
    const onStorage = (ev: StorageEvent) => {
      if (ev.key === 'ytber_channel_watermark' && ev.newValue) {
        try {
          const parsed = JSON.parse(ev.newValue) as WatermarkConfig;
          setWatermark(parsed);
          setUseWatermark(Boolean(parsed.enabled));
        } catch {
          // ignore
        }
      }
    };
    window.addEventListener('focus', onFocus);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('focus', onFocus);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const castPortraits = useMemo(() => {
    if (!storyboard) return {};
    const out: Record<string, string> = {};
    for (const c of storyboard.cast) {
      out[c.id] = renderCharacterPortraitDataURL(castMemberToPortraitDna(c), 'neutral');
    }
    return out;
  }, [storyboard?.storyId, storyboard?.cast]);

  // Sync Kinetic Captions & Channel Watermark cleanly into live WebGL preview & export engine
  useEffect(() => {
    const engine = engineRef.current;
    if (!engine) return;
    engine.setShowCaptions(showCaptions);
    engine.setWatermark(useWatermark ? watermark : null);
    const cur = latestStoryboardRef.current;
    if (cur) {
      const updated: StoryboardV2 = { ...cur, showCaptions };
      latestStoryboardRef.current = updated;
      engine.renderGlobalFrame(updated, previewFrame);
    }
  }, [showCaptions, useWatermark, watermark]);

  const refreshZoneThumbnails = async (sb: StoryboardV2) => {
    const entries = await Promise.all(
      (sb.world.zones || []).map(async (z) => {
        try {
          const resp = await fetch('/api/v1/director/v2/zones/preview-scenery', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ zone: z, width: 162, height: 288 }),
          });
          const res = await safeReadJson<{ dataUrl?: string }>(resp);
          if (res.ok && res.data?.dataUrl) {
            return [z.id, res.data.dataUrl] as const;
          }
        } catch {
          // Non-fatal preview fallback
        }
        return [z.id, z.backdropImagePath || ''] as const;
      })
    );
    const next: Record<string, string> = {};
    for (const [zid, url] of entries) {
      if (url) next[zid] = url;
    }
    setZoneThumbs(next);
  };

  const handleUploadZoneBackdrop = async (zoneId: string, file: File | null) => {
    if (!file || !storyboard) return;
    setUploadingZoneId(zoneId);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('zone_id', zoneId);
      const resp = await fetch('/api/v1/director/v2/zones/upload-backdrop', { method: 'POST', body: fd });
      const res = await safeReadJson<{ backdropImagePath?: string; url?: string; detail?: string }>(resp);
      if (!res.ok || !res.data?.backdropImagePath) {
        setStatusMessage(`Lỗi tải ảnh nền Zone: ${res.errorMessage || res.data?.detail || 'Không rõ'}`);
        return;
      }
      const nextZones = storyboard.world.zones.map((z) =>
        z.id === zoneId ? { ...z, backdropImagePath: res.data!.backdropImagePath!, backdropLayers: undefined } : z
      );
      const updated: StoryboardV2 = {
        ...storyboard,
        world: { ...storyboard.world, zones: nextZones },
      };
      setStoryboard(updated);
      latestStoryboardRef.current = updated;
      await renderAllBeatThumbnails(updated);
      void refreshZoneThumbnails(updated);
      setStatusMessage(`Đã cập nhật ảnh nền cho bối cảnh "${zoneId}"!`);
    } catch (err: any) {
      setStatusMessage(`Lỗi tải ảnh nền Zone: ${err?.message || String(err)}`);
    } finally {
      setUploadingZoneId(null);
    }
  };

  const renderAllBeatThumbnails = async (sb: StoryboardV2) => {
    const engine = engineRef.current;
    if (!engine) return;
    await engine.loadStoryboard(sb);
    void refreshZoneThumbnails(sb);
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

  // Mount single reusable RickClipsEngineV2 instance whenever V6 2D Legacy canvas is active!
  // (CRITICAL: `engineMode` defaults to `'v7_3d'`, so `<canvas ref={previewCanvasRef}>` only mounts
  // AFTER switching to `'v6_legacy'` — depending on `[engineMode]` fixes the black canvas / dead Play bug!)
  useEffect(() => {
    if (engineMode !== 'v6_legacy') return;
    const canvas = previewCanvasRef.current;
    if (!canvas) return;
    let cancelled = false;
    const engine = new RickClipsEngineV2(canvas, 1080, 1920);
    engineRef.current = engine;

    // If a V6 storyboard is already loaded (e.g., user switched V6 -> V7 -> V6), immediately draw it!
    const existingSb = latestStoryboardRef.current;
    if (existingSb) {
      void (async () => {
        try {
          await engine.loadStoryboard(existingSb);
          if (cancelled) return;
          engine.setShowCaptions(showCaptions);
          engine.renderGlobalFrame(existingSb, 0);
        } catch {
          // ignore if disposed mid-load
        }
      })();
    }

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
      cancelled = true;
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      setIsPlaying(false);
      delete window.__STORY_25D_HARNESS__;
      window.__E2E_V2_STORYBOARD__ = null;
      engine.dispose();
      engineRef.current = null;
    };
  }, [engineMode]);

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
        bgmPack,
        synthesizeAudio,
        narratorVoice: unifiedVoiceId,
        personaId: unifiedPersonaId,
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
      setStatusMessage(`Lỗi Two-Stage Pipeline V4: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleCopyDirectorPrompt = async () => {
    let prompt = '';
    try {
      const params = new URLSearchParams({ mode: '2d' });
      if (scriptText.trim()) params.set('topic', scriptText.trim());
      const res = await safeReadJson(await fetch(`/api/prompt-blueprint?${params.toString()}`));
      if (res.ok && typeof res.data?.prompt === 'string' && res.data.prompt.length > 80) {
        prompt = res.data.prompt;
      }
    } catch {
      // Fallback to local V4 prompt if backend offline
    }
    if (!prompt) {
      prompt = buildFreeAiDirectorPromptV4(scriptText, pacingMode, bgmPack);
    }
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedPrompt(true);
      setStatusMessage(
        'Đã copy Prompt Chuẩn 2D cho AI (đồng bộ từ /api/prompt-blueprint?mode=2d)! Dán sang Gemini / Claude / ChatGPT rồi dán JSON trả về vào ô Import.'
      );
      setTimeout(() => setCopiedPrompt(false), 2600);
    } catch {
      setStatusMessage('Trình duyệt chặn clipboard tự động — vui lòng copy thủ công.');
    }
  };

  const clearStale2dMediaCaches = () => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    setIsPlaying(false);
    setPreviewFrame(0);
    setSelectedBeatIdx(0);
    setThumbnails({});
    setZoneThumbs({});
    setAudioMetaSummary(null);
    setTtsEngineUsed('none');
    setLastExportInfo('');
    setExportQaReport(null);
    setExportedVideoUrl((prev) => {
      if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
      return null;
    });
    setExportedDownloadUrl(null);
    const aud = audioRef.current;
    if (aud) {
      aud.pause();
      aud.currentTime = 0;
      aud.removeAttribute('src');
      aud.load();
    }
    if (beatPreviewAudioRef.current) {
      beatPreviewAudioRef.current.pause();
      beatPreviewAudioRef.current.currentTime = 0;
      beatPreviewAudioRef.current.removeAttribute('src');
      beatPreviewAudioRef.current.load();
    }
  };

  const handleImportDirectorJson = async () => {
    if (!pastedJson.trim()) {
      setStatusMessage('Vui lòng dán JSON 2D / AI ngoài (scenes, beats, V1–V7) vào ô Import.');
      return;
    }
    setIsGenerating(true);
    setActivePresetId(null);
    setSemanticWarnings([]);
    setImportReport2d(null);
    clearStale2dMediaCaches();

    try {
      const res = await importDirectorV2JsonPipeline({
        rawJsonText: pastedJson,
        pacingMode,
        bgmPack,
        synthesizeAudio,
        autoDirector: autoDirector2d,
        enableExplainer: enableExplainer2d,
        narratorVoice: unifiedVoiceId,
        personaId: unifiedPersonaId,
        onProgress: (ev) => {
          setPipelineProgress(ev);
          setStatusMessage(ev.message);
        },
      });
      setActivePresetId(null);
      setImportReport2d(res.importReport || null);
      // Immediately overwrite Vietnamese script textarea & pacingMode with the newly imported beats!
      const importedScript = buildScriptTextFromV2Storyboard(res.storyboard);
      if (importedScript) {
        setScriptText(importedScript);
      }
      if (
        res.storyboard.pacingMode === 'fast_viral' ||
        res.storyboard.pacingMode === 'slow_dread' ||
        res.storyboard.pacingMode === 'balanced'
      ) {
        setPacingMode(res.storyboard.pacingMode);
      }
      await applyPipelineResult(res.storyboard, res.warnings, res.audioMeta, res.ttsEngineUsed);
    } catch (err: any) {
      setStatusMessage(`Lỗi Import JSON 2D: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleUpdateBeatText = (beatIdx: number, nextText: string) => {
    setStoryboard((prev) => {
      if (!prev) return prev;
      const nextBeats = prev.beats.map((b, i) =>
        i === beatIdx ? { ...b, speech: { ...b.speech, text: nextText } } : b
      );
      const updated = { ...prev, beats: nextBeats };
      latestStoryboardRef.current = updated;
      return updated;
    });
  };

  const handlePreviewBeatVoice = async (beatIdx: number) => {
    if (!storyboard) return;
    const beat = storyboard.beats[beatIdx];
    if (!beat?.speech.text?.trim()) return;
    setPreviewingBeatId(beat.beatId);
    try {
      const resp = await fetch('/api/v1/voice/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: beat.speech.text,
          personaId: unifiedPersonaId,
        }),
      });
      const res = await safeReadJson<{ audioUrl?: string }>(resp);
      if (res.ok && res.data?.audioUrl) {
        if (!beatPreviewAudioRef.current) {
          beatPreviewAudioRef.current = new Audio();
        }
        beatPreviewAudioRef.current.src = res.data.audioUrl;
        await beatPreviewAudioRef.current.play().catch(() => {});
      }
    } finally {
      setPreviewingBeatId(null);
    }
  };

  const handleApplyRawJsonEdit = async () => {
    setRawJsonError(null);
    try {
      const parsed = JSON.parse(rawJsonDraft);
      const checked = parseAndValidateStoryboardV2(parsed);
      const nextSb: StoryboardV2 = { ...checked.storyboard, showCaptions };
      setStoryboard(nextSb);
      latestStoryboardRef.current = nextSb;
      setSemanticWarnings(checked.warnings);
      await renderAllBeatThumbnails(nextSb);
      setStatusMessage(`Đã cập nhật trực tiếp ${nextSb.beats.length} beats từ JSON nâng cao!`);
    } catch (err: any) {
      setRawJsonError(err?.message || 'JSON không hợp lệ.');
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
    if (!storyboard || isExporting) return;
    setIsExporting(true);
    activeV6ExportJobIdRef.current = null;
    cancelV6ExportRequestedRef.current = false;
    setIsPlaying(false);
    audioRef.current?.pause();
    setLastExportInfo('');
    setExportQaReport(null);
    setExportedVideoUrl(null);
    setExportedDownloadUrl(null);
    setExportProgress({
      frame: 0,
      totalFrames: storyboard.totalFrames || 1,
      percent: 2,
      effectiveFps: 0,
      memoryMb: 0,
      statusText: 'Đang khởi tạo tác vụ xuất MP4 2D Legacy (FFmpeg libx264/yuv420p/AAC)...',
    });

    try {
      // Refresh latest Dashboard watermark immediately before export so edits apply instantly
      const freshWm = await syncWatermarkFromDashboard();
      const effectiveWm = useWatermark ? freshWm : null;
      const exportSb: StoryboardV2 = { ...storyboard, showCaptions };

      const startResp = await fetch(resolveApiUrl('/api/v1/director/v2/render-mp4/start'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          storyboard: exportSb,
          narratorVoice: unifiedVoiceId || exportSb.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
          personaId: unifiedPersonaId,
          bgmPack,
          width: 1080,
          height: 1920,
          fps: exportSb.fps || 30,
          skipAudioSynthesis: Boolean(exportSb.audioUrl),
          watermark: effectiveWm,
        }),
      });
      const startRes = await safeReadJson<{ job_id?: string; detail?: string }>(startResp);
      if (!startRes.ok || !startRes.data?.job_id) {
        // Fallback: if local WebCodecs engine is mounted and backend hasn't restarted yet (404), render locally + transcode via save-25d
        if (startRes.status === 404 && engineRef.current) {
          engineRef.current.setShowCaptions(showCaptions);
          engineRef.current.setWatermark(effectiveWm);
          const localRes = await engineRef.current.exportMP4(exportSb, (ev) => setExportProgress(ev));
          const fallbackFname = `${storyboard.storyId || 'story_25d'}_v6.mp4`;
          let finalPreview = URL.createObjectURL(localRes.blob);
          let finalDownload = finalPreview;
          try {
            const fd = new FormData();
            fd.append('file', localRes.blob, fallbackFname);
            fd.append('storyId', storyboard.storyId || 'story_25d');
            const saveRes = await safeReadJson<{ videoUrl?: string; previewUrl?: string; downloadUrl?: string; filename?: string; qa?: ExportQaReport }>(
              await fetch(resolveApiUrl('/api/v1/dashboard/videos/save-25d'), { method: 'POST', body: fd })
            );
            if (saveRes.ok && saveRes.data?.videoUrl) {
              URL.revokeObjectURL(finalPreview);
              finalPreview = resolveApiUrl(saveRes.data.previewUrl || saveRes.data.videoUrl, true);
              finalDownload = resolveApiUrl(saveRes.data.downloadUrl || saveRes.data.videoUrl, false);
              if (saveRes.data.qa) setExportQaReport(saveRes.data.qa);
            }
          } catch {
            // Keep local blob URL if backend save fails
          }
          setExportedVideoUrl(finalPreview);
          setExportedDownloadUrl(finalDownload);
          setExportedFilename(fallbackFname);
          setLastExportInfo(
            `Xuất MP4 2D Legacy thành công ${(localRes.fileSizeBytes / (1024 * 1024)).toFixed(2)} MB (${localRes.totalFrames} frames · ${localRes.durationSec.toFixed(1)}s)!`
          );
          return;
        }
        throw new Error(startRes.errorMessage || 'Không thể khởi tạo tác vụ xuất MP4 2D Legacy');
      }

      const jobId = startRes.data.job_id;
      activeV6ExportJobIdRef.current = jobId;
      let finalJob: any = null;
      const t0 = Date.now();
      while (Date.now() - t0 < 600_000) {
        await new Promise((r) => setTimeout(r, 1200));
        const stRes = await safeReadJson<any>(
          await fetch(resolveApiUrl(`/api/v1/director/v2/render-mp4/status/${encodeURIComponent(jobId)}`), {
            cache: 'no-store',
          })
        );
        if (!stRes.ok || !stRes.data) {
          throw new Error(stRes.errorMessage || 'Mất kết nối khi theo dõi xuất MP4 2D Legacy');
        }
        const job = stRes.data;
        const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
        setExportProgress({
          frame: Math.round(((storyboard.totalFrames || 100) * pct) / 100),
          totalFrames: storyboard.totalFrames || 100,
          percent: pct,
          effectiveFps: 30,
          memoryMb: 0,
          statusText: String(job.message || `Đang xuất MP4 2D Legacy (${pct}%)...`),
        });
        if (job.status === 'completed') {
          finalJob = job;
          break;
        }
        if (job.status === 'cancelled') {
          setLastExportInfo(job.message || 'Đã hủy tác vụ xuất MP4 2D.');
          return;
        }
        if (job.status === 'failed') {
          throw new Error(job.error || job.message || 'Xuất MP4 2D Legacy thất bại');
        }
      }
      if (!finalJob) {
        throw new Error('Hết thời gian chờ xuất MP4 2D Legacy.');
      }

      const previewUrl = resolveApiUrl(finalJob.preview_url || finalJob.videoUrl, true);
      const downloadUrl = resolveApiUrl(finalJob.download_url || finalJob.preview_url || finalJob.videoUrl, false);
      const fname = String(finalJob.filename || `${storyboard.storyId}_v6.mp4`);
      setExportedVideoUrl(previewUrl);
      setExportedDownloadUrl(downloadUrl);
      setExportedFilename(fname);
      if (finalJob.qa) {
        setExportQaReport(finalJob.qa as ExportQaReport);
      }
      const sizeMb = ((Number(finalJob.fileSizeBytes || 0)) / (1024 * 1024)).toFixed(2);
      setLastExportInfo(
        `Xuất MP4 2D Legacy thành công ${sizeMb} MB (${finalJob.totalFrames || 0} frames · ${Number(
          finalJob.durationSec || 0
        ).toFixed(1)}s · H.264 yuv420p + AAC +faststart)!`
      );
    } catch (err: any) {
      setLastExportInfo(`Lỗi xuất MP4: ${err?.message || String(err)}`);
    } finally {
      activeV6ExportJobIdRef.current = null;
      cancelV6ExportRequestedRef.current = false;
      setIsExporting(false);
    }
  };

  const handleCancelV6Export = async () => {
    const jobId = activeV6ExportJobIdRef.current;
    if (!jobId || cancelV6ExportRequestedRef.current) return;
    cancelV6ExportRequestedRef.current = true;
    setLastExportInfo('Đang gửi yêu cầu hủy xuất MP4 2D...');
    try {
      const response = await safeReadJson(await fetch(
        resolveApiUrl(`/api/v1/director/v2/render-mp4/cancel/${encodeURIComponent(jobId)}`),
        { method: 'POST' },
      ));
      if (!response.ok) throw new Error(response.errorMessage || 'Không gửi được yêu cầu hủy.');
    } catch (err: any) {
      cancelV6ExportRequestedRef.current = false;
      setLastExportInfo(`Lỗi hủy xuất MP4: ${err?.message || String(err)}`);
    }
  };

  const handleDownloadV6Mp4 = async () => {
    const targetUrl = exportedDownloadUrl || exportedVideoUrl;
    if (!targetUrl || isDownloadingV6) return;
    setIsDownloadingV6(true);
    try {
      await downloadVideoViaBlob(targetUrl, exportedFilename);
    } catch (err: any) {
      setLastExportInfo(`Lỗi tải xuống MP4: ${err?.message || String(err)}`);
    } finally {
      setIsDownloadingV6(false);
    }
  };

  const activeStageIdx = pipelineProgress
    ? PIPELINE_STAGES.findIndex((s) => s.id === pipelineProgress.stage)
    : -1;

  return (
    <div className="min-h-screen bg-[#110f1a] text-[#f5efe6] font-sans flex flex-col">
      <Header />
      {storyboard?.audioUrl && (
        <audio ref={audioRef} src={resolveApiUrl(storyboard.audioUrl)} preload="auto" />
      )}

      {/* Engine Version Switcher: V7 Infinite 3D Hybrid (Default) vs V6 2D Legacy */}
      <div className="max-w-[1520px] w-full mx-auto px-4 sm:px-6 pt-4">
        <div className="bg-[#191626] border border-[#2f2746] rounded-2xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Clapperboard className="w-4 h-4 text-amber-400" />
            <span className="text-xs sm:text-sm font-extrabold text-white">Xưởng Phim Hợp Nhất</span>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-amber-400/15 border border-amber-400/35 text-amber-200">
              {engineMode === 'v7_3d' ? 'Engine V7 · Infinite 3D Hybrid' : 'Engine V6 · 2D Legacy'}
            </span>
          </div>
          <div className="inline-flex bg-[#110f1a] p-1 rounded-xl border border-[#2b2440] gap-1">
            <button
              type="button"
              data-testid="btn-engine-v7"
              onClick={() => setEngineMode('v7_3d')}
              className={`px-3 py-1 rounded-lg text-xs font-extrabold transition ${
                engineMode === 'v7_3d'
                  ? 'bg-amber-400 text-slate-950 shadow'
                  : 'text-[#b7add0] hover:text-white'
              }`}
            >
              V7 Infinite 3D Hybrid (Khuyên dùng)
            </button>
            <button
              type="button"
              data-testid="btn-engine-v6"
              onClick={() => setEngineMode('v6_legacy')}
              className={`px-3 py-1 rounded-lg text-xs font-extrabold transition ${
                engineMode === 'v6_legacy'
                  ? 'bg-amber-400 text-slate-950 shadow'
                  : 'text-[#b7add0] hover:text-white'
              }`}
            >
              V6 2D Legacy
            </button>
          </div>
        </div>
      </div>

      {engineMode === 'v7_3d' ? (
        <main className="max-w-[1520px] w-full mx-auto px-4 sm:px-6 py-4 flex-1">
          <EngineV7Panel />
        </main>
      ) : (
      <main className="max-w-[1520px] w-full mx-auto px-4 sm:px-6 py-5 grid grid-cols-1 xl:grid-cols-12 gap-6 items-start flex-1">
        {/* LEFT COLUMN (~60%): 3 Clean Workflow Tabs */}
        <section className="xl:col-span-7 space-y-4">
          {/* Compact Top Title + 3-Tab Switcher */}
          <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Clapperboard className="w-4 h-4 text-amber-400" />
              <span className="text-sm font-extrabold text-white">2.5D Story Studio</span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-amber-400/15 border border-amber-400/35 text-amber-200">
                Engine V6
              </span>
            </div>

            <div className="grid grid-cols-3 gap-1 bg-[#110f1a] p-1 rounded-xl border border-[#2b2440]">
              {(
                [
                  { id: 'script', label: '1. Kịch bản & JSON' },
                  { id: 'beats', label: `2. Beats & Giọng${storyboard ? ` (${storyboard.beats.length})` : ''}` },
                  { id: 'export', label: '3. Xuất Video' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStudioTab(tab.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                    studioTab === tab.id
                      ? 'bg-amber-400 text-slate-950 shadow'
                      : 'text-[#b7add0] hover:text-white'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {/* TAB 1: Kịch bản & JSON (Unified Script + Free AI Bridge V3) */}
          {studioTab === 'script' && (
            <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-5 space-y-4 shadow-xl">
              {/* Compact Presets + Pacing Row */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                <div className="md:col-span-7 space-y-1.5">
                  <span className="text-[11px] font-semibold text-[#b8aed0] block">Kịch bản mẫu nhanh</span>
                  <div className="flex flex-wrap gap-1.5">
                    {SCRIPT_PRESETS.map((p, idx) => (
                      <button
                        key={p.id}
                        type="button"
                        data-testid={`preset-btn-${idx}`}
                        onClick={() => {
                          setActivePresetId(p.id);
                          setScriptText(p.script);
                          setPacingMode(p.defaultPacing);
                        }}
                        className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold transition truncate max-w-[200px] ${
                          activePresetId === p.id
                            ? 'bg-amber-400/20 border-amber-400/60 text-amber-100'
                            : 'bg-[#231e36] hover:bg-[#31294b] border-[#3a3159] text-white'
                        }`}
                        title={p.label}
                      >
                        {p.label.split('·')[0].trim()} · {p.badge.split('·')[0].trim()}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="md:col-span-5 space-y-1.5">
                  <span className="text-[11px] font-semibold text-[#b8aed0] block">Nhịp điệu (Pacing)</span>
                  <div className="grid grid-cols-3 gap-1 bg-[#110f1a] p-1 rounded-xl border border-[#2c2542]">
                    {(
                      [
                        { id: 'fast_viral', label: 'Nhanh' },
                        { id: 'slow_dread', label: 'Kinh dị' },
                        { id: 'balanced', label: 'Cân bằng' },
                      ] as const
                    ).map((pm) => (
                      <button
                        key={pm.id}
                        type="button"
                        onClick={() => setPacingMode(pm.id)}
                        className={`py-1.5 rounded-lg text-[11px] font-bold transition ${
                          pacingMode === pm.id
                            ? pm.id === 'slow_dread'
                              ? 'bg-teal-500/30 text-teal-100 border border-teal-400/50'
                              : 'bg-amber-400/20 text-amber-200 border border-amber-400/50'
                            : 'text-[#9e93ba] hover:text-white'
                        }`}
                      >
                        {pm.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Script Input + Collapsible Format Guide */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="text-xs font-bold text-white">Kịch bản tiếng Việt</label>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid="btn-toggle-format-guide"
                      onClick={() => setShowFormatGuide((v) => !v)}
                      className="px-2.5 py-1 rounded-lg bg-[#241f37] hover:bg-[#322b4d] border border-[#3f3560] text-[11px] font-semibold text-sky-200 flex items-center gap-1"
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
                      }}
                      className="px-2.5 py-1 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/40 text-[11px] font-bold text-amber-200 flex items-center gap-1"
                    >
                      <Wand2 className="w-3 h-3" />
                      Chèn mẫu chuẩn
                    </button>
                  </div>
                </div>

                {showFormatGuide && (
                  <div
                    data-testid="script-format-guide"
                    className="rounded-xl bg-[#120f1e] border border-[#382f57] p-3 text-[11px] font-mono space-y-1 text-[#bfb6d9]"
                  >
                    <div><span className="text-teal-300">[BỐI CẢNH]:</span> Mô tả phòng/không gian (tự dựng 2.5D Diorama)</div>
                    <div><span className="text-teal-300">[NHÂN VẬT]:</span> Tên (trang phục, đạo cụ) | Tên 2 (...)</div>
                    <div><span className="text-amber-300">[KỂ]:</span> Dẫn chuyện (khóa cứng miệng khép 100%)</div>
                    <div><span className="text-sky-300">[THOẠI - Tên]:</span> Lời thoại (nhép miệng theo âm thanh RMS)</div>
                  </div>
                )}

                <textarea
                  rows={6}
                  value={scriptText}
                  onChange={(e) => {
                    setScriptText(e.target.value);
                    setActivePresetId(null);
                  }}
                  placeholder="Dán bất kỳ kịch bản nào (đời thường, hài, kinh dị, y khoa, lịch sử, viễn tưởng...)..."
                  className="w-full rounded-xl bg-[#110f1a] border border-[#342c4e] p-3 text-sm text-[#f4eee5] focus:outline-none focus:border-amber-400 leading-relaxed"
                />
              </div>

              {/* Compact Multi-Mood BGM Pack Selector */}
              <div className="flex flex-wrap items-center justify-between gap-2 bg-[#120f1e] border border-[#2d2644] rounded-xl px-3 py-2">
                <span className="text-[11px] font-semibold text-[#c9c0df] flex items-center gap-1.5">
                  <Music className="w-3.5 h-3.5 text-amber-300" />
                  Gói Nhạc Nền (Multi-Mood BGM)
                </span>
                <select
                  data-testid="select-bgm-pack"
                  value={bgmPack}
                  onChange={(e) => setBgmPack(e.target.value as BgmPackV4)}
                  className="rounded-lg bg-[#1b162d] border border-[#3a3159] px-2.5 py-1 text-xs font-semibold text-white focus:outline-none focus:border-amber-400"
                >
                  {BGM_PACK_OPTIONS.map((opt) => (
                    <option key={opt.id} value={opt.id}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Action Row: Auto Generate + Copy V4 Prompt */}
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  data-testid="btn-generate-storyboard"
                  onClick={handleGenerateStoryboard}
                  disabled={isGenerating}
                  className="flex-1 min-w-[200px] py-2.5 px-4 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 hover:brightness-110 disabled:opacity-50 text-slate-950 font-extrabold text-xs sm:text-sm shadow-lg transition flex items-center justify-center gap-2"
                >
                  <Sparkles className="w-4 h-4" />
                  {isGenerating ? 'Đang dựng Storyboard...' : 'Tạo Storyboard Tự Động'}
                </button>
                <button
                  type="button"
                  onClick={handleCopyDirectorPrompt}
                  className="py-2.5 px-4 rounded-xl bg-[#272040] hover:bg-[#352b57] border border-[#4e3f7d] text-white font-bold text-xs flex items-center gap-2 transition"
                >
                  {copiedPrompt ? <Check className="w-4 h-4 text-emerald-300" /> : <Copy className="w-4 h-4 text-amber-300" />}
                  {copiedPrompt ? 'Đã Copy Prompt V5!' : 'Copy Prompt Đạo diễn AI V5 (0đ)'}
                </button>
                <button
                  type="button"
                  onClick={() => setShowLlmConfig((s) => !s)}
                  className="p-2.5 rounded-xl bg-[#141120] hover:bg-[#241e38] border border-[#30284a] text-[#b4a9cf] hover:text-white transition"
                  title="Cấu hình API Key (tùy chọn)"
                >
                  <Sliders className="w-4 h-4" />
                </button>
              </div>

              {showLlmConfig && (
                <div className="bg-[#120f1d] border border-[#2f2747] rounded-xl p-3 grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
                  <input
                    type="password"
                    value={geminiKey}
                    onChange={(e) => setGeminiKey(e.target.value)}
                    placeholder="GEMINI_API_KEY"
                    className="rounded-lg bg-[#1c172d] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="password"
                    value={openaiKey}
                    onChange={(e) => setOpenaiKey(e.target.value)}
                    placeholder="OPENAI_API_KEY"
                    className="rounded-lg bg-[#1c172d] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="text"
                    value={ollamaUrl}
                    onChange={(e) => setOllamaUrl(e.target.value)}
                    placeholder="OLLAMA_URL"
                    className="rounded-lg bg-[#1c172d] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                </div>
              )}

              {/* Free AI Bridge Universal 2D JSON Paste Box */}
              <div className="bg-[#120f1e] border border-[#372d58] rounded-xl p-3.5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-indigo-200 flex items-center gap-1.5">
                    <FileJson className="w-3.5 h-3.5 text-amber-300" />
                    Import JSON 2D Universal (nhận mọi JSON AI ngoài: scenes, beats, V1–V7)
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid="btn-copy-prompt-2d-universal"
                      onClick={handleCopyDirectorPrompt}
                      className="px-2.5 py-1.5 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/45 text-amber-200 font-bold text-xs flex items-center gap-1.5 transition"
                    >
                      {copiedPrompt ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedPrompt ? 'Đã Copy!' : 'Copy Prompt Chuẩn cho AI'}
                    </button>
                    <button
                      data-testid="btn-import-director-json"
                      type="button"
                      onClick={handleImportDirectorJson}
                      disabled={isGenerating}
                      className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-indigo-500 to-purple-500 hover:brightness-110 disabled:opacity-50 text-white font-extrabold text-xs flex items-center gap-1.5 transition"
                    >
                      <FileJson className="w-3.5 h-3.5" />
                      {isGenerating ? 'Đang nạp...' : 'Import JSON'}
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#d6cde8] bg-[#181429] border border-[#2f274a] rounded-lg px-2.5 py-1.5">
                  <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={autoDirector2d}
                      onChange={(e) => setAutoDirector2d(e.target.checked)}
                      className="accent-amber-400"
                    />
                    <span>Tự động nâng cấp đạo diễn (Auto-Director)</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={synthesizeAudio}
                      onChange={(e) => setSynthesizeAudio(e.target.checked)}
                      className="accent-amber-400"
                    />
                    <span>Lồng tiếng (TTS)</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={enableExplainer2d}
                      onChange={(e) => setEnableExplainer2d(e.target.checked)}
                      className="accent-amber-400"
                    />
                    <span>Chèn chữ giải thích (Explainer)</span>
                  </label>
                </div>
                <textarea
                  rows={4}
                  value={pastedJson}
                  onChange={(e) => setPastedJson(e.target.value)}
                  placeholder='Dán bất kỳ JSON nào từ Gemini / Claude / ChatGPT (kể cả có chữ dẫn, comment //, dấu phẩy thừa, mảng [...], hoặc scenes)...'
                  className="w-full rounded-lg bg-[#191529] border border-[#362c54] p-2.5 text-xs font-mono text-[#e9e3f8] focus:outline-none focus:border-indigo-400"
                />
                {importReport2d && (
                  <div className="rounded-lg bg-sky-950/50 border border-sky-400/45 p-2.5 text-[11px] text-sky-100 space-y-1">
                    <div className="font-bold text-sky-200">{importReport2d.summary}</div>
                    <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                      <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-sky-500/30 text-sky-200">
                        {importReport2d.outputBeatCount} beats · ~{importReport2d.estimatedDurationSec}s
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-amber-400/30 text-amber-200">
                        Thẻ giải thích: {importReport2d.explainerOverlayCount ?? 0}
                      </span>
                      {Array.isArray(importReport2d.moodPresetsApplied) && importReport2d.moodPresetsApplied.length > 0 && (
                        <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-emerald-400/30 text-emerald-200">
                          Mood VFX: {importReport2d.moodPresetsApplied.slice(0, 4).join(', ')}
                        </span>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Live SSE Progress + Status */}
              {pipelineProgress && (
                <div
                  data-testid="sse-pipeline-progress"
                  className="bg-[#120f1e] border border-[#352b54] rounded-xl p-3 space-y-2"
                >
                  <div className="flex items-center justify-between text-[11px] font-mono">
                    <span className="text-amber-300 font-bold">
                      {pipelineProgress.stage.toUpperCase()}
                      {pipelineProgress.totalBeats
                        ? ` (${pipelineProgress.completedBeats ?? 0}/${pipelineProgress.totalBeats})`
                        : ''}
                    </span>
                    <span className="text-emerald-300 font-bold">{Math.round(pipelineProgress.percent)}%</span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-[#241e38] overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-amber-400 via-emerald-400 to-indigo-400 transition-all duration-300"
                      style={{ width: `${Math.max(4, Math.min(100, pipelineProgress.percent))}%` }}
                    />
                  </div>
                  <div className="grid grid-cols-5 gap-1">
                    {PIPELINE_STAGES.map((st, idx) => {
                      const done = activeStageIdx > idx || pipelineProgress.stage === 'done';
                      const cur = activeStageIdx === idx && pipelineProgress.stage !== 'done';
                      return (
                        <div
                          key={st.id}
                          className={`text-center text-[9px] font-mono py-0.5 rounded border truncate px-1 ${
                            done
                              ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-300'
                              : cur
                              ? 'bg-amber-950/60 border-amber-400/60 text-amber-200 font-bold'
                              : 'bg-[#181427] border-[#2b2440] text-[#7b709c]'
                          }`}
                        >
                          {st.label}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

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
                    <Volume2 className="w-4 h-4 shrink-0" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                  )}
                  <span className="truncate">
                    {ttsEngineUsed === 'edge_tts_neural'
                      ? `Giọng khóa: ${audioMetaSummary?.lockedVoice || 'vi-VN-NamMinhNeural'} · ${audioMetaSummary?.narratorBeats ?? 0} Kể / ${audioMetaSummary?.dialogueBeats ?? 0} Thoại`
                      : `Cảnh báo TTS: ${ttsEngineUsed}`}
                  </span>
                </div>
              )}

              {semanticWarnings.length > 0 && (
                <div className="text-[11px] font-mono text-amber-200 bg-amber-950/30 border border-amber-500/35 rounded-xl p-2.5 space-y-1">
                  <div className="font-bold flex items-center gap-1 text-amber-300">
                    <ShieldCheck className="w-3.5 h-3.5" /> Kiểm duyệt tự động ({semanticWarnings.length}):
                  </div>
                  {semanticWarnings.slice(0, 4).map((w, i) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
              )}

              <p className="text-xs text-[#c7bddc] font-mono bg-[#120f1e] border border-[#2c2542] rounded-xl px-3 py-2">
                {statusMessage}
              </p>
            </div>
          )}

          {/* TAB 2: Beats, Đạo cụ & Giọng */}
          {studioTab === 'beats' && (
            <div className="space-y-4">
              {/* Compact Unified Voice Control */}
              <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-extrabold text-white flex items-center gap-1.5">
                    <Volume2 className="w-4 h-4 text-fuchsia-400" />
                    Giọng Đọc Đồng Bộ (Threads ↔ 2.5D)
                  </span>
                  <label className="inline-flex items-center gap-1.5 text-xs text-gray-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={synthesizeAudio}
                      onChange={(e) => setSynthesizeAudio(e.target.checked)}
                      className="accent-amber-400"
                    />
                    Bật tổng hợp TTS
                  </label>
                </div>
                {synthesizeAudio && (
                  <UnifiedVoicePanel
                    compact
                    sampleText={scriptText.split('\n')[0]?.slice(0, 120) || undefined}
                    onConfigSynced={(cfg: UnifiedVoiceConfig, p: UnifiedVoicePersona | null) => {
                      setUnifiedPersonaId(p?.personaId || cfg.defaultPersonaId || 'adam_viral_free');
                      setUnifiedVoiceId(p?.voiceId || cfg.defaultVoiceId || 'vi-VN-NamMinhNeural');
                    }}
                    onInsertEmotionTag={(tag) => setScriptText((prev) => `${prev}${prev.endsWith(' ') ? '' : ' '}${tag}`)}
                  />
                )}
              </div>

              {!storyboard ? (
                <div className="bg-[#191626] border border-dashed border-[#382f56] rounded-2xl p-10 text-center space-y-2">
                  <Layers className="w-9 h-9 text-amber-400/70 mx-auto" />
                  <p className="text-sm font-bold text-white">Chưa có Storyboard</p>
                  <p className="text-xs text-gray-400">
                    Quay lại Tab <strong>1. Kịch bản &amp; JSON</strong> để tạo tự động hoặc dán JSON V3/V2.
                  </p>
                </div>
              ) : (
                <>
                  {/* Compact Cast + Zones Summary */}
                  <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-extrabold text-white flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5 text-amber-400" />
                        Nhân vật ({storyboard.cast.length}) &amp; Bối cảnh ({storyboard.world.zones.length} Zones)
                      </span>
                      <span className="text-[11px] font-mono text-gray-400">
                        v{storyboard.version} · {storyboard.totalDurationSec.toFixed(1)}s
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      {storyboard.cast.map((ch) => (
                        <div
                          key={ch.id}
                          className="flex items-center gap-2 bg-[#120f1d] border border-[#2e2646] rounded-xl px-2.5 py-1.5"
                        >
                          {castPortraits[ch.id] && (
                            <img
                              src={castPortraits[ch.id]}
                              alt={ch.name}
                              className="w-8 h-8 rounded-lg object-contain bg-[#201b34]"
                            />
                          )}
                          <div className="text-[11px] leading-tight">
                            <div className="font-bold text-white">{ch.name}</div>
                            <div className="text-[10px] text-gray-400">
                              {ch.outfitStyle} · {ch.heldPropLabel || ch.heldProp}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* V4.6 Compact Horizontal Zone Scenery Strip (Thumbnails + 1-Click Backdrop Upload) */}
                    <div
                      data-testid="zone-scenery-strip"
                      className="pt-2 border-t border-white/10 space-y-2"
                    >
                      <div className="flex items-center justify-between text-[11px] text-teal-200 font-bold">
                        <span className="flex items-center gap-1.5">
                          <Compass className="w-3.5 h-3.5 text-teal-400" />
                          Bối cảnh Đa lớp ({storyboard.world.zones.length} Zones · 1-Click Đổi Ảnh Nền)
                        </span>
                      </div>
                      <div className="flex gap-2.5 overflow-x-auto pb-1">
                        {storyboard.world.zones.map((z) => {
                          const hasLayers = Boolean(
                            z.backdropLayers &&
                              (z.backdropLayers.far_bg || z.backdropLayers.mid_bg || z.backdropLayers.floor_stage)
                          );
                          const hasImg = Boolean(z.backdropImagePath);
                          const tierBadge = hasLayers ? 'SVG Đa lớp' : hasImg ? 'Ảnh nền' : 'Procedural';
                          const thumbSrc = zoneThumbs[z.id] || z.backdropImagePath || '';
                          return (
                            <div
                              key={z.id}
                              className="w-36 shrink-0 bg-[#120f1e] border border-[#2f2748] rounded-xl p-2 space-y-1.5"
                            >
                              <div className="w-full h-24 rounded-lg overflow-hidden bg-[#1a162b] border border-white/10 relative">
                                {thumbSrc ? (
                                  <img
                                    src={thumbSrc}
                                    alt={z.name}
                                    className="w-full h-full object-cover"
                                  />
                                ) : (
                                  <div className="w-full h-full flex items-center justify-center text-[10px] text-gray-500">
                                    {z.id}
                                  </div>
                                )}
                                <span className="absolute top-1 left-1 text-[9px] font-bold px-1.5 py-0.5 rounded bg-black/75 text-teal-200">
                                  {tierBadge}
                                </span>
                              </div>
                              <div className="text-[10px] font-bold text-white truncate" title={z.name}>
                                {z.name}
                              </div>
                              <label className="w-full cursor-pointer inline-flex items-center justify-center gap-1 py-1 px-2 rounded-lg bg-teal-500/15 hover:bg-teal-500/25 border border-teal-400/35 text-[10px] font-bold text-teal-200 transition">
                                <Upload className="w-3 h-3" />
                                {uploadingZoneId === z.id ? 'Đang tải...' : 'Đổi ảnh nền'}
                                <input
                                  type="file"
                                  accept="image/png,image/jpeg,image/webp"
                                  className="hidden"
                                  onChange={(e) => {
                                    const f = e.target.files?.[0] || null;
                                    void handleUploadZoneBackdrop(z.id, f);
                                    e.currentTarget.value = '';
                                  }}
                                />
                              </label>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>

                  {/* Compact Editable Beats List */}
                  <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-extrabold text-white flex items-center gap-1.5">
                        <Video className="w-4 h-4 text-amber-400" />
                        Danh sách Beats ({storyboard.beats.length})
                      </span>
                      <span className="text-[11px] text-gray-400">Nhấn beat để xem khung hình bên phải</span>
                    </div>

                    <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
                      {storyboard.beats.map((beat, idx) => {
                        const active = idx === selectedBeatIdx;
                        const frameBadge = getFramingBadge(beat.camera.framing);
                        const isDialogue = beat.speech.mode === 'dialogue';
                        const spkName = beat.speech.lipSyncTargetId
                          ? storyboard.cast.find((c) => c.id === beat.speech.lipSyncTargetId)?.name ||
                            beat.speech.lipSyncTargetId
                          : null;
                        const hasAppearanceChange = beat.staging.some((s) => Boolean(s.appearanceOverride));
                        const particleCount = beat.customParticles?.length || 0;
                        const overlayCount = beat.actionOverlays?.length || 0;

                        return (
                          <div
                            key={beat.beatId}
                            onClick={() => jumpToBeat(idx)}
                            className={`rounded-xl border p-2.5 flex gap-3 transition cursor-pointer ${
                              active
                                ? 'bg-[#211c33] border-amber-400/80 shadow'
                                : 'bg-[#120f1e] border-[#2d2644] hover:border-[#4b3e72]'
                            }`}
                          >
                            <div className="w-16 aspect-[9/16] rounded-lg overflow-hidden bg-black shrink-0 relative border border-white/10">
                              {thumbnails[idx] ? (
                                <img src={thumbnails[idx]} alt={beat.title} className="w-full h-full object-cover" />
                              ) : (
                                <div className="w-full h-full flex items-center justify-center text-[9px] text-gray-500">
                                  #{idx + 1}
                                </div>
                              )}
                              <span className="absolute top-1 left-1 text-[9px] font-mono font-bold px-1 rounded bg-black/75 text-amber-300">
                                #{idx + 1}
                              </span>
                            </div>

                            <div className="flex-1 min-w-0 space-y-1.5" onClick={(e) => e.stopPropagation()}>
                              <div className="flex flex-wrap items-center justify-between gap-1.5">
                                <div className="flex flex-wrap items-center gap-1">
                                  <span className={`text-[9px] font-extrabold font-mono px-1.5 py-0.5 rounded ${frameBadge.className}`}>
                                    {frameBadge.label}
                                  </span>
                                  <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-black/40 text-sky-200 border border-sky-500/30">
                                    {getCameraMoveLabel(beat.camera.moveType)}
                                  </span>
                                  {isDialogue ? (
                                    <span className="inline-flex items-center gap-0.5 text-[9px] font-bold px-1.5 py-0.5 rounded bg-sky-950/70 text-sky-200 border border-sky-400/40">
                                      <MessageSquareQuote className="w-2.5 h-2.5" />
                                      Thoại: {spkName}
                                    </span>
                                  ) : (
                                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-white/5 text-gray-300 border border-white/10">
                                      Kể (Miệng khép)
                                    </span>
                                  )}
                                  {hasAppearanceChange && (
                                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-fuchsia-500/20 text-fuchsia-200">
                                      Biến đổi
                                    </span>
                                  )}
                                  {particleCount > 0 && (
                                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-200">
                                      +{particleCount} hạt
                                    </span>
                                  )}
                                  {overlayCount > 0 && (
                                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200">
                                      +{overlayCount} overlay
                                    </span>
                                  )}
                                  {beat.crowdGroups && beat.crowdGroups.length > 0 && (
                                    <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200">
                                      +{beat.crowdGroups.reduce((s, g) => s + g.count, 0)} quần chúng
                                    </span>
                                  )}
                                </div>

                                <div className="flex items-center gap-1.5">
                                  <span className="text-[10px] font-mono text-gray-400">
                                    {beat.durationSec.toFixed(1)}s
                                  </span>
                                  <button
                                    type="button"
                                    onClick={() => void handlePreviewBeatVoice(idx)}
                                    disabled={previewingBeatId === beat.beatId}
                                    className="px-2 py-0.5 rounded-md bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/40 text-[10px] font-bold text-indigo-200"
                                  >
                                    {previewingBeatId === beat.beatId ? '...' : '▶ Nghe'}
                                  </button>
                                </div>
                              </div>

                              <textarea
                                rows={2}
                                value={beat.speech.text}
                                onChange={(e) => handleUpdateBeatText(idx, e.target.value)}
                                className="w-full rounded-lg bg-[#191529] border border-[#31294a] focus:border-amber-400 px-2.5 py-1.5 text-xs text-white outline-none leading-snug"
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* Collapsed-by-default Raw JSON Advanced Editor Accordion */}
                  <div className="bg-[#191626] border border-[#2f2746] rounded-2xl overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setShowRawJsonAccordion((v) => !v)}
                      className="w-full px-4 py-3 flex items-center justify-between text-xs font-bold text-gray-200 hover:bg-white/[0.03] transition"
                    >
                      <span className="flex items-center gap-2">
                        <FileJson className="w-4 h-4 text-indigo-300" />
                        Chỉnh JSON nâng cao (Storyboard V3/V2 thô)
                      </span>
                      {showRawJsonAccordion ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </button>

                    {showRawJsonAccordion && (
                      <div className="px-4 pb-4 space-y-2.5 border-t border-white/10 pt-3">
                        <textarea
                          rows={10}
                          value={rawJsonDraft}
                          onChange={(e) => setRawJsonDraft(e.target.value)}
                          className="w-full rounded-xl bg-[#100d19] border border-[#362c54] p-3 text-[11px] font-mono text-indigo-100 focus:outline-none focus:border-amber-400"
                        />
                        {rawJsonError && <p className="text-xs text-rose-300">{rawJsonError}</p>}
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() => void handleApplyRawJsonEdit()}
                            className="px-4 py-2 rounded-xl bg-indigo-500 hover:bg-indigo-400 text-white text-xs font-extrabold transition"
                          >
                            Áp dụng JSON vào Preview
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          )}

          {/* TAB 3: Xuất Video */}
          {studioTab === 'export' && (
            <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-5 space-y-4 shadow-xl">
              <h2 className="text-sm font-extrabold text-white flex items-center gap-2">
                <Download className="w-4 h-4 text-amber-400" />
                Cấu hình Xuất Video 9:16 (1080×1920 · 30fps)
              </h2>

              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2 bg-[#120f1e] border border-[#2e2646] rounded-xl px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-gray-200 flex items-center gap-2">
                    <Subtitles className="w-4 h-4 text-sky-300" />
                    Phụ đề Kinetic Subtitles (9:16)
                  </span>
                  <button
                    data-testid="btn-toggle-captions"
                    type="button"
                    onClick={() => setShowCaptions((v) => !v)}
                    className={`px-3 py-1 rounded-lg text-[11px] font-extrabold font-mono transition ${
                      showCaptions
                        ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-400/50'
                        : 'bg-white/5 text-gray-400 border border-white/10'
                    }`}
                  >
                    {showCaptions ? 'ON' : 'OFF'}
                  </button>
                </div>

                <div className="flex items-center justify-between gap-2 bg-[#120f1e] border border-[#2e2646] rounded-xl px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-gray-200 flex items-center gap-2">
                    <Music className="w-4 h-4 text-amber-300" />
                    Gói Nhạc Nền (Multi-Mood BGM)
                  </span>
                  <select
                    value={bgmPack}
                    onChange={(e) => setBgmPack(e.target.value as BgmPackV4)}
                    className="rounded-lg bg-[#1b162d] border border-[#3a3159] px-2.5 py-1 text-xs font-semibold text-white focus:outline-none focus:border-amber-400"
                  >
                    {BGM_PACK_OPTIONS.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex items-center justify-between gap-2 bg-[#120f1e] border border-[#2e2646] rounded-xl px-3.5 py-2.5">
                  <div className="text-xs">
                    <div className="font-semibold text-gray-200">Watermark Kênh (Đồng bộ Dashboard)</div>
                    <div className="text-[11px] text-gray-400">
                      {watermark.text || 'Chưa cấu hình'} · vị trí {watermark.position}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setUseWatermark((v) => !v)}
                    className={`px-3 py-1 rounded-lg text-[11px] font-extrabold font-mono transition ${
                      useWatermark
                        ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/50'
                        : 'bg-white/5 text-gray-400 border border-white/10'
                    }`}
                  >
                    {useWatermark ? 'ON' : 'OFF'}
                  </button>
                </div>
              </div>

              <button
                type="button"
                onClick={handleExportMP4}
                disabled={!storyboard || isExporting}
                className="w-full py-3 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 hover:brightness-110 disabled:opacity-50 text-slate-950 font-extrabold text-sm shadow-lg flex items-center justify-center gap-2 transition"
              >
                <Download className="w-4 h-4" />
                {isExporting ? 'Đang kết xuất MP4...' : 'Xuất Video MP4 (1080×1920)'}
              </button>

              {exportQaReport && (
                <div
                  data-testid="export-qa-badge"
                  className={`flex items-center gap-2 text-xs font-bold px-3.5 py-2.5 rounded-xl border ${
                    exportQaReport.passed
                      ? 'bg-emerald-950/45 border-emerald-500/45 text-emerald-200'
                      : 'bg-rose-950/45 border-rose-500/45 text-rose-200'
                  }`}
                >
                  <ShieldCheck className="w-4 h-4 shrink-0" />
                  <span>{exportQaReport.summary}</span>
                </div>
              )}

              {lastExportInfo && (
                <div
                  data-testid="export-result-banner"
                  className="text-xs font-mono text-emerald-200 bg-emerald-950/35 border border-emerald-500/35 rounded-xl p-3"
                >
                  {lastExportInfo}
                </div>
              )}

              {exportedVideoUrl && (
                <div className="bg-[#120f1e] border border-emerald-500/40 rounded-xl p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-extrabold text-emerald-300 truncate">
                      MP4 Đã Xuất: {exportedFilename}
                    </span>
                    <button
                      type="button"
                      data-testid="btn-download-v6-tab"
                      disabled={isDownloadingV6}
                      onClick={() => void handleDownloadV6Mp4()}
                      className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-extrabold text-xs"
                    >
                      <Download className="w-3.5 h-3.5" />
                      {isDownloadingV6 ? 'Đang tải...' : 'Tải xuống MP4'}
                    </button>
                  </div>
                  <video
                    key={exportedVideoUrl}
                    src={exportedVideoUrl}
                    controls
                    playsInline
                    preload="metadata"
                    className="w-full max-h-72 rounded-lg bg-black object-contain"
                  />
                </div>
              )}
            </div>
          )}
        </section>

        {/* RIGHT COLUMN (~40% Sticky): Live 9:16 WebGL Preview + Progress + Exported MP4 */}
        <aside className="xl:col-span-5 xl:sticky xl:top-16 space-y-4">
          <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-4 sm:p-5 space-y-3.5 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs sm:text-sm font-extrabold text-white flex items-center gap-2">
                <Film className="w-4 h-4 text-amber-400" />
                Xem Trước 9:16 (Live WebGL)
              </h2>
              {storyboard && (
                <span className="text-[11px] font-mono text-amber-300">
                  {(previewFrame / (storyboard.fps || 30)).toFixed(1)}s / {storyboard.totalDurationSec.toFixed(1)}s
                </span>
              )}
            </div>

            <div className="flex justify-center">
              <div className="rounded-2xl overflow-hidden border border-[#3e345c] bg-black shadow-2xl">
                <canvas
                  ref={previewCanvasRef}
                  width={1080}
                  height={1920}
                  className="block w-[240px] h-[426px] sm:w-[270px] sm:h-[480px]"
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
                  className="w-full accent-amber-400 cursor-pointer"
                />

                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={togglePlay}
                    className="flex-1 py-2 rounded-xl bg-[#2a2342] hover:bg-[#382f57] text-white text-xs font-bold flex items-center justify-center gap-1.5 transition"
                  >
                    {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                    {isPlaying ? 'Tạm dừng' : 'Phát thử'}
                  </button>
                  <button
                    data-testid="btn-render-mp4"
                    type="button"
                    onClick={handleExportMP4}
                    disabled={isExporting}
                    className="flex-[1.4] py-2 rounded-xl bg-gradient-to-r from-indigo-500 to-purple-500 hover:brightness-110 disabled:opacity-50 text-white text-xs font-extrabold flex items-center justify-center gap-1.5 transition"
                  >
                    <Download className="w-4 h-4" />
                    {isExporting ? 'Đang xuất...' : 'Xuất Video MP4'}
                  </button>
                </div>

                {exportProgress && (
                  <div className="bg-[#120f1e] rounded-xl p-3 space-y-1.5 text-xs font-mono border border-[#2f2747]">
                    <div className="flex justify-between text-amber-300">
                      <span className="truncate">{exportProgress.statusText}</span>
                      <span className="flex items-center gap-2 shrink-0">
                        {exportProgress.percent}%
                        {activeV6ExportJobIdRef.current && (
                          <button
                            type="button"
                            onClick={() => void handleCancelV6Export()}
                            disabled={cancelV6ExportRequestedRef.current}
                            className="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-400/40 text-rose-200 disabled:opacity-50"
                          >
                            {cancelV6ExportRequestedRef.current ? 'Đang hủy…' : 'Hủy'}
                          </button>
                        )}
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-[#2a2340] overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-amber-400 to-orange-500 transition-all"
                        style={{ width: `${exportProgress.percent}%` }}
                      />
                    </div>
                    <div className="flex justify-between text-[10px] text-[#a69bc4]">
                      <span>{exportProgress.effectiveFps} fps</span>
                      <span className="flex items-center gap-1">
                        <Cpu className="w-3 h-3" /> {exportProgress.memoryMb || 'N/A'} MB
                      </span>
                    </div>
                  </div>
                )}

                {lastExportInfo && (
                  <div
                    className={`text-[11px] font-mono rounded-xl p-2.5 border ${
                      lastExportInfo.startsWith('Lỗi')
                        ? 'text-rose-200 bg-rose-950/45 border-rose-500/45'
                        : 'text-emerald-200 bg-emerald-950/35 border-emerald-500/35'
                    }`}
                  >
                    {lastExportInfo}
                  </div>
                )}

                {exportedVideoUrl && (
                  <div className="bg-[#120f1e] border border-emerald-500/35 rounded-xl p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs gap-2">
                      <span className="font-bold text-emerald-300 truncate">MP4 Đã Xuất</span>
                      <button
                        type="button"
                        data-testid="btn-download-v6-sidebar"
                        disabled={isDownloadingV6}
                        onClick={() => void handleDownloadV6Mp4()}
                        className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-extrabold"
                      >
                        <Download className="w-3.5 h-3.5" />
                        {isDownloadingV6 ? 'Đang tải...' : 'Tải xuống'}
                      </button>
                    </div>
                    {exportQaReport && (
                      <div
                        className={`flex items-center gap-1.5 text-[11px] font-bold px-2.5 py-1.5 rounded-lg border ${
                          exportQaReport.passed
                            ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-200'
                            : 'bg-rose-950/50 border-rose-500/40 text-rose-200'
                        }`}
                      >
                        <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                        <span className="truncate">{exportQaReport.summary}</span>
                      </div>
                    )}
                    <video
                      key={exportedVideoUrl}
                      src={exportedVideoUrl}
                      controls
                      playsInline
                      preload="metadata"
                      className="w-full max-h-56 rounded-lg bg-black object-contain"
                    />
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      </main>
      )}
    </div>
  );
};

export default StoryStudio25DPage;
