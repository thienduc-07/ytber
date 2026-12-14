import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Header } from '../components/layout/Header';
import {
  DEFAULT_WATERMARK,
  safeReadJson,
  type WatermarkConfig,
  type WatermarkPosition,
  type WatermarkStyle,
} from '../utils/safeFetch';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  EyeOff,
  Film,
  Flame,
  FlipHorizontal,
  Gamepad2,
  Image as ImageIcon,
  KeyRound,
  Link2,
  Loader2,
  MessageSquare,
  Monitor,
  Move,
  Music,
  Palette,
  Play,
  Plus,
  RefreshCw,
  Scissors,
  Search,
  ShieldCheck,
  Sliders,
  Smartphone,
  Sparkles,
  Sticker,
  Subtitles,
  Tag,
  Trash2,
  Tv,
  Upload,
  Volume2,
  Wand2,
  X,
  Youtube,
  Zap,
} from 'lucide-react';

type EmotionType =
  | 'laugh'
  | 'shock'
  | 'angry'
  | 'sad'
  | 'love'
  | 'thinking'
  | 'sarcastic'
  | 'neutral';

type ReactionEmotionType = 'laugh' | 'shock' | 'disgust' | 'cry' | 'angry' | 'slap' | 'plot_twist';
type MemeStyle = 'auto' | 'kinetic_slam' | 'zoom_shake' | 'comic_burst' | 'vhs_glitch';
type AspectRatio = '16:9' | '9:16';
type TransitionStyle = 'clean_pop' | 'cut' | 'tv_glitch_flash';
type OutroStyle = 'punch_out' | 'tv_static' | 'none';
type MemePlacement = 'below_card' | 'top_right_corner' | 'fullscreen_cutaway';
type MemePairMode = 'none' | 'single' | 'setup_payoff' | 'dual_corner';
type MemeZone = 'bottom_free' | 'top_right_free' | 'fullscreen_cutaway';
type AttachedMediaRevealMode = 'after_text' | 'with_text' | 'off';

interface AttachedMediaSpec {
  enabled: boolean;
  revealMode: AttachedMediaRevealMode;
  displayDurationSec: number;
  sfxId: string;
}

type WiggleStyle =
  | 'wiggle_pendulum'
  | 'bounce_hop'
  | 'shake_intense'
  | 'float_wobble';

type AnchorCorner = 'top_right' | 'bottom_right' | 'bottom_left';
type ThemeMode = 'light' | 'dark';
type BackgroundType = 'youtube_minecraft' | 'video' | 'gradient' | 'post_media';
type OpCardSize = 'large' | 'compact' | 'hidden';
type BackgroundBlurLevel = 'none' | 'light' | 'medium';
type StickerZone =
  | 'auto_free_space'
  | 'top_left_free'
  | 'top_right_free'
  | 'mid_left_free'
  | 'mid_right_free'
  | 'bottom_left_free'
  | 'bottom_right_free'
  | 'above_subtitles'
  | 'card_top_right'
  | 'card_bottom_right'
  | 'custom';

type TTSProviderType = 'edge_tts_expressive' | 'elevenlabs_v3';
type ElevenStabilityMode = 'creative' | 'natural' | 'robust';

interface VoiceProfile {
  personaId?: string;
  gender?: 'male' | 'female' | 'neutral';
  voiceId: string;
  rate: string;
  pitch: string;
  eqPreset?: string;
  pitchFactor?: number;
  label: string;
}

interface WordTiming {
  word: string;
  startMs: number;
  endMs: number;
}

interface MemePairSpec {
  mode: MemePairMode;
  presetId?: string | null;
  primaryReactionId?: string | null;
  secondaryReactionId?: string | null;
  primaryZone: MemeZone;
  secondaryZone: MemeZone;
  sfxId: string;
  chromaKeyGreen: boolean;
  primaryAssetPath?: string | null;
  secondaryAssetPath?: string | null;
  primaryAssetUrl?: string | null;
  secondaryAssetUrl?: string | null;
}

interface MemePairPresetInfo {
  id: string;
  name: string;
  mode: MemePairMode;
  emotions: string[];
  description: string;
  primaryHint: string;
  secondaryHint: string;
  primaryEmotion: ReactionEmotionType;
  secondaryEmotion: ReactionEmotionType;
  primaryZone: MemeZone;
  secondaryZone: MemeZone;
  defaultSfxId: string;
}

interface MemeCatalogItem {
  id: string;
  title: string;
  emotion: ReactionEmotionType;
  source: 'curated' | 'tenor' | 'giphy' | 'youtube_greenscreen';
  previewUrl?: string | null;
  downloadUrl?: string | null;
  youtubeQuery?: string | null;
  chromaKeyGreen: boolean;
  kind: 'video' | 'gif' | 'image';
  tags: string[];
}

interface AiDirectPlanResponse {
  post: ThreadsPostData;
  pacingProfile: 'micro_short' | 'viral_escalation';
  pacingLabel: string;
  summary: string;
  estimatedDurationSec: number;
  hookHeadline: string;
  useHookHeadline: boolean;
  recommendedTransition: TransitionStyle;
  recommendedOutro: OutroStyle;
  recommendedBgmId: string;
  recommendedPostSpeed: number;
  memeComboCount: number;
  beats: Array<{
    itemId: string;
    role: string;
    displayName: string;
    emotion: EmotionType;
    personaId: string;
    punchlineReveal: boolean;
    stackedWithPrev: boolean;
    memePairMode: MemePairMode;
    memePairPresetId?: string | null;
    note: string;
  }>;
}

interface ReactionPunchlineSpec {
  enabled: boolean;
  reactionId?: string;
  assetId?: string | null;
  assetPath?: string | null;
  assetUrl?: string | null;
  type?: 'video' | 'image' | 'none';
  emotion?: ReactionEmotionType;
  sfxId: string;
  memeStyle?: MemeStyle;
  placement?: MemePlacement;
  chromaKeyGreen?: boolean;
  durationSec: number;
  useAssetAudio: boolean;
}

interface StickerPlacement {
  stickerId?: string | null;
  stickerPath?: string | null;
  stickerUrl?: string | null;
  wiggleStyle: WiggleStyle;
  zone: StickerZone;
  xNorm: number;
  yNorm: number;
  scale: number;
  rotationBaseDeg?: number;
  flipX: boolean;
}

interface TTSEngineConfig {
  provider: TTSProviderType;
  elevenApiKey?: string;
  elevenBaseUrl: string;
  elevenModelId: string;
  stabilityMode: ElevenStabilityMode;
  maleVoiceId?: string;
  femaleVoiceId?: string;
  maleVoiceIds?: string[];
  femaleVoiceIds?: string[];
  postSpeed: number;
  smartTrimSilence: boolean;
  autoProsodyTags: boolean;
  autoElongateEmphasis: boolean;
  dramaticPacing?: boolean;
  customPronunciationDict?: Record<string, string>;
}

interface ThreadsItem {
  id: string;
  role: 'op' | 'comment' | 'reply';
  username: string;
  displayName: string;
  avatarUrl?: string | null;
  avatarLocalPath?: string | null;
  isVerified: boolean;
  timeAgo: string;
  displayText: string;
  ttsText: string;
  likeCount: number;
  replyCount: number;
  mediaUrls: string[];
  localMediaPaths?: string[];
  mediaPreviewUrls?: string[];
  attachedMedia?: AttachedMediaSpec | null;
  isAuthorReply: boolean;
  parentCommentId?: string | null;
  gender?: 'male' | 'female' | 'neutral';
  emotion: EmotionType;
  wiggleStyle: WiggleStyle;
  anchorCorner: AnchorCorner;
  stickerId?: string | null;
  stickerPath?: string | null;
  stickerUrl?: string | null;
  stickers: StickerPlacement[];
  sfxTransitionId?: string | null;
  reactionPunchline?: ReactionPunchlineSpec | null;
  memePair?: MemePairSpec | null;
  punchlineReveal?: boolean;
  stackedWithPrev?: boolean;
  voiceProfile: VoiceProfile;
  enabled: boolean;
  audioDurationMs?: number | null;
  wordTimings?: WordTiming[];
  trimStartMs?: number;
  trimEndMs?: number;
  cutRanges?: number[][];
  waveformPeaks?: number[];
  previewAudioUrl?: string | null;
}

interface ThreadsPostData {
  url: string;
  resolvedUrl?: string | null;
  source: 'playwright' | 'http' | 'manual' | 'mock';
  topicTitle?: string | null;
  op: ThreadsItem;
  comments: ThreadsItem[];
  commentPool?: ThreadsItem[];
  strictCountNote?: string | null;
  verifiedCommentCount?: number;
  warnings: string[];
}

interface RenderSettings {
  aspectRatio: AspectRatio;
  hideThreadId: boolean;
  showTopicHookIntro: boolean;
  enableTopicHook: boolean;
  outroStyle: OutroStyle;
  enableTvStaticOutro: boolean;
  transitionStyle: TransitionStyle;
  enableReactionPunchlines: boolean;
  preferAdamOp?: boolean;
  watermark?: WatermarkConfig | null;
  theme: ThemeMode;
  backgroundType: BackgroundType;
  backgroundAsset?: string | null;
  backgroundBlur: BackgroundBlurLevel;
  randomStartOffset: boolean;
  opCardSize: OpCardSize;
  showSubtitles: boolean;
  showSticker: boolean;
  defaultWiggleStyle: WiggleStyle;
  bgmId: string;
  bgmVolumeDb: number;
  sfxEnabled: boolean;
  maxComments: number;
  targetDurationSec: number;
  ttsConfig: TTSEngineConfig;
}

interface SfxAssetInfo {
  id: string;
  name: string;
  filename: string;
  url: string;
  category: string;
}

interface ReactionAssetInfo {
  id: string;
  name: string;
  emotion: ReactionEmotionType;
  filename: string;
  url: string;
  thumbnailUrl?: string | null;
  type?: 'video' | 'image';
  kind?: 'video' | 'gif' | 'image';
  defaultSfxId?: string;
  chromaKeyGreen?: boolean;
  isCustom: boolean;
}

interface YouTubeBgSearchResult {
  videoId: string;
  title: string;
  channel: string;
  durationSec: number;
  thumbnailUrl?: string | null;
  url: string;
}

interface EnvironmentHealth {
  playwrightInstalled: boolean;
  chromiumReady: boolean;
  ytDlpReady: boolean;
  ffmpegReady: boolean;
  missing: string[];
  installCommand: string;
}

interface StickerAssetInfo {
  id: string;
  emotion: EmotionType;
  filename: string;
  url: string;
  isAnimated: boolean;
  hasOutline: boolean;
}

interface BgmAssetInfo {
  id: string;
  name: string;
  filename: string;
  url: string;
}

interface BackgroundAssetInfo {
  id: string;
  name: string;
  filename: string;
  url: string;
  videoUrl: string;
  thumbnailUrl?: string | null;
  category: string;
  durationSec: number;
  isCustom: boolean;
  kind: 'video' | 'image';
}

interface ElevenVoiceInfo {
  voiceId: string;
  name: string;
  category: string;
  labels: Record<string, string>;
}

interface AssetsInventory {
  stickersByEmotion: Record<string, StickerAssetInfo[]>;
  bgmList: BgmAssetInfo[];
  sfxList?: SfxAssetInfo[];
  backgrounds: BackgroundAssetInfo[];
  reactions?: ReactionAssetInfo[];
  memePairPresets?: MemePairPresetInfo[];
  voiceProfiles: VoiceProfile[];
  emotionTags: Record<string, string>;
}

interface JobStatus {
  jobId: string;
  status: 'queued' | 'fetching' | 'planning' | 'tts' | 'rendering' | 'muxing' | 'done' | 'error';
  progress: number;
  message: string;
  videoUrl?: string | null;
  durationSec?: number | null;
  itemCount: number;
  error?: string | null;
  post?: ThreadsPostData | null;
  audioQa?: {
    videoResolution?: string;
    videoOk?: boolean;
    hasAudioStream?: boolean;
    audioMaxDb?: number;
    audioMeanDb?: number;
    voiceMaxDb?: number;
    voiceMeanDb?: number;
    voiceSegmentsAudible?: number;
    voiceSegmentsTotal?: number;
    watermarkActive?: boolean;
    watermarkText?: string | null;
  } | null;
  meta?: Record<string, any>;
}

const REACTION_EMOTION_LABELS: Record<ReactionEmotionType, string> = {
  laugh: '😂 Cười xỉu',
  shock: '😱 Sốc / Đứng hình',
  disgust: '🤢 Eo ơi / Kỳ cục',
  cry: '😭 Khóc / Tủi',
  angry: '😡 Tức / Cọc',
  slap: '💥 Vả mặt / Hài',
  plot_twist: '🌀 Plot Twist',
};

const MEME_STYLE_OPTIONS: Array<{ id: MemeStyle; label: string }> = [
  { id: 'auto', label: '✨ Tự động xoay vòng' },
  { id: 'kinetic_slam', label: '💥 Kinetic Slam (Đập rung)' },
  { id: 'zoom_shake', label: '⚡ Zoom Shake (Phóng lắc)' },
  { id: 'comic_burst', label: '🌟 Comic Burst (Tia sáng)' },
  { id: 'vhs_glitch', label: '📺 VHS Glitch (Nhiễu băng)' },
];

function normalizeClientFingerprint(text: string): string {
  return (text || '')
    .toLowerCase()
    .replace(/^@[a-z0-9_.]+\s*/i, '')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function isHandleLikeName(dn: string, un: string): boolean {
  const cleanDn = (dn || '').trim();
  const cleanUn = (un || '').trim().replace(/^@+/, '');
  if (!cleanDn || cleanDn.startsWith('@')) return true;
  if (cleanUn && cleanDn.replace(/^@+/, '').toLowerCase() === cleanUn.toLowerCase()) {
    if (!cleanDn.includes(' ') || /[_.\d]/.test(cleanDn)) return true;
  }
  return !cleanDn.includes(' ') && cleanDn.length <= 30 && (/_/.test(cleanDn) || /\.[a-z0-9]{1,8}$/.test(cleanDn) || /[a-z]\d{2,}/.test(cleanDn));
}

export function resolvePreviewVisibleName(item: ThreadsItem, hideThreadId: boolean): string {
  if (!hideThreadId) return item.displayName || item.username;
  if (!isHandleLikeName(item.displayName, item.username)) {
    const cleaned = (item.displayName || '').replace(/@[A-Za-z0-9_.]+/g, '').trim();
    if (cleaned) return cleaned;
  }
  return item.role === 'op' || item.isAuthorReply ? 'Chủ bài viết' : 'Bạn đọc ẩn danh';
}

const DEFAULT_EMOTION_TAGS: Record<string, string> = {
  shouting: 'hô to',
  screaming: 'hét to',
  excited: 'hào hứng',
  energetic: 'nhiệt huyết',
  explaining: 'giảng giải',
  raised: 'lên giọng',
  annoyed: 'khó chịu',
  scolding: 'quát mắng',
  sigh: 'thở dài',
  whisper: 'nói thầm',
  happy: 'vui vẻ',
  sad: 'buồn bã',
  shock: 'sốc',
  relief: 'nhẹ nhõm',
  chuckles: 'cười khúc khích',
};

const EMOTION_LABELS: Record<EmotionType, { label: string; badge: string }> = {
  laugh: { label: 'Cười hài', badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  shock: { label: 'Sốc / Bất ngờ', badge: 'bg-sky-500/20 text-sky-300 border-sky-500/40' },
  angry: { label: 'Phẫn nộ', badge: 'bg-rose-500/20 text-rose-300 border-rose-500/40' },
  sad: { label: 'Buồn / Tủi', badge: 'bg-indigo-500/20 text-indigo-300 border-indigo-500/40' },
  love: { label: 'Ngọt / Thả tim', badge: 'bg-pink-500/20 text-pink-300 border-pink-500/40' },
  thinking: { label: 'Thắc mắc', badge: 'bg-yellow-500/20 text-yellow-300 border-yellow-500/40' },
  sarcastic: { label: 'Cà khịa', badge: 'bg-purple-500/20 text-purple-300 border-purple-500/40' },
  neutral: { label: 'Bình thường', badge: 'bg-slate-500/20 text-slate-300 border-slate-500/40' },
};

const WIGGLE_LABELS: Array<{ id: WiggleStyle; label: string }> = [
  { id: 'wiggle_pendulum', label: 'Lắc con lắc (±8°)' },
  { id: 'bounce_hop', label: 'Nhún nhảy đàn hồi' },
  { id: 'shake_intense', label: 'Rung mạnh (Sốc/Cọc)' },
  { id: 'float_wobble', label: 'Trôi bồng bềnh' },
];

const STICKER_ZONE_OPTIONS: Array<{ id: StickerZone; label: string }> = [
  { id: 'auto_free_space', label: '✨ Tự động tìm vùng trống (Khuyên dùng)' },
  { id: 'bottom_right_free', label: 'Góc trống Dưới-Phải' },
  { id: 'bottom_left_free', label: 'Góc trống Dưới-Trái' },
  { id: 'above_subtitles', label: 'Khoảng trống trên Phụ đề' },
  { id: 'mid_right_free', label: 'Khoảng trống Giữa-Phải' },
  { id: 'mid_left_free', label: 'Khoảng trống Giữa-Trái' },
  { id: 'top_right_free', label: 'Góc trống Trên-Phải' },
  { id: 'top_left_free', label: 'Góc trống Trên-Trái' },
  { id: 'card_top_right', label: 'Mép trên-phải Thẻ' },
  { id: 'card_bottom_right', label: 'Mép dưới-phải Thẻ' },
  { id: 'custom', label: '🎯 Kéo thả tự do (Custom)' },
];

const WIGGLE_CLASS_MAP: Record<WiggleStyle, string> = {
  wiggle_pendulum: 'animate-sticker-pendulum',
  bounce_hop: 'animate-sticker-bounce',
  shake_intense: 'animate-sticker-shake',
  float_wobble: 'animate-sticker-float',
};

function zonePreviewPercent(pl: StickerPlacement): { leftPct: number; topPct: number } {
  switch (pl.zone) {
    case 'custom':
      return { leftPct: Math.round(pl.xNorm * 100), topPct: Math.round(pl.yNorm * 100) };
    case 'top_left_free':
      return { leftPct: 20, topPct: 16 };
    case 'top_right_free':
      return { leftPct: 80, topPct: 16 };
    case 'mid_left_free':
      return { leftPct: 18, topPct: 50 };
    case 'mid_right_free':
      return { leftPct: 82, topPct: 50 };
    case 'bottom_left_free':
      return { leftPct: 22, topPct: 72 };
    case 'bottom_right_free':
      return { leftPct: 78, topPct: 72 };
    case 'above_subtitles':
      return { leftPct: 76, topPct: 75 };
    case 'card_top_right':
      return { leftPct: 79, topPct: 44 };
    case 'card_bottom_right':
      return { leftPct: 78, topPct: 67 };
    default:
      return { leftPct: 77, topPct: 72 };
  }
}

export const ThreadsStudioPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const [urlInput, setUrlInput] = useState(() => searchParams.get('url') || '');
  const [manualText, setManualText] = useState('');
  const [showManualFallback, setShowManualFallback] = useState(false);

  const [settings, setSettings] = useState<RenderSettings>(() => {
    const savedKey = localStorage.getItem('ytber_threads_eleven_key') || '';
    const savedBase = localStorage.getItem('ytber_threads_eleven_base_url') || 'https://api.elevenlabs.io';
    const savedMale = localStorage.getItem('ytber_threads_eleven_male') || '';
    const savedFemale = localStorage.getItem('ytber_threads_eleven_female') || '';
    const savedMales = (localStorage.getItem('ytber_threads_eleven_males') || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const savedFemales = (localStorage.getItem('ytber_threads_eleven_females') || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    let savedDict: Record<string, string> = {};
    try {
      const rawDict = localStorage.getItem('ytber_threads_custom_dict');
      if (rawDict) savedDict = JSON.parse(rawDict);
    } catch {
      savedDict = {};
    }
    return {
      aspectRatio: '9:16',
      hideThreadId: true,
      showTopicHookIntro: false,
      enableTopicHook: false,
      outroStyle: 'punch_out',
      enableTvStaticOutro: false,
      transitionStyle: 'clean_pop',
      enableReactionPunchlines: true,
      preferAdamOp: false,
      watermark: null,
      theme: 'light',
      backgroundType: 'youtube_minecraft',
      backgroundAsset: null,
      backgroundBlur: 'none',
      randomStartOffset: true,
      opCardSize: 'large',
      showSubtitles: false,
      showSticker: true,
      defaultWiggleStyle: 'wiggle_pendulum',
      bgmId: 'playful_arcade_bossa',
      bgmVolumeDb: -22,
      sfxEnabled: true,
      maxComments: 6,
      targetDurationSec: 50,
      ttsConfig: {
        provider: 'edge_tts_expressive',
        elevenApiKey: savedKey,
        elevenBaseUrl: savedBase,
        elevenModelId: 'eleven_v3',
        stabilityMode: 'creative',
        maleVoiceId: savedMale,
        femaleVoiceId: savedFemale,
        maleVoiceIds: savedMales,
        femaleVoiceIds: savedFemales,
        postSpeed: 1.18,
        smartTrimSilence: true,
        autoProsodyTags: true,
        autoElongateEmphasis: false,
        dramaticPacing: true,
        customPronunciationDict: savedDict,
      },
    };
  });

  const [envHealth, setEnvHealth] = useState<EnvironmentHealth | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);

  // V5 Channel Watermark synced with Dashboard + Quick Minecraft 3D Downloader
  const [watermark, setWatermark] = useState<WatermarkConfig>(DEFAULT_WATERMARK);
  const [showWatermarkModal, setShowWatermarkModal] = useState(false);
  const [savingWatermark, setSavingWatermark] = useState(false);
  const [quickDownloadingMc, setQuickDownloadingMc] = useState(false);

  const [assets, setAssets] = useState<AssetsInventory | null>(null);
  const [elevenVoices, setElevenVoices] = useState<ElevenVoiceInfo[]>([]);
  const [loadingVoices, setLoadingVoices] = useState(false);

  // Streamlined V3 UI Layout state (Top 1-row bar + Left 3 tabs + Right sticky preview + 1 collapsed advanced drawer)
  const [threadsTab, setThreadsTab] = useState<'source' | 'cards' | 'export'>('cards');
  const [showAdvancedDrawer, setShowAdvancedDrawer] = useState(false);
  const [expandedCardIds, setExpandedCardIds] = useState<Record<string, boolean>>({});
  const toggleCardExtra = (id: string) =>
    setExpandedCardIds((prev) => ({ ...prev, [id]: !prev[id] }));

  const [post, setPost] = useState<ThreadsPostData | null>(null);
  const [estimatedSec, setEstimatedSec] = useState<number>(0);
  const [selectedPreviewId, setSelectedPreviewId] = useState<string>('op');

  // V4 Comment Pool, Exclusion Tracking, Auto-Normalize & Custom Pronunciation Dictionary
  const [rejectedIds, setRejectedIds] = useState<string[]>([]);
  const [rejectedFingerprints, setRejectedFingerprints] = useState<string[]>([]);
  const [isFetchingMore, setIsFetchingMore] = useState(false);
  const [normalizingId, setNormalizingId] = useState<string | null>(null);
  const [showDictModal, setShowDictModal] = useState(false);
  const [dictKeyInput, setDictKeyInput] = useState('');
  const [dictValInput, setDictValInput] = useState('');

  const [isFetching, setIsFetching] = useState(false);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Per-item textarea cursor refs & preview-tts state
  const textareaRefs = useRef<Record<string, HTMLTextAreaElement | null>>({});
  const [previewLoadingId, setPreviewLoadingId] = useState<string | null>(null);
  const [cutDraft, setCutDraft] = useState<Record<string, { startMs: number; endMs: number }>>({});

  // Sticker Modal state (supports picking, batch upload, & delete)
  const [pickerContext, setPickerContext] = useState<{ itemId: string | null; slotIdx: number } | null>(null);
  const [pickerEmotionFilter, setPickerEmotionFilter] = useState<string>('all');
  const [uploadEmotion, setUploadEmotion] = useState<EmotionType>('laugh');
  const [uploadOutline, setUploadOutline] = useState(true);
  const [isUploadingSticker, setIsUploadingSticker] = useState(false);
  const stickerUploadInputRef = useRef<HTMLInputElement | null>(null);

  // Gameplay Background Manager Modal + YouTube Search
  const [showBgModal, setShowBgModal] = useState(false);
  const [bgModalTab, setBgModalTab] = useState<'library' | 'youtube'>('library');
  const [ytQuery, setYtQuery] = useState('minecraft game parkour no copyright gameplay');
  const [ytResults, setYtResults] = useState<YouTubeBgSearchResult[]>([]);
  const [searchingYt, setSearchingYt] = useState(false);
  const [downloadingYtId, setDownloadingYtId] = useState<string | null>(null);
  const [bgUploadName, setBgUploadName] = useState('');
  const [bgUploadCat, setBgUploadCat] = useState('minecraft');
  const [isUploadingBg, setIsUploadingBg] = useState(false);
  const bgUploadInputRef = useRef<HTMLInputElement | null>(null);

  // Reaction Meme & 14+ SFX Modal + V6 Online Meme Library
  const [showReactionsModal, setShowReactionsModal] = useState(false);
  const [reactionsModalTab, setReactionsModalTab] = useState<'local' | 'online'>('local');
  const [reactionUploadEmotion, setReactionUploadEmotion] = useState<ReactionEmotionType>('laugh');
  const [reactionUploadName, setReactionUploadName] = useState('');
  const [reactionUploadChromaGreen, setReactionUploadChromaGreen] = useState(false);
  const [isUploadingReaction, setIsUploadingReaction] = useState(false);
  const reactionUploadInputRef = useRef<HTMLInputElement | null>(null);
  const sfxUploadInputRef = useRef<HTMLInputElement | null>(null);

  // V6 Online Meme Search & Import state
  const [onlineMemeQuery, setOnlineMemeQuery] = useState('');
  const [onlineMemeEmotion, setOnlineMemeEmotion] = useState<string>('all');
  const [onlineMemeSource, setOnlineMemeSource] = useState<'all' | 'curated' | 'youtube_greenscreen'>('all');
  const [onlineMemeResults, setOnlineMemeResults] = useState<MemeCatalogItem[]>([]);
  const [searchingOnlineMemes, setSearchingOnlineMemes] = useState(false);
  const [importingMemeId, setImportingMemeId] = useState<string | null>(null);

  // V6 5-Step Pipeline + AI Content Director + Manual Comment Creator + Unified Voice Sync
  const [activePipelineStep, setActivePipelineStep] = useState<1 | 2 | 3 | 4 | 5>(1);
  const [aiDirectorPlan, setAiDirectorPlan] = useState<AiDirectPlanResponse | null>(null);
  const [aiDirectorAngle, setAiDirectorAngle] = useState<'auto' | 'comedy' | 'dramatic' | 'fast_punch'>('auto');
  const [aiDirectorSeed, setAiDirectorSeed] = useState(0);
  const [isAiDirecting, setIsAiDirecting] = useState(false);
  const [showAddManualCmt, setShowAddManualCmt] = useState(false);
  const [manualCmtName, setManualCmtName] = useState('');
  const [manualCmtText, setManualCmtText] = useState('');
  const [manualCmtEmotion, setManualCmtEmotion] = useState<EmotionType>('laugh');
  const [savingUnifiedVoice, setSavingUnifiedVoice] = useState(false);
  const [unifiedVoiceSavedToast, setUnifiedVoiceSavedToast] = useState(false);
  const [uploadingAttachedMediaItemId, setUploadingAttachedMediaItemId] = useState<string | null>(null);

  // Interactive Drag & Drop Sticker Preview state
  const miniCanvasRef = useRef<HTMLDivElement | null>(null);
  const [draggingSlot, setDraggingSlot] = useState<{ itemId: string; slotIdx: number } | null>(null);

  const loadAssets = async () => {
    try {
      const resp = await fetch('/api/v1/threads/assets');
      const res = await safeReadJson<AssetsInventory>(resp);
      if (res.ok && res.data) {
        setAssets(res.data);
        const realMc = res.data.backgrounds.find((b) => b.isCustom);
        if (!settings.backgroundAsset && res.data.backgrounds.length > 0) {
          setSettings((prev) => ({ ...prev, backgroundAsset: (realMc || res.data!.backgrounds[0]).id }));
        }
      }
    } catch {
      // Non-fatal
    }
  };

  const loadWatermark = async () => {
    try {
      const resp = await fetch('/api/v1/threads/watermark');
      const res = await safeReadJson<WatermarkConfig>(resp);
      if (res.ok && res.data) {
        setWatermark(res.data);
      }
    } catch {
      // Keep default
    }
  };

  const loadUnifiedVoiceConfig = async () => {
    try {
      const resp = await fetch('/api/v1/voice/config');
      const res = await safeReadJson<Record<string, any>>(resp);
      if (res.ok && res.data) {
        const vc = res.data;
        setSettings((prev) => ({
          ...prev,
          ttsConfig: {
            ...prev.ttsConfig,
            provider: vc.provider || prev.ttsConfig.provider,
            elevenApiKey: vc.elevenApiKey || prev.ttsConfig.elevenApiKey,
            elevenBaseUrl: vc.elevenBaseUrl || prev.ttsConfig.elevenBaseUrl,
            elevenModelId: vc.elevenModelId || prev.ttsConfig.elevenModelId,
            stabilityMode: vc.stabilityMode || prev.ttsConfig.stabilityMode,
            postSpeed: typeof vc.postSpeed === 'number' ? vc.postSpeed : prev.ttsConfig.postSpeed,
            smartTrimSilence: typeof vc.smartTrimSilence === 'boolean' ? vc.smartTrimSilence : prev.ttsConfig.smartTrimSilence,
            autoProsodyTags: typeof vc.autoProsodyTags === 'boolean' ? vc.autoProsodyTags : prev.ttsConfig.autoProsodyTags,
          },
        }));
      }
    } catch {
      // Non-fatal
    }
  };

  useEffect(() => {
    loadAssets();
    loadWatermark();
    loadUnifiedVoiceConfig();
    fetch('/api/v1/threads/health')
      .then((r) => safeReadJson<EnvironmentHealth>(r))
      .then((res) => {
        if (res.ok && res.data) setEnvHealth(res.data);
      })
      .catch(() => {});
  }, []);

  // Persist ElevenLabs keys safely in localStorage
  useEffect(() => {
    const tc = settings.ttsConfig;
    if (tc.elevenApiKey !== undefined) localStorage.setItem('ytber_threads_eleven_key', tc.elevenApiKey);
    if (tc.elevenBaseUrl) localStorage.setItem('ytber_threads_eleven_base_url', tc.elevenBaseUrl);
    if (tc.maleVoiceId !== undefined) localStorage.setItem('ytber_threads_eleven_male', tc.maleVoiceId);
    if (tc.femaleVoiceId !== undefined) localStorage.setItem('ytber_threads_eleven_female', tc.femaleVoiceId);
    if (tc.maleVoiceIds) localStorage.setItem('ytber_threads_eleven_males', tc.maleVoiceIds.join(','));
    if (tc.femaleVoiceIds) localStorage.setItem('ytber_threads_eleven_females', tc.femaleVoiceIds.join(','));
    if (tc.customPronunciationDict) {
      localStorage.setItem('ytber_threads_custom_dict', JSON.stringify(tc.customPronunciationDict));
    }
  }, [
    settings.ttsConfig.elevenApiKey,
    settings.ttsConfig.elevenBaseUrl,
    settings.ttsConfig.maleVoiceId,
    settings.ttsConfig.femaleVoiceId,
    settings.ttsConfig.maleVoiceIds,
    settings.ttsConfig.femaleVoiceIds,
    settings.ttsConfig.customPronunciationDict,
  ]);

  // Poll active render job until terminal state
  useEffect(() => {
    if (!job || job.status === 'done' || job.status === 'error') {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const resp = await fetch(`/api/v1/threads/jobs/${job.jobId}`);
        const res = await safeReadJson<JobStatus>(resp);
        if (res.ok && res.data) {
          const next = res.data;
          setJob(next);
          if (next.post && !post) {
            setPost(next.post);
          }
          if (next.status === 'error') {
            setErrorMsg(next.error || next.message);
          }
        }
      } catch {
        // Retry next tick
      }
    }, 850);
    return () => window.clearInterval(timer);
  }, [job?.jobId, job?.status]);

  const updateTtsCfg = (patch: Partial<TTSEngineConfig>) => {
    setSettings((prev) => ({
      ...prev,
      ttsConfig: { ...prev.ttsConfig, ...patch },
    }));
  };

  const handleLoadElevenVoices = async () => {
    if (!settings.ttsConfig.elevenApiKey?.trim()) {
      setErrorMsg('Hãy nhập ElevenLabs / Proxy API Key trước khi tải danh sách giọng.');
      return;
    }
    setLoadingVoices(true);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/tts/voices', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          apiKey: settings.ttsConfig.elevenApiKey.trim(),
          baseUrl: settings.ttsConfig.elevenBaseUrl.trim() || 'https://api.elevenlabs.io',
        }),
      });
      const res = await safeReadJson<ElevenVoiceInfo[]>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không thể tải danh sách giọng.');
      setElevenVoices(res.data);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải giọng ElevenLabs.');
    } finally {
      setLoadingVoices(false);
    }
  };

  const handleFetchComments = async (useMock = false) => {
    setErrorMsg(null);
    if (!useMock && !urlInput.trim() && !manualText.trim()) {
      setErrorMsg('Hãy dán link Threads (threads.net / threads.com / /share/...), nhập thủ công, hoặc bấm Demo Mock.');
      return;
    }
    setIsFetching(true);
    try {
      const resp = await fetch('/api/v1/threads/fetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: useMock ? null : urlInput.trim() || null,
          rawJsonOrText: useMock ? null : manualText.trim() || null,
          useMock,
          maxComments: settings.maxComments,
          defaultWiggleStyle: settings.defaultWiggleStyle,
          autoProsodyTags: settings.ttsConfig.autoProsodyTags,
          autoElongateEmphasis: settings.ttsConfig.autoElongateEmphasis,
          preferAdamOp: Boolean(settings.preferAdamOp),
          customPronunciationDict: settings.ttsConfig.customPronunciationDict || {},
        }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không thể lấy dữ liệu bài viết Threads.');
      setPost(res.data.post);
      setRejectedIds([]);
      setRejectedFingerprints([]);
      setEstimatedSec(res.data.estimatedDurationSec || 0);
      setSelectedPreviewId(res.data.post.op.id);
      setJob(null);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi kết nối tới server Threads Studio.');
      if (!useMock) setShowManualFallback(true);
    } finally {
      setIsFetching(false);
    }
  };

  const handleOneClickRender = async (useMock = false) => {
    setErrorMsg(null);
    if (!useMock && !urlInput.trim() && !manualText.trim()) {
      setErrorMsg('Hãy dán link Threads hoặc bấm "Thử dữ liệu mẫu Threads (Demo Mock)".');
      return;
    }
    try {
      const resp = await fetch('/api/v1/threads/one-click', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: useMock ? null : urlInput.trim() || null,
          rawJsonOrText: useMock ? null : manualText.trim() || null,
          useMock,
          settings: { ...settings, watermark },
        }),
      });
      const res = await safeReadJson<JobStatus>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không thể khởi chạy job 1-Click.');
      setJob(res.data);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể khởi chạy render 1-Click.');
    }
  };

  const handleRenderEdited = async () => {
    if (!post) return;
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ post, settings: { ...settings, watermark } }),
      });
      const res = await safeReadJson<JobStatus>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không thể tạo video từ danh sách thẻ.');
      setJob(res.data);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi khi bắt đầu render video.');
    }
  };

  const updateItem = (itemId: string, patch: Partial<ThreadsItem>) => {
    if (!post) return;
    if (post.op.id === itemId) {
      setPost({ ...post, op: { ...post.op, ...patch } });
      return;
    }
    setPost({
      ...post,
      comments: post.comments.map((c) => (c.id === itemId ? { ...c, ...patch } : c)),
    });
  };

  const updateItemStickerSlot = (item: ThreadsItem, slotIdx: number, patch: Partial<StickerPlacement>) => {
    const baseList: StickerPlacement[] =
      item.stickers && item.stickers.length > 0
        ? [...item.stickers]
        : [
            {
              stickerId: item.stickerId,
              stickerPath: item.stickerPath,
              stickerUrl: item.stickerUrl,
              wiggleStyle: item.wiggleStyle,
              zone: 'auto_free_space',
              xNorm: 0.78,
              yNorm: 0.76,
              scale: 1.0,
              flipX: false,
            },
          ];
    while (baseList.length <= slotIdx) {
      baseList.push({
        stickerId: item.stickerId,
        stickerUrl: item.stickerUrl,
        wiggleStyle: item.wiggleStyle,
        zone: 'bottom_left_free',
        xNorm: 0.22,
        yNorm: 0.74,
        scale: 0.9,
        flipX: false,
      });
    }
    baseList[slotIdx] = { ...baseList[slotIdx], ...patch };
    const topPatch: Partial<ThreadsItem> = { stickers: baseList };
    if (slotIdx === 0) {
      if (patch.stickerId !== undefined) topPatch.stickerId = patch.stickerId;
      if (patch.stickerUrl !== undefined) topPatch.stickerUrl = patch.stickerUrl;
      if (patch.wiggleStyle !== undefined) topPatch.wiggleStyle = patch.wiggleStyle;
    }
    updateItem(item.id, topPatch);
  };

  const insertAudioTagAtCursor = (item: ThreadsItem, tagKey: string) => {
    const el = textareaRefs.current[item.id];
    const token = `[${tagKey}] `;
    const curVal = item.ttsText || '';
    if (el && typeof el.selectionStart === 'number') {
      const start = el.selectionStart;
      const end = el.selectionEnd ?? start;
      const nextVal = curVal.slice(0, start) + token + curVal.slice(end);
      updateItem(item.id, { ttsText: nextVal });
      window.setTimeout(() => {
        el.focus();
        el.setSelectionRange(start + token.length, start + token.length);
      }, 0);
    } else {
      updateItem(item.id, { ttsText: token + curVal });
    }
  };

  const handlePreviewItemTts = async (item: ThreadsItem) => {
    setPreviewLoadingId(item.id);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/preview-tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ item, ttsConfig: settings.ttsConfig }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Nghe thử giọng thất bại.');
      updateItem(item.id, {
        previewAudioUrl: res.data.audioUrl,
        audioDurationMs: res.data.durationMs,
        waveformPeaks: res.data.waveformPeaks,
        wordTimings: res.data.wordTimings,
      });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tạo bản nghe thử.');
    } finally {
      setPreviewLoadingId(null);
    }
  };

  const moveComment = (idx: number, dir: -1 | 1) => {
    if (!post) return;
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= post.comments.length) return;
    const arr = [...post.comments];
    const tmp = arr[idx];
    arr[idx] = arr[nextIdx];
    arr[nextIdx] = tmp;
    setPost({ ...post, comments: arr });
  };

  const handleUploadStickersBatch = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    setIsUploadingSticker(true);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append('files', f));
      fd.append('emotion', uploadEmotion);
      fd.append('applyOutline', String(uploadOutline));
      const resp = await fetch('/api/v1/threads/stickers/upload-batch', {
        method: 'POST',
        body: fd,
      });
      const res = await safeReadJson<StickerAssetInfo[]>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Upload sticker thất bại.');
      const data = res.data;
      await loadAssets();
      if (pickerContext?.itemId && post && data.length > 0) {
        const targetItem = [post.op, ...post.comments].find((i) => i.id === pickerContext.itemId);
        if (targetItem) {
          updateItemStickerSlot(targetItem, pickerContext.slotIdx, {
            stickerId: data[0].id,
            stickerUrl: data[0].url,
          });
        }
        setPickerContext(null);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi upload sticker.');
    } finally {
      setIsUploadingSticker(false);
      if (stickerUploadInputRef.current) stickerUploadInputRef.current.value = '';
    }
  };

  const handleDeleteSticker = async (st: StickerAssetInfo, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const resp = await fetch(`/api/v1/threads/stickers/${encodeURIComponent(st.emotion)}/${encodeURIComponent(st.filename)}`, {
        method: 'DELETE',
      });
      if (resp.ok) await loadAssets();
    } catch {
      // Ignore
    }
  };

  const handleUploadBackground = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsUploadingBg(true);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      if (bgUploadName.trim()) fd.append('name', bgUploadName.trim());
      fd.append('category', bgUploadCat);
      const resp = await fetch('/api/v1/threads/backgrounds/upload', {
        method: 'POST',
        body: fd,
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Upload video nền thất bại.');
      await loadAssets();
      setSettings((prev) => ({
        ...prev,
        backgroundType: 'video',
        backgroundAsset: res.data.id,
      }));
      setBgUploadName('');
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải video nền.');
    } finally {
      setIsUploadingBg(false);
      if (bgUploadInputRef.current) bgUploadInputRef.current.value = '';
    }
  };

  const handleDeleteBackground = async (bgId: string) => {
    try {
      const resp = await fetch(`/api/v1/threads/backgrounds/${encodeURIComponent(bgId)}`, {
        method: 'DELETE',
      });
      if (resp.ok) {
        await loadAssets();
        if (settings.backgroundAsset === bgId) {
          setSettings((prev) => ({ ...prev, backgroundAsset: null }));
        }
      }
    } catch {
      // Ignore
    }
  };

  const handleSearchYoutubeBg = async () => {
    setSearchingYt(true);
    setErrorMsg(null);
    try {
      const q = encodeURIComponent(ytQuery.trim() || 'minecraft game parkour no copyright gameplay');
      const resp = await fetch(`/api/v1/threads/backgrounds/youtube-search?q=${q}&limit=8`);
      const res = await safeReadJson<YouTubeBgSearchResult[]>(resp);
      if (!res.ok) throw new Error(res.errorMessage || 'Tìm kiếm YouTube thất bại.');
      setYtResults(Array.isArray(res.data) ? res.data : []);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tìm kiếm YouTube Minecraft.');
    } finally {
      setSearchingYt(false);
    }
  };

  const handleDownloadYoutubeBg = async (yt: YouTubeBgSearchResult) => {
    setDownloadingYtId(yt.videoId);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/backgrounds/youtube-download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: yt.url, customName: yt.title.slice(0, 48), maxDurationSec: 180 }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Tải video YouTube thất bại.');
      await loadAssets();
      setSettings((prev) => ({
        ...prev,
        backgroundType: 'youtube_minecraft',
        backgroundAsset: res.data.id,
      }));
      setBgModalTab('library');
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải clip Minecraft từ YouTube.');
    } finally {
      setDownloadingYtId(null);
    }
  };

  const handleUploadReaction = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsUploadingReaction(true);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('emotion', reactionUploadEmotion);
      fd.append('chromaKeyGreen', String(reactionUploadChromaGreen));
      if (reactionUploadName.trim()) fd.append('name', reactionUploadName.trim());
      const resp = await fetch('/api/v1/threads/reactions/upload', { method: 'POST', body: fd });
      const res = await safeReadJson(resp);
      if (!res.ok) throw new Error(res.errorMessage || 'Upload meme reaction thất bại.');
      setReactionUploadName('');
      await loadAssets();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải lên meme reaction.');
    } finally {
      setIsUploadingReaction(false);
      if (reactionUploadInputRef.current) reactionUploadInputRef.current.value = '';
    }
  };

  const handleSearchOnlineMemes = async (
    qOverride?: string,
    emoOverride?: string,
    srcOverride?: 'all' | 'curated' | 'youtube_greenscreen'
  ) => {
    setSearchingOnlineMemes(true);
    setErrorMsg(null);
    try {
      const qVal = qOverride !== undefined ? qOverride : onlineMemeQuery;
      const eVal = emoOverride !== undefined ? emoOverride : onlineMemeEmotion;
      const sVal = srcOverride !== undefined ? srcOverride : onlineMemeSource;
      const params = new URLSearchParams({ q: qVal, source: sVal, limit: '18' });
      if (eVal && eVal !== 'all') params.set('emotion', eVal);
      const resp = await fetch(`/api/v1/threads/memes/search-online?${params.toString()}`);
      const res = await safeReadJson<{ items?: MemeCatalogItem[] }>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Tìm kiếm kho Meme online thất bại.');
      setOnlineMemeResults(res.data.items || []);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tìm kiếm kho Meme online.');
    } finally {
      setSearchingOnlineMemes(false);
    }
  };

  const handleImportOnlineMeme = async (item: MemeCatalogItem) => {
    setImportingMemeId(item.id);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/memes/import-online', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          catalogId: item.source === 'curated' || item.youtubeQuery ? item.id : undefined,
          url: item.downloadUrl || undefined,
          youtubeQuery: item.youtubeQuery || undefined,
          emotion: item.emotion,
          name: item.title,
          chromaKeyGreen: item.chromaKeyGreen,
          clipDurationSec: 2.6,
        }),
      });
      const res = await safeReadJson<ReactionAssetInfo>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Nhập Meme online thất bại.');
      await loadAssets();
      setReactionsModalTab('local');
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải Meme online về kho.');
    } finally {
      setImportingMemeId(null);
    }
  };

  const handleSyncUnifiedVoiceGlobal = async () => {
    setSavingUnifiedVoice(true);
    setErrorMsg(null);
    try {
      const opPersona = post?.op.voiceProfile.personaId || 'adam_viral_free';
      const opVoice = post?.op.voiceProfile.voiceId || 'vi-VN-NamMinhNeural';
      const resp = await fetch('/api/v1/voice/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: settings.ttsConfig.provider,
          defaultPersonaId: opPersona,
          defaultVoiceId: opVoice,
          elevenApiKey: settings.ttsConfig.elevenApiKey || null,
          elevenBaseUrl: settings.ttsConfig.elevenBaseUrl || 'https://api.elevenlabs.io',
          elevenModelId: settings.ttsConfig.elevenModelId || 'eleven_v3',
          stabilityMode: settings.ttsConfig.stabilityMode || 'creative',
          maleVoiceId: settings.ttsConfig.maleVoiceId || null,
          femaleVoiceId: settings.ttsConfig.femaleVoiceId || null,
          maleVoiceIds: settings.ttsConfig.maleVoiceIds || [],
          femaleVoiceIds: settings.ttsConfig.femaleVoiceIds || [],
          postSpeed: settings.ttsConfig.postSpeed,
          smartTrimSilence: settings.ttsConfig.smartTrimSilence,
          autoProsodyTags: settings.ttsConfig.autoProsodyTags,
          dramaticPacing: settings.ttsConfig.dramaticPacing ?? true,
          customPronunciationDict: settings.ttsConfig.customPronunciationDict || {},
        }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok) throw new Error(res.errorMessage || 'Lưu đồng bộ giọng thất bại.');
      setUnifiedVoiceSavedToast(true);
      window.setTimeout(() => setUnifiedVoiceSavedToast(false), 2400);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi đồng bộ giọng chung sang 2.5D Studio.');
    } finally {
      setSavingUnifiedVoice(false);
    }
  };

  const handleRunAiDirector = async (nextSeed?: number, nextAngle?: 'auto' | 'comedy' | 'dramatic' | 'fast_punch') => {
    if (!post) {
      setErrorMsg('Hãy lấy dữ liệu bài viết ở Bước 1 trước khi chạy AI Đạo diễn.');
      return;
    }
    const useSeed = nextSeed !== undefined ? nextSeed : aiDirectorSeed;
    const useAngle = nextAngle !== undefined ? nextAngle : aiDirectorAngle;
    setIsAiDirecting(true);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/ai-direct', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          post,
          angle: useAngle,
          variationSeed: useSeed,
          enableLlm: false,
        }),
      });
      const res = await safeReadJson<AiDirectPlanResponse>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'AI Đạo diễn thất bại.');
      setAiDirectorPlan(res.data);
      setAiDirectorSeed(useSeed);
      setAiDirectorAngle(useAngle);
      setActivePipelineStep(2);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi AI Content Director.');
    } finally {
      setIsAiDirecting(false);
    }
  };

  const handleApplyAiDirectorPlan = () => {
    if (!aiDirectorPlan) return;
    setPost(aiDirectorPlan.post);
    setSettings((prev) => ({
      ...prev,
      transitionStyle: aiDirectorPlan.recommendedTransition,
      outroStyle: aiDirectorPlan.recommendedOutro,
      bgmId: aiDirectorPlan.recommendedBgmId,
      showTopicHookIntro: aiDirectorPlan.useHookHeadline,
      enableTopicHook: aiDirectorPlan.useHookHeadline,
      ttsConfig: {
        ...prev.ttsConfig,
        postSpeed: aiDirectorPlan.recommendedPostSpeed,
      },
    }));
    setActivePipelineStep(3);
  };

  const handleAddManualComment = () => {
    if (!post) return;
    const txt = manualCmtText.trim();
    if (!txt) {
      setErrorMsg('Hãy nhập nội dung cho bình luận tự thêm.');
      return;
    }
    const name = manualCmtName.trim() || `Bạn đọc ${post.comments.length + 1}`;
    const vpPool = assets?.voiceProfiles || [];
    const vp = vpPool[(post.comments.length + 1) % Math.max(1, vpPool.length)] || post.op.voiceProfile;
    const newItem: ThreadsItem = {
      id: `manual_cmt_${Date.now()}`,
      role: 'comment',
      username: name.toLowerCase().replace(/[^a-z0-9]+/g, '_') || 'manual_user',
      displayName: name,
      isVerified: false,
      timeAgo: 'Vừa xong',
      displayText: txt,
      ttsText: txt,
      likeCount: 185,
      replyCount: 0,
      mediaUrls: [],
      isAuthorReply: false,
      emotion: manualCmtEmotion,
      wiggleStyle: manualCmtEmotion === 'shock' ? 'shake_intense' : 'bounce_hop',
      anchorCorner: 'bottom_right',
      stickers: [],
      punchlineReveal: txt.includes('||'),
      stackedWithPrev: false,
      voiceProfile: vp,
      enabled: true,
      memePair: {
        mode: 'none',
        primaryZone: 'bottom_free',
        secondaryZone: 'top_right_free',
        sfxId: 'auto',
        chromaKeyGreen: false,
      },
    };
    setPost({
      ...post,
      comments: [...post.comments, newItem],
    });
    setSelectedPreviewId(newItem.id);
    setManualCmtName('');
    setManualCmtText('');
    setShowAddManualCmt(false);
  };

  const handleUploadAttachedMedia = async (item: ThreadsItem, file: File | null | undefined) => {
    if (!file) return;
    setUploadingAttachedMediaItemId(item.id);
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const resp = await fetch('/api/v1/threads/media/upload', { method: 'POST', body: fd });
      const res = await safeReadJson<{ localPath: string; previewUrl: string }>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Tải lên ảnh đính kèm thất bại.');
      const nextLocal = [...(item.localMediaPaths || []), res.data.localPath];
      const nextPreview = [...(item.mediaPreviewUrls || []), res.data.previewUrl];
      updateItem(item.id, {
        localMediaPaths: nextLocal,
        mediaPreviewUrls: nextPreview,
        attachedMedia: {
          enabled: true,
          revealMode: item.attachedMedia?.revealMode && item.attachedMedia.revealMode !== 'off'
            ? item.attachedMedia.revealMode
            : 'after_text',
          displayDurationSec: item.attachedMedia?.displayDurationSec || 2.2,
          sfxId: item.attachedMedia?.sfxId || 'pop_bright.wav',
        },
        ...(item.role !== 'op'
          ? {
              memePair: {
                mode: 'none',
                primaryZone: 'bottom_free',
                secondaryZone: 'top_right_free',
                sfxId: 'auto',
                chromaKeyGreen: false,
              },
              reactionPunchline: item.reactionPunchline
                ? { ...item.reactionPunchline, enabled: false }
                : undefined,
            }
          : {}),
      });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải ảnh đính kèm.');
    } finally {
      setUploadingAttachedMediaItemId(null);
    }
  };

  const handleRemoveAttachedMedia = (item: ThreadsItem, imgIdx: number) => {
    const nextLocal = (item.localMediaPaths || []).filter((_, i) => i !== imgIdx);
    const nextPreview = (item.mediaPreviewUrls || []).filter((_, i) => i !== imgIdx);
    const nextUrls = (item.mediaUrls || []).filter((_, i) => i !== imgIdx);
    updateItem(item.id, {
      localMediaPaths: nextLocal,
      mediaPreviewUrls: nextPreview,
      mediaUrls: nextUrls,
      attachedMedia:
        nextLocal.length === 0 && nextPreview.length === 0
          ? {
              enabled: false,
              revealMode: 'after_text',
              displayDurationSec: item.attachedMedia?.displayDurationSec || 2.2,
              sfxId: item.attachedMedia?.sfxId || 'pop_bright.wav',
            }
          : item.attachedMedia,
    });
  };

  const applyMemePairPresetToItem = (item: ThreadsItem, presetId: string) => {
    const preset = (assets?.memePairPresets || []).find((p) => p.id === presetId);
    if (!preset) {
      updateItem(item.id, {
        memePair: {
          mode: 'none',
          presetId: null,
          primaryZone: 'bottom_free',
          secondaryZone: 'top_right_free',
          sfxId: 'auto',
          chromaKeyGreen: false,
        },
      });
      return;
    }
    const realMemes = (assets?.reactions || []).filter((r) => r.isCustom);
    const pPick = realMemes.find((r) => r.emotion === preset.primaryEmotion) || realMemes[0] || null;
    const sPick =
      realMemes.find((r) => r.emotion === preset.secondaryEmotion && r.id !== pPick?.id) ||
      realMemes.find((r) => r.id !== pPick?.id) ||
      pPick;
    updateItem(item.id, {
      memePair: {
        mode: preset.mode,
        presetId: preset.id,
        primaryReactionId: pPick?.id || null,
        secondaryReactionId: sPick?.id || null,
        primaryZone: preset.primaryZone,
        secondaryZone: preset.secondaryZone,
        sfxId: preset.defaultSfxId,
        chromaKeyGreen: Boolean(pPick?.chromaKeyGreen || sPick?.chromaKeyGreen),
        primaryAssetUrl: pPick?.url || null,
        secondaryAssetUrl: sPick?.url || null,
      },
    });
  };

  const handleDeleteReaction = async (rc: ReactionAssetInfo) => {
    try {
      const resp = await fetch(
        `/api/v1/threads/reactions/${encodeURIComponent(rc.emotion)}/${encodeURIComponent(rc.filename)}`,
        { method: 'DELETE' }
      );
      if (resp.ok) await loadAssets();
    } catch {
      // Ignore
    }
  };

  const handleUploadSfx = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append('file', file);
      const resp = await fetch('/api/v1/threads/sfx/upload', { method: 'POST', body: fd });
      if (resp.ok) await loadAssets();
    } catch {
      // Ignore
    } finally {
      if (sfxUploadInputRef.current) sfxUploadInputRef.current.value = '';
    }
  };

  const playSfxSample = (url: string) => {
    try {
      const aud = new Audio(url);
      aud.volume = 0.75;
      void aud.play();
    } catch {
      // Ignore playback block
    }
  };

  const getAvailablePoolComments = (curPost: ThreadsPostData, extraExclIds: string[] = [], extraExclFps: string[] = []) => {
    const activeIds = new Set([curPost.op.id, ...curPost.comments.map((c) => c.id), ...rejectedIds, ...extraExclIds]);
    const activeFps = new Set(
      [
        normalizeClientFingerprint(curPost.op.displayText),
        ...curPost.comments.map((c) => normalizeClientFingerprint(c.displayText)),
        ...rejectedFingerprints,
        ...extraExclFps,
      ].filter(Boolean)
    );
    return (curPost.commentPool || []).filter((cand) => {
      const fp = normalizeClientFingerprint(cand.displayText);
      return !activeIds.has(cand.id) && fp && !activeFps.has(fp);
    });
  };

  const handleDeleteComment = (item: ThreadsItem) => {
    if (!post) return;
    const fp = normalizeClientFingerprint(item.displayText);
    setRejectedIds((prev) => Array.from(new Set([...prev, item.id])));
    if (fp) setRejectedFingerprints((prev) => Array.from(new Set([...prev, fp])));
    setPost({
      ...post,
      comments: post.comments.filter((c) => c.id !== item.id),
      commentPool: (post.commentPool || []).filter((c) => c.id !== item.id),
    });
    if (selectedPreviewId === item.id) setSelectedPreviewId(post.op.id);
  };

  const handleFetchMoreComments = async (replaceIdx?: number) => {
    if (!post) return;
    const targetUrl = (post.resolvedUrl || post.url || urlInput).trim();
    if (!targetUrl || targetUrl.startsWith('manual://') || post.source === 'mock') {
      setErrorMsg('Không còn bình luận mới trong kho dự phòng cho nguồn này.');
      return;
    }
    setIsFetchingMore(true);
    setErrorMsg(null);
    try {
      const existingIds = [post.op.id, ...post.comments.map((c) => c.id), ...(post.commentPool || []).map((c) => c.id)];
      const existingFps = [
        normalizeClientFingerprint(post.op.displayText),
        ...post.comments.map((c) => normalizeClientFingerprint(c.displayText)),
        ...(post.commentPool || []).map((c) => normalizeClientFingerprint(c.displayText)),
      ].filter(Boolean);

      const resp = await fetch('/api/v1/threads/fetch-more', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: targetUrl,
          existingIds,
          excludedIds: rejectedIds,
          existingFingerprints: existingFps,
          excludedFingerprints: rejectedFingerprints,
          limit: 10,
          autoProsodyTags: settings.ttsConfig.autoProsodyTags,
          autoElongateEmphasis: settings.ttsConfig.autoElongateEmphasis,
          customPronunciationDict: settings.ttsConfig.customPronunciationDict || {},
        }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không cào thêm được bình luận mới.');
      const fresh: ThreadsItem[] = Array.isArray(res.data.newComments) ? res.data.newComments : [];
      if (fresh.length === 0) {
        setErrorMsg('Đã cào hết các bình luận công khai không trùng lặp của bài viết này.');
        return;
      }
      if (typeof replaceIdx === 'number' && replaceIdx >= 0 && replaceIdx < post.comments.length) {
        const nextComments = [...post.comments];
        const old = nextComments[replaceIdx];
        const oldFp = normalizeClientFingerprint(old.displayText);
        setRejectedIds((prev) => Array.from(new Set([...prev, old.id])));
        if (oldFp) setRejectedFingerprints((prev) => Array.from(new Set([...prev, oldFp])));
        nextComments[replaceIdx] = fresh[0];
        setPost({
          ...post,
          comments: nextComments,
          commentPool: [...(post.commentPool || []), ...fresh.slice(1)],
        });
        setSelectedPreviewId(fresh[0].id);
      } else {
        setPost({
          ...post,
          comments: [...post.comments, fresh[0]],
          commentPool: [...(post.commentPool || []), ...fresh.slice(1)],
        });
        setSelectedPreviewId(fresh[0].id);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi cào sâu bình luận từ Threads.');
    } finally {
      setIsFetchingMore(false);
    }
  };

  const handleRerollComment = async (commentIdx: number, item: ThreadsItem) => {
    if (!post) return;
    const fp = normalizeClientFingerprint(item.displayText);
    const poolAvail = getAvailablePoolComments(post, [item.id], fp ? [fp] : []);
    if (poolAvail.length > 0) {
      const replacement = poolAvail[0];
      setRejectedIds((prev) => Array.from(new Set([...prev, item.id])));
      if (fp) setRejectedFingerprints((prev) => Array.from(new Set([...prev, fp])));
      const nextComments = [...post.comments];
      nextComments[commentIdx] = replacement;
      setPost({
        ...post,
        comments: nextComments,
        commentPool: (post.commentPool || []).filter((c) => c.id !== replacement.id && c.id !== item.id),
      });
      setSelectedPreviewId(replacement.id);
      return;
    }
    await handleFetchMoreComments(commentIdx);
  };

  const handleAppendFromPool = async () => {
    if (!post) return;
    const poolAvail = getAvailablePoolComments(post);
    if (poolAvail.length > 0) {
      const nextItem = poolAvail[0];
      setPost({
        ...post,
        comments: [...post.comments, nextItem],
        commentPool: (post.commentPool || []).filter((c) => c.id !== nextItem.id),
      });
      setSelectedPreviewId(nextItem.id);
      return;
    }
    await handleFetchMoreComments();
  };

  const handleAutoNormalizeTts = async (item: ThreadsItem) => {
    setNormalizingId(item.id);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/normalize-text', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: item.displayText,
          customPronunciationDict: settings.ttsConfig.customPronunciationDict || {},
          autoProsodyTags: settings.ttsConfig.autoProsodyTags,
          emotion: item.emotion,
        }),
      });
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Dịch viết tắt thất bại.');
      updateItem(item.id, { ttsText: res.data.ttsText });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi dịch viết tắt tiếng Việt.');
    } finally {
      setNormalizingId(null);
    }
  };

  const handleApplyAdamToOp = () => {
    if (!post) return;
    const wantEleven = settings.ttsConfig.provider === 'elevenlabs_v3';
    const targetId = wantEleven ? 'adam_eleven_viral' : 'adam_viral_free';
    const found =
      assets?.voiceProfiles.find((vp) => vp.personaId === targetId) ||
      assets?.voiceProfiles.find((vp) => vp.personaId === 'adam_viral_free') || {
        voiceId: wantEleven ? 'pNInz6obpgDQGcFmaJgB' : 'vi-VN-NamMinhNeural',
        rate: '+2%',
        pitch: '-4Hz',
        personaId: targetId,
        eqPreset: 'adam_narrator',
        pitchFactor: wantEleven ? 1.0 : 0.92,
        label: '🔥 Adam Biểu Cảm · Chủ thớt',
      };
    updateItem(post.op.id, { voiceProfile: found });
  };

  const availablePoolCount = useMemo(() => {
    if (!post) return 0;
    return getAvailablePoolComments(post).length;
  }, [post, rejectedIds, rejectedFingerprints]);

  const hasRealMinecraftBg = useMemo(() => {
    return (assets?.backgrounds || []).some((b) => b.isCustom);
  }, [assets]);

  const handleQuickDownloadMinecraft = async () => {
    setQuickDownloadingMc(true);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/backgrounds/youtube-quick-minecraft', {
        method: 'POST',
      });
      const res = await safeReadJson<BackgroundAssetInfo>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không tải nhanh được clip Minecraft 3D.');
      await loadAssets();
      setSettings((prev) => ({
        ...prev,
        backgroundType: 'youtube_minecraft',
        backgroundAsset: res.data!.id,
      }));
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải nhanh clip Minecraft Parkour 3D.');
    } finally {
      setQuickDownloadingMc(false);
    }
  };

  const handleSaveWatermarkQuick = async () => {
    setSavingWatermark(true);
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/watermark', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(watermark),
      });
      const res = await safeReadJson<WatermarkConfig>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Lưu Watermark thất bại.');
      setWatermark(res.data);
      setShowWatermarkModal(false);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi lưu cấu hình Watermark.');
    } finally {
      setSavingWatermark(false);
    }
  };

  const allItems: ThreadsItem[] = useMemo(() => {
    if (!post) return [];
    return [post.op, ...post.comments];
  }, [post]);

  const activePreviewItem: ThreadsItem | null = useMemo(() => {
    if (!post) return null;
    return allItems.find((i) => i.id === selectedPreviewId) || post.op;
  }, [post, allItems, selectedPreviewId]);

  const activePreviewStickers: StickerPlacement[] = useMemo(() => {
    if (!activePreviewItem) return [];
    if (activePreviewItem.stickers && activePreviewItem.stickers.length > 0) {
      return activePreviewItem.stickers;
    }
    if (activePreviewItem.stickerUrl) {
      return [
        {
          stickerId: activePreviewItem.stickerId,
          stickerUrl: activePreviewItem.stickerUrl,
          wiggleStyle: activePreviewItem.wiggleStyle,
          zone: 'auto_free_space',
          xNorm: 0.78,
          yNorm: 0.76,
          scale: 1.0,
          flipX: false,
        },
      ];
    }
    return [];
  }, [activePreviewItem]);

  const pickerStickers: StickerAssetInfo[] = useMemo(() => {
    if (!assets) return [];
    if (pickerEmotionFilter === 'all') {
      return Object.values(assets.stickersByEmotion).flat();
    }
    return assets.stickersByEmotion[pickerEmotionFilter] || [];
  }, [assets, pickerEmotionFilter]);

  const emotionTagsMap = assets?.emotionTags || DEFAULT_EMOTION_TAGS;
  const isRenderingNow = job && !['done', 'error'].includes(job.status);
  const selectedBgObj = assets?.backgrounds.find((b) => b.id === settings.backgroundAsset) || assets?.backgrounds[0];

  const handleMiniCanvasPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!draggingSlot || !miniCanvasRef.current || !post) return;
    const rect = miniCanvasRef.current.getBoundingClientRect();
    const xNorm = Math.max(0.10, Math.min(0.88, (e.clientX - rect.left) / rect.width));
    const yNorm = Math.max(0.12, Math.min(0.85, (e.clientY - rect.top) / rect.height));
    const item = allItems.find((i) => i.id === draggingSlot.itemId);
    if (item) {
      updateItemStickerSlot(item, draggingSlot.slotIdx, {
        zone: 'custom',
        xNorm: Number(xNorm.toFixed(3)),
        yNorm: Number(yNorm.toFixed(3)),
      });
    }
  };

  return (
    <div
      className="min-h-screen bg-studio-bg text-gray-100 flex flex-col"
      onPointerUp={() => setDraggingSlot(null)}
    >
      <style>{`
        @keyframes stickerPendulum {
          0%, 100% { transform: rotate(-8deg); }
          50% { transform: rotate(8deg); }
        }
        @keyframes stickerBounce {
          0%, 100% { transform: translateY(0px) scaleX(1.04) scaleY(0.96); }
          50% { transform: translateY(-12px) scaleX(0.96) scaleY(1.05); }
        }
        @keyframes stickerShake {
          0%, 100% { transform: translate(0px, 0px) rotate(0deg); }
          25% { transform: translate(-3px, 2px) rotate(-3.5deg); }
          50% { transform: translate(3px, -2px) rotate(3.5deg); }
          75% { transform: translate(-2px, -2px) rotate(-2deg); }
        }
        @keyframes stickerFloat {
          0%, 100% { transform: translateY(-4px) rotate(-2.5deg); }
          50% { transform: translateY(6px) rotate(2.5deg); }
        }
        .animate-sticker-pendulum { animation: stickerPendulum 0.72s ease-in-out infinite; transform-origin: center center; }
        .animate-sticker-bounce { animation: stickerBounce 0.56s ease-in-out infinite; transform-origin: bottom center; }
        .animate-sticker-shake { animation: stickerShake 0.22s linear infinite; }
        .animate-sticker-float { animation: stickerFloat 1.5s ease-in-out infinite; }
      `}</style>

      <Header />

      <main className="max-w-[1520px] w-full mx-auto px-4 sm:px-6 py-4 space-y-4 flex-1">
        {/* Dependency Health Warning Banner (only shown if missing tools) */}
        {envHealth && envHealth.missing.length > 0 && (
          <div className="bg-amber-500/12 border border-amber-400/40 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-100">
            <div className="flex items-center gap-2 min-w-0">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0" />
              <span className="truncate">
                Thiếu công cụ: <code className="text-amber-300 font-bold">{envHealth.missing.join(', ')}</code>
              </span>
            </div>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard?.writeText(envHealth.installCommand);
                setCopiedCmd(true);
                window.setTimeout(() => setCopiedCmd(false), 1800);
              }}
              className="inline-flex items-center gap-1 bg-amber-400 text-slate-950 font-extrabold text-[11px] px-2.5 py-1 rounded-lg shrink-0"
            >
              {copiedCmd ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
              {copiedCmd ? 'Đã copy!' : 'Copy lệnh cài'}
            </button>
          </div>
        )}

        {/* TOP 1-ROW TOOLBAR: URL + Lấy bài + Verified Badge + Modal Shortcuts */}
        <section className="bg-studio-surface border border-studio-border rounded-2xl p-3 shadow-lg space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[240px]">
              <Link2 className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !isFetching && !isRenderingNow) {
                    void handleFetchComments(false);
                  }
                }}
                placeholder="Dán link Threads (threads.net / threads.com/share/...)..."
                className="w-full bg-studio-bg border border-studio-border focus:border-fuchsia-400 rounded-xl pl-9 pr-3 py-2 text-xs sm:text-sm text-white placeholder-gray-500 outline-none"
              />
            </div>

            <button
              type="button"
              onClick={() => handleFetchComments(false)}
              disabled={isFetching || !!isRenderingNow}
              className="inline-flex items-center gap-1.5 bg-indigo-500 hover:bg-indigo-400 text-white text-xs font-extrabold px-3.5 py-2 rounded-xl transition disabled:opacity-50"
            >
              {isFetching ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
              Lấy bài
            </button>

            <button
              type="button"
              onClick={() => handleOneClickRender(false)}
              disabled={isFetching || !!isRenderingNow}
              className="inline-flex items-center gap-1.5 bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 hover:brightness-110 text-white text-xs font-extrabold px-3.5 py-2 rounded-xl shadow transition disabled:opacity-50"
              title="Lấy bài và tự động xuất video ngay"
            >
              <Zap className="w-3.5 h-3.5" />
              1-Click
            </button>

            <button
              type="button"
              onClick={() => handleFetchComments(true)}
              disabled={isFetching || !!isRenderingNow}
              className="inline-flex items-center gap-1 bg-amber-500/15 hover:bg-amber-500/25 border border-amber-400/40 text-amber-200 text-xs font-bold px-2.5 py-2 rounded-xl transition disabled:opacity-50"
              title="Dùng dữ liệu mẫu để thử nhanh"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Mock
            </button>

            {post && (
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold text-emerald-200 bg-emerald-500/12 border border-emerald-500/35 px-2.5 py-1.5 rounded-xl">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                Đúng bài gốc · {post.comments.length} cmt
              </span>
            )}

            <div className="flex items-center gap-1.5 ml-auto">
              <button
                type="button"
                onClick={() => setShowReactionsModal(true)}
                className="inline-flex items-center gap-1 bg-rose-500/15 hover:bg-rose-500/25 border border-rose-400/35 text-rose-200 text-[11px] font-bold px-2.5 py-1.5 rounded-xl transition"
              >
                <Flame className="w-3.5 h-3.5" />
                Kho Meme &amp; SFX
              </button>
              <button
                type="button"
                onClick={() => setShowBgModal(true)}
                className="inline-flex items-center gap-1 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/35 text-emerald-200 text-[11px] font-bold px-2.5 py-1.5 rounded-xl transition"
              >
                <Youtube className="w-3.5 h-3.5" />
                Kho Nền Minecraft ({assets?.backgrounds.length || 0})
              </button>
              <button
                type="button"
                onClick={() => setShowDictModal(true)}
                className="inline-flex items-center gap-1 bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-400/35 text-cyan-200 text-[11px] font-bold px-2.5 py-1.5 rounded-xl transition"
              >
                <BookOpen className="w-3.5 h-3.5" />
                Từ điển ({Object.keys(settings.ttsConfig.customPronunciationDict || {}).length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setPickerContext({ itemId: null, slotIdx: 0 });
                  setPickerEmotionFilter('all');
                }}
                className="inline-flex items-center gap-1 bg-fuchsia-500/15 hover:bg-fuchsia-500/25 border border-fuchsia-400/35 text-fuchsia-200 text-[11px] font-bold px-2.5 py-1.5 rounded-xl transition"
              >
                <Sticker className="w-3.5 h-3.5" />
                Sticker
              </button>
            </div>
          </div>

          {errorMsg && (
            <div className="bg-red-500/15 border border-red-500/40 text-red-200 text-xs rounded-xl px-3.5 py-2">
              {errorMsg}
            </div>
          )}
        </section>

        {/* MAIN 2-COLUMN WORKSPACE: Left (~65%) 3 Clean Tabs | Right (~35%) Sticky Preview & Quick Controls */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* LEFT WORKSPACE (~65%) */}
          <div className="lg:col-span-8 space-y-4">
            {/* 3 Clean Tabs */}
            <div className="bg-studio-surface border border-studio-border rounded-2xl p-2 flex flex-wrap items-center justify-between gap-2">
              <div className="grid grid-cols-3 gap-1 bg-studio-bg p-1 rounded-xl border border-studio-border flex-1 sm:flex-none">
                {(
                  [
                    { id: 'source', label: '1. Nguồn & AI Đạo diễn' },
                    { id: 'cards', label: `2. Biên tập thẻ${post ? ` (${allItems.filter((i) => i.enabled).length})` : ''}` },
                    { id: 'export', label: '3. Xuất video' },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => {
                      setThreadsTab(t.id);
                      setActivePipelineStep(t.id === 'source' ? 2 : t.id === 'cards' ? 3 : 5);
                    }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                      threadsTab === t.id
                        ? 'bg-fuchsia-500 text-white shadow'
                        : 'text-gray-400 hover:text-white'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2 text-[11px] text-gray-400 px-1">
                {post ? (
                  <span>
                    {post.source.toUpperCase()} · ~{estimatedSec}s · Bước {activePipelineStep}/5
                  </span>
                ) : (
                  <span>Dán link phía trên để bắt đầu</span>
                )}
              </div>
            </div>

            {/* TAB 1: Nguồn & AI Đạo diễn */}
            {threadsTab === 'source' && (
              <div className="space-y-4">
                <div className="bg-studio-surface border border-studio-border rounded-2xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-extrabold text-white flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-emerald-400" />
                      Nguồn Chính Chủ &amp; Dán Thủ Công
                    </h2>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleSyncUnifiedVoiceGlobal()}
                        disabled={savingUnifiedVoice}
                        className="inline-flex items-center gap-1.5 bg-violet-500/15 hover:bg-violet-500/25 border border-violet-400/40 text-violet-200 text-[11px] font-bold px-2.5 py-1.5 rounded-lg transition disabled:opacity-50"
                      >
                        <Volume2 className="w-3.5 h-3.5" />
                        {unifiedVoiceSavedToast
                          ? '✓ Đã đồng bộ 2.5D!'
                          : savingUnifiedVoice
                          ? 'Đang đồng bộ...'
                          : 'Đồng bộ giọng ↔ 2.5D'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowManualFallback((v) => !v)}
                        className="text-[11px] font-semibold text-gray-300 hover:text-white px-2.5 py-1.5 rounded-lg border border-studio-border bg-studio-bg"
                      >
                        {showManualFallback ? 'Ẩn dán thủ công' : 'Dán nội dung thủ công'}
                      </button>
                    </div>
                  </div>

                  {post ? (
                    <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-xl px-3.5 py-2.5 space-y-1 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-emerald-200">
                          {post.strictCountNote || `Đúng bài gốc · ${post.comments.length} bình luận thật`}
                        </span>
                        <code className="text-[10px] text-emerald-100 bg-black/30 px-2 py-0.5 rounded truncate max-w-[340px]">
                          {post.resolvedUrl || post.url}
                        </code>
                      </div>
                      {post.warnings && post.warnings.length > 0 && (
                        <p className="text-[11px] text-amber-300">⚠ {post.warnings[0]}</p>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs text-gray-400">
                      Dán link bài Threads vào thanh trên cùng và bấm <strong>Lấy bài</strong> (hoặc bấm <strong>Mock</strong> để xem thử).
                    </p>
                  )}

                  {showManualFallback && (
                    <div className="bg-studio-bg/80 border border-studio-border rounded-xl p-3 space-y-2">
                      <p className="text-[11px] text-gray-300">
                        Bài riêng tư: dán dạng <code className="text-amber-300">@ten_user: Nội dung</code> (dòng 1 là OP) hoặc JSON:
                      </p>
                      <textarea
                        rows={4}
                        value={manualText}
                        onChange={(e) => setManualText(e.target.value)}
                        placeholder={'@minh.saigon: Lương 15 triệu ở Sài Gòn sao tháng nào cũng hết tiền?\n@tuananh: Sáng cà phê 55k tối trà sữa 90k là bay màu rồi 😂'}
                        className="w-full bg-studio-surface border border-studio-border rounded-xl p-2.5 text-xs text-gray-100 placeholder-gray-500 outline-none"
                      />
                    </div>
                  )}
                </div>

                {/* AI Director Catchy Planner */}
                <div className="bg-studio-surface border border-fuchsia-400/30 rounded-2xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-extrabold text-amber-200 flex items-center gap-1.5">
                        <Sparkles className="w-4 h-4 text-fuchsia-400" />
                        AI Đạo Diễn Bố Cục Catchy (Bước 2)
                      </h3>
                      <p className="text-xs text-gray-400">
                        Tự đề xuất nhịp đọc, thứ tự leo thang bình luận, câu Hook và Cặp Meme ăn khớp.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={aiDirectorAngle}
                        onChange={(e) => {
                          const ang = e.target.value as 'auto' | 'comedy' | 'dramatic' | 'fast_punch';
                          setAiDirectorAngle(ang);
                          if (post) void handleRunAiDirector(aiDirectorSeed, ang);
                        }}
                        className="bg-studio-bg border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                      >
                        <option value="auto">🎯 Tự động</option>
                        <option value="comedy">😂 Nhấn Hài</option>
                        <option value="dramatic">🔥 Kịch tính</option>
                        <option value="fast_punch">⚡ Fast Punch</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => void handleRunAiDirector(aiDirectorSeed + 1, aiDirectorAngle)}
                        disabled={!post || isAiDirecting}
                        className="inline-flex items-center gap-1.5 bg-gradient-to-r from-amber-400 to-fuchsia-400 hover:brightness-110 text-slate-950 text-xs font-extrabold px-3.5 py-1.5 rounded-lg shadow transition disabled:opacity-50"
                      >
                        {isAiDirecting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                        {aiDirectorPlan ? 'Tạo góc dựng khác' : 'Chạy AI Đạo diễn'}
                      </button>
                    </div>
                  </div>

                  {aiDirectorPlan && (
                    <div className="space-y-3 pt-2 border-t border-white/10">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-xs text-gray-200">
                          <strong className="text-amber-300">{aiDirectorPlan.pacingLabel}:</strong> {aiDirectorPlan.summary}
                        </p>
                        <button
                          type="button"
                          onClick={() => {
                            handleApplyAiDirectorPlan();
                            setThreadsTab('cards');
                          }}
                          className="inline-flex items-center gap-1 bg-emerald-400 hover:bg-emerald-300 text-slate-950 text-xs font-extrabold px-3.5 py-1.5 rounded-lg shadow"
                        >
                          <Check className="w-3.5 h-3.5" /> Áp dụng &amp; Sang Biên tập
                        </button>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
                        <div className="bg-studio-bg border border-white/10 rounded-xl px-3 py-2">
                          <span className="text-gray-400 block">Hook gợi ý:</span>
                          <span className="text-amber-200 font-bold">{aiDirectorPlan.hookHeadline}</span>
                        </div>
                        <div className="bg-studio-bg border border-white/10 rounded-xl px-3 py-2">
                          <span className="text-gray-400 block">Nhịp &amp; Meme:</span>
                          <span className="text-emerald-300 font-bold">
                            ~{aiDirectorPlan.estimatedDurationSec}s · {aiDirectorPlan.recommendedPostSpeed.toFixed(2)}x · {aiDirectorPlan.memeComboCount} Pairs
                          </span>
                        </div>
                        <div className="bg-studio-bg border border-white/10 rounded-xl px-3 py-2">
                          <span className="text-gray-400 block">BGM &amp; Outro:</span>
                          <span className="text-sky-300 font-bold">
                            {aiDirectorPlan.recommendedBgmId} · {aiDirectorPlan.recommendedOutro}
                          </span>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {aiDirectorPlan.beats.map((b, bi) => (
                          <span
                            key={b.itemId}
                            className="text-[10px] bg-studio-bg border border-studio-border rounded-lg px-2 py-1 text-gray-200"
                          >
                            <b className="text-fuchsia-300">#{bi + 1}</b> {b.displayName} ({b.emotion})
                            {b.memePairMode !== 'none' ? ` · 🎬 ${b.memePairPresetId || b.memePairMode}` : ''}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB 2: Biên tập thẻ (Compact Cards + Attached Media + Meme Pairs + Manual/Pool Add) */}
            {threadsTab === 'cards' && (
              <div className="space-y-3">
                {!post ? (
                  <div className="bg-studio-surface/60 border border-dashed border-studio-border rounded-2xl p-10 text-center space-y-3">
                    <MessageSquare className="w-9 h-9 text-gray-500 mx-auto" />
                    <p className="text-sm text-gray-200 font-bold">Chưa có bài viết Threads nào</p>
                    <p className="text-xs text-gray-400 max-w-md mx-auto">
                      Dán link Threads vào thanh phía trên rồi bấm <strong>Lấy bài</strong>, hoặc bấm <strong>Mock</strong> để trải nghiệm ngay.
                    </p>
                  </div>
                ) : (
                  <>
                    {allItems.map((item, idx) => {
                      const isOp = item.role === 'op';
                      const commentIdx = idx - 1;
                      const emoMeta = EMOTION_LABELS[item.emotion] || EMOTION_LABELS.neutral;
                      const isExtraOpen = Boolean(expandedCardIds[item.id]);
                      const itemStickers: StickerPlacement[] =
                        item.stickers && item.stickers.length > 0
                          ? item.stickers
                          : [
                              {
                                stickerId: item.stickerId,
                                stickerUrl: item.stickerUrl,
                                wiggleStyle: item.wiggleStyle,
                                zone: 'auto_free_space',
                                xNorm: 0.78,
                                yNorm: 0.76,
                                scale: 1.0,
                                flipX: false,
                              },
                            ];
                      const activeTagsInText = Array.from(
                        (item.ttsText || '').matchAll(/\[([a-zA-Z_]+)\]/g)
                      ).map((m) => m[1]);
                      const draft = cutDraft[item.id] || { startMs: 0, endMs: 400 };
                      const mediaCount = (item.mediaPreviewUrls || item.localMediaPaths || []).length;

                      return (
                        <div
                          key={item.id}
                          onClick={() => setSelectedPreviewId(item.id)}
                          className={`rounded-2xl border p-3.5 transition cursor-pointer space-y-2.5 ${
                            selectedPreviewId === item.id
                              ? 'bg-studio-card border-fuchsia-400/70 shadow-lg'
                              : 'bg-studio-surface border-studio-border hover:border-white/20'
                          } ${!item.enabled ? 'opacity-50' : ''}`}
                        >
                          {/* 1. Single Compact Header Row: [Bật/Tắt · Tên · Giọng · Đổi/Xóa] */}
                          <div className="flex flex-wrap items-center gap-2" onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={item.enabled}
                              onChange={(e) => updateItem(item.id, { enabled: e.target.checked })}
                              className="accent-emerald-500 w-4 h-4 shrink-0"
                            />
                            <span
                              className={`text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full shrink-0 ${
                                isOp
                                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                                  : item.isAuthorReply
                                  ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/40'
                                  : 'bg-slate-700/60 text-gray-300'
                              }`}
                            >
                              {isOp ? 'OP' : `#${commentIdx + 1}`}
                            </span>
                            <input
                              type="text"
                              value={item.displayName}
                              onChange={(e) => updateItem(item.id, { displayName: e.target.value })}
                              placeholder="Tên hiển thị"
                              className="bg-studio-bg border border-studio-border focus:border-indigo-400 rounded-lg px-2 py-1 text-xs font-bold text-white w-32 sm:w-36 outline-none"
                            />
                            <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border shrink-0 ${emoMeta.badge}`}>
                              {emoMeta.label}
                            </span>

                            {/* Compact Inline Voice Picker */}
                            {settings.ttsConfig.provider === 'elevenlabs_v3' && elevenVoices.length > 0 ? (
                              <select
                                value={item.voiceProfile.voiceId}
                                onChange={(e) => {
                                  const found = elevenVoices.find((v) => v.voiceId === e.target.value);
                                  updateItem(item.id, {
                                    voiceProfile: {
                                      ...item.voiceProfile,
                                      voiceId: e.target.value,
                                      label: found?.name || e.target.value,
                                    },
                                  });
                                }}
                                className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1 text-[11px] text-white max-w-[165px]"
                              >
                                {elevenVoices.map((v) => (
                                  <option key={v.voiceId} value={v.voiceId}>
                                    🎙 {v.name}
                                  </option>
                                ))}
                              </select>
                            ) : (
                              <select
                                value={
                                  item.voiceProfile.personaId ||
                                  `${item.voiceProfile.voiceId}|${item.voiceProfile.rate}|${item.voiceProfile.pitch}`
                                }
                                onChange={(e) => {
                                  const val = e.target.value;
                                  const found = assets?.voiceProfiles.find(
                                    (vp) =>
                                      (vp.personaId && vp.personaId === val) ||
                                      `${vp.voiceId}|${vp.rate}|${vp.pitch}` === val
                                  );
                                  if (found) updateItem(item.id, { voiceProfile: found });
                                }}
                                className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1 text-[11px] text-white max-w-[180px]"
                              >
                                {(assets?.voiceProfiles || [item.voiceProfile]).map((vp) => {
                                  const k = vp.personaId || `${vp.voiceId}|${vp.rate}|${vp.pitch}`;
                                  return (
                                    <option key={k} value={k}>
                                      🎙 {vp.label}
                                    </option>
                                  );
                                })}
                              </select>
                            )}

                            <div className="flex items-center gap-1 ml-auto">
                              {isOp ? (
                                <button
                                  type="button"
                                  onClick={handleApplyAdamToOp}
                                  className="text-[10px] font-bold px-2 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500/35 border border-amber-400/40 text-amber-200"
                                >
                                  🔥 Adam
                                </button>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    onClick={() => void handleRerollComment(commentIdx, item)}
                                    disabled={isFetchingMore}
                                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/30 border border-sky-400/35 text-sky-200 text-[10px] font-bold disabled:opacity-40"
                                    title="Đổi comment thật khác"
                                  >
                                    <RefreshCw className={`w-3 h-3 ${isFetchingMore ? 'animate-spin' : ''}`} />
                                    Đổi
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => moveComment(commentIdx, -1)}
                                    disabled={commentIdx === 0}
                                    className="p-1 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                                  >
                                    <ArrowUp className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => moveComment(commentIdx, 1)}
                                    disabled={commentIdx === post.comments.length - 1}
                                    className="p-1 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                                  >
                                    <ArrowDown className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteComment(item)}
                                    className="p-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/35 border border-rose-400/35 text-rose-300"
                                    title="Xóa comment"
                                  >
                                    <Trash2 className="w-3 h-3" />
                                  </button>
                                </>
                              )}
                            </div>
                          </div>

                          {/* 2. Two Side-by-Side Text Boxes: Chữ trên thẻ | Lời AI đọc + ✨ Dịch + ▶ Nghe */}
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5" onClick={(e) => e.stopPropagation()}>
                            <div className="space-y-1">
                              <span className="text-[10px] font-semibold text-gray-400 block">Chữ trên thẻ</span>
                              <textarea
                                rows={2}
                                value={item.displayText}
                                onChange={(e) => updateItem(item.id, { displayText: e.target.value })}
                                className="w-full bg-studio-bg/80 border border-studio-border focus:border-amber-400 rounded-xl px-2.5 py-1.5 text-xs text-gray-100 outline-none"
                              />
                            </div>
                            <div className="space-y-1">
                              <div className="flex items-center justify-between gap-1">
                                <span className="text-[10px] font-semibold text-indigo-300">
                                  Lời AI đọc {item.audioDurationMs ? `(${(item.audioDurationMs / 1000).toFixed(1)}s)` : ''}
                                </span>
                                <div className="flex items-center gap-1">
                                  <button
                                    type="button"
                                    onClick={() => void handleAutoNormalizeTts(item)}
                                    disabled={normalizingId === item.id}
                                    className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded bg-cyan-500/20 hover:bg-cyan-500/35 text-cyan-200 disabled:opacity-50"
                                  >
                                    {normalizingId === item.id ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : '✨'} Dịch
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => void handlePreviewItemTts(item)}
                                    disabled={previewLoadingId === item.id}
                                    className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/35 text-emerald-200 disabled:opacity-50"
                                  >
                                    {previewLoadingId === item.id ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : '▶'} Nghe
                                  </button>
                                </div>
                              </div>
                              <textarea
                                ref={(el) => {
                                  textareaRefs.current[item.id] = el;
                                }}
                                rows={2}
                                value={item.ttsText}
                                onChange={(e) => updateItem(item.id, { ttsText: e.target.value })}
                                className="w-full bg-studio-bg border border-studio-border focus:border-indigo-400 rounded-xl px-2.5 py-1.5 text-xs text-white outline-none"
                              />
                            </div>
                          </div>

                          {/* Inline Audio Preview Player if generated */}
                          {item.previewAudioUrl && (
                            <div className="pt-1" onClick={(e) => e.stopPropagation()}>
                              <audio key={item.previewAudioUrl} src={item.previewAudioUrl} controls className="w-full h-7" />
                            </div>
                          )}

                          {/* 3. Compact Footer Bar: Ảnh đính kèm (2 pha) + Cặp Meme + Collapsible Sticker/Trim/Tags */}
                          <div
                            className="flex flex-wrap items-center gap-2 pt-2 border-t border-white/10 text-[11px]"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {/* Attached Media Compact Controls */}
                            <label className="inline-flex items-center gap-1.5 text-cyan-200 font-semibold cursor-pointer">
                              <input
                                type="checkbox"
                                checked={Boolean(item.attachedMedia?.enabled && mediaCount > 0)}
                                disabled={mediaCount === 0}
                                onChange={(e) =>
                                  updateItem(item.id, {
                                    attachedMedia: {
                                      enabled: e.target.checked,
                                      revealMode: e.target.checked
                                        ? item.attachedMedia?.revealMode && item.attachedMedia.revealMode !== 'off'
                                          ? item.attachedMedia.revealMode
                                          : 'after_text'
                                        : 'off',
                                      displayDurationSec: item.attachedMedia?.displayDurationSec || 2.2,
                                      sfxId: item.attachedMedia?.sfxId || 'pop_bright.wav',
                                    },
                                  })
                                }
                                className="accent-cyan-400"
                              />
                              <ImageIcon className="w-3.5 h-3.5 text-cyan-300" />
                              Ảnh ({mediaCount})
                            </label>

                            {mediaCount > 0 && (
                              <select
                                value={item.attachedMedia?.revealMode || 'after_text'}
                                onChange={(e) => {
                                  const mode = e.target.value as AttachedMediaRevealMode;
                                  updateItem(item.id, {
                                    attachedMedia: {
                                      enabled: mode !== 'off',
                                      revealMode: mode,
                                      displayDurationSec: item.attachedMedia?.displayDurationSec || 2.2,
                                      sfxId: item.attachedMedia?.sfxId || 'pop_bright.wav',
                                    },
                                  });
                                }}
                                className="bg-studio-bg border border-cyan-500/35 rounded-lg px-2 py-1 text-[10px] text-white"
                              >
                                <option value="after_text">Chữ → Bung ảnh</option>
                                <option value="with_text">Cùng lúc</option>
                                <option value="off">Ẩn ảnh</option>
                              </select>
                            )}

                            <label className="inline-flex items-center gap-1 bg-cyan-500/15 hover:bg-cyan-500/30 border border-cyan-400/35 text-cyan-200 text-[10px] font-bold px-2 py-1 rounded-lg cursor-pointer">
                              {uploadingAttachedMediaItemId === item.id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Plus className="w-3 h-3" />
                              )}
                              Ảnh
                              <input
                                type="file"
                                accept=".png,.jpg,.jpeg,.webp,.gif,image/*"
                                className="hidden"
                                onChange={(e) => {
                                  const f = e.target.files?.[0];
                                  void handleUploadAttachedMedia(item, f);
                                  e.target.value = '';
                                }}
                              />
                            </label>

                            {/* Quick Meme Pair Picker on Comment Cards */}
                            {!isOp && (
                              <select
                                value={item.memePair?.presetId || ''}
                                onChange={(e) => applyMemePairPresetToItem(item, e.target.value)}
                                className="bg-studio-bg border border-amber-400/35 rounded-lg px-2 py-1 text-[10px] text-amber-100 max-w-[180px]"
                              >
                                <option value="">🎭 Cặp Meme: Tắt</option>
                                {(assets?.memePairPresets || []).map((pr) => (
                                  <option key={pr.id} value={pr.id}>
                                    🎭 {pr.name}
                                  </option>
                                ))}
                              </select>
                            )}

                            <button
                              type="button"
                              onClick={() => toggleCardExtra(item.id)}
                              className="ml-auto inline-flex items-center gap-1 text-[10px] font-bold text-gray-300 hover:text-white bg-studio-bg border border-studio-border px-2.5 py-1 rounded-lg"
                            >
                              Sticker / Cắt giọng / Meme
                              {isExtraOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                            </button>
                          </div>

                          {/* Attached Media Thumbnails Strip (visible whenever images exist) */}
                          {(item.mediaPreviewUrls || []).length > 0 && (
                            <div className="flex flex-wrap items-center gap-2 pt-1" onClick={(e) => e.stopPropagation()}>
                              {(item.mediaPreviewUrls || []).map((mUrl, mIdx) => (
                                <div
                                  key={`${mUrl}_${mIdx}`}
                                  className="relative w-14 h-14 rounded-lg overflow-hidden border border-cyan-400/40 bg-black/50 group"
                                >
                                  <img src={mUrl} alt={`Ảnh ${mIdx + 1}`} className="w-full h-full object-contain" />
                                  <button
                                    type="button"
                                    onClick={() => handleRemoveAttachedMedia(item, mIdx)}
                                    className="absolute top-0.5 right-0.5 p-0.5 rounded bg-rose-600/90 text-white opacity-0 group-hover:opacity-100 transition"
                                  >
                                    <X className="w-2.5 h-2.5" />
                                  </button>
                                </div>
                              ))}
                              <select
                                value={String(item.attachedMedia?.displayDurationSec || 2.2)}
                                onChange={(e) =>
                                  updateItem(item.id, {
                                    attachedMedia: {
                                      enabled: Boolean(item.attachedMedia?.enabled ?? true),
                                      revealMode: item.attachedMedia?.revealMode || 'after_text',
                                      displayDurationSec: Number(e.target.value),
                                      sfxId: item.attachedMedia?.sfxId || 'pop_bright.wav',
                                    },
                                  })
                                }
                                className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                              >
                                <option value="1.5">⏱ 1.5s</option>
                                <option value="2.2">⏱ 2.2s</option>
                                <option value="3">⏱ 3.0s</option>
                              </select>
                            </div>
                          )}

                          {/* Collapsible Per-Card Advanced Drawer: Emotion Tags + Trim/Cut + Stickers + Reaction/Meme Pair Detail */}
                          {isExtraOpen && (
                            <div
                              className="bg-studio-bg/80 border border-studio-border rounded-xl p-3 space-y-3"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {/* Emotion Tag Chips */}
                              <div className="space-y-1">
                                <div className="flex items-center justify-between text-[10px] text-gray-400">
                                  <span>Thẻ cảm xúc [tag] chèn vào Lời AI đọc:</span>
                                  {activeTagsInText.length > 0 && (
                                    <span className="text-fuchsia-300 font-mono">
                                      Đang dùng: {activeTagsInText.map((t) => `[${t}]`).join(' ')}
                                    </span>
                                  )}
                                </div>
                                <div className="flex flex-wrap gap-1">
                                  {Object.entries(emotionTagsMap).map(([tagKey, vnLabel]) => (
                                    <button
                                      key={tagKey}
                                      type="button"
                                      onClick={() => insertAudioTagAtCursor(item, tagKey)}
                                      className="text-[10px] bg-studio-surface hover:bg-indigo-500/25 border border-studio-border text-gray-300 hover:text-white px-2 py-0.5 rounded-full"
                                    >
                                      <span className="text-fuchsia-300 font-mono">[{tagKey}]</span> {vnLabel}
                                    </button>
                                  ))}
                                </div>
                              </div>

                              {/* Audio Waveform + Trim/Cut Controls */}
                              <div className="space-y-1.5 pt-2 border-t border-white/10">
                                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                                  <button
                                    type="button"
                                    onClick={() => handlePreviewItemTts(item)}
                                    disabled={previewLoadingId === item.id}
                                    className="inline-flex items-center gap-1 bg-indigo-500/20 border border-indigo-400/40 text-indigo-200 font-bold px-2.5 py-1 rounded-lg"
                                  >
                                    <Scissors className="w-3 h-3" /> Tạo sóng âm &amp; Cắt lỗi
                                  </button>
                                  <label className="flex items-center gap-1 text-gray-300">
                                    Đầu(ms):
                                    <input
                                      type="number"
                                      min={0}
                                      step={50}
                                      value={item.trimStartMs || 0}
                                      onChange={(e) => updateItem(item.id, { trimStartMs: Math.max(0, Number(e.target.value)) })}
                                      className="w-14 bg-studio-surface border border-studio-border rounded px-1.5 py-0.5 text-white"
                                    />
                                  </label>
                                  <label className="flex items-center gap-1 text-gray-300">
                                    Cuối(ms):
                                    <input
                                      type="number"
                                      min={0}
                                      step={50}
                                      value={item.trimEndMs || 0}
                                      onChange={(e) => updateItem(item.id, { trimEndMs: Math.max(0, Number(e.target.value)) })}
                                      className="w-14 bg-studio-surface border border-studio-border rounded px-1.5 py-0.5 text-white"
                                    />
                                  </label>
                                  <div className="flex items-center gap-1 text-gray-300">
                                    <input
                                      type="number"
                                      min={0}
                                      step={50}
                                      value={draft.startMs}
                                      onChange={(e) => setCutDraft({ ...cutDraft, [item.id]: { ...draft, startMs: Number(e.target.value) } })}
                                      className="w-12 bg-studio-surface border border-studio-border rounded px-1 py-0.5 text-white"
                                    />
                                    <span>→</span>
                                    <input
                                      type="number"
                                      min={0}
                                      step={50}
                                      value={draft.endMs}
                                      onChange={(e) => setCutDraft({ ...cutDraft, [item.id]: { ...draft, endMs: Number(e.target.value) } })}
                                      className="w-12 bg-studio-surface border border-studio-border rounded px-1 py-0.5 text-white"
                                    />
                                    <button
                                      type="button"
                                      onClick={() => {
                                        if (draft.endMs > draft.startMs) {
                                          updateItem(item.id, { cutRanges: [...(item.cutRanges || []), [draft.startMs, draft.endMs]] });
                                        }
                                      }}
                                      className="bg-rose-500/20 border border-rose-400/40 text-rose-200 px-2 py-0.5 rounded font-bold"
                                    >
                                      + Cắt
                                    </button>
                                  </div>
                                </div>

                                {item.waveformPeaks && item.waveformPeaks.length > 0 && (
                                  <div className="h-7 flex items-end gap-[2px] bg-black/40 rounded-lg px-2 py-1">
                                    {item.waveformPeaks.map((pk, pi) => (
                                      <div
                                        key={pi}
                                        className="flex-1 bg-indigo-400/80 rounded-t-sm"
                                        style={{ height: `${Math.max(12, Math.round(pk * 100))}%` }}
                                      />
                                    ))}
                                  </div>
                                )}

                                {item.cutRanges && item.cutRanges.length > 0 && (
                                  <div className="flex flex-wrap gap-1">
                                    {item.cutRanges.map((rng, ri) => (
                                      <span key={ri} className="text-[10px] bg-rose-500/15 border border-rose-400/35 text-rose-200 px-2 py-0.5 rounded-full">
                                        Bỏ {rng[0]}–{rng[1]}ms{' '}
                                        <button
                                          type="button"
                                          onClick={() => updateItem(item.id, { cutRanges: (item.cutRanges || []).filter((_, k) => k !== ri) })}
                                          className="font-bold hover:text-white"
                                        >
                                          ×
                                        </button>
                                      </span>
                                    ))}
                                  </div>
                                )}
                              </div>

                              {/* Sticker Slots (up to 2) */}
                              <div className="space-y-1.5 pt-2 border-t border-white/10">
                                <div className="flex items-center justify-between text-[11px]">
                                  <span className="font-bold text-fuchsia-300 flex items-center gap-1">
                                    <Sticker className="w-3.5 h-3.5" /> Sticker ({itemStickers.length}/2)
                                  </span>
                                  {itemStickers.length < 2 && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        updateItemStickerSlot(item, 1, {
                                          stickerId: itemStickers[0]?.stickerId,
                                          stickerUrl: itemStickers[0]?.stickerUrl,
                                          zone: 'bottom_left_free',
                                        })
                                      }
                                      className="text-[10px] font-bold text-fuchsia-300"
                                    >
                                      + Sticker #2
                                    </button>
                                  )}
                                </div>
                                {itemStickers.map((pl, sIdx) => (
                                  <div key={sIdx} className="flex flex-wrap items-center gap-2 bg-studio-surface/70 rounded-lg p-2">
                                    <div className="w-10 h-10 rounded-lg bg-black/40 flex items-center justify-center p-1 shrink-0">
                                      {pl.stickerUrl ? (
                                        <img
                                          src={pl.stickerUrl}
                                          alt="sticker"
                                          className={`w-full h-full object-contain ${WIGGLE_CLASS_MAP[pl.wiggleStyle]}`}
                                          style={{ transform: pl.flipX ? 'scaleX(-1)' : undefined }}
                                        />
                                      ) : (
                                        <Sticker className="w-4 h-4 text-gray-500" />
                                      )}
                                    </div>
                                    <select
                                      value={pl.zone}
                                      onChange={(e) => updateItemStickerSlot(item, sIdx, { zone: e.target.value as StickerZone })}
                                      className="bg-studio-bg border border-studio-border rounded px-2 py-1 text-[10px] text-white"
                                    >
                                      {STICKER_ZONE_OPTIONS.map((z) => (
                                        <option key={z.id} value={z.id}>{z.label}</option>
                                      ))}
                                    </select>
                                    <select
                                      value={pl.wiggleStyle}
                                      onChange={(e) => updateItemStickerSlot(item, sIdx, { wiggleStyle: e.target.value as WiggleStyle })}
                                      className="bg-studio-bg border border-studio-border rounded px-2 py-1 text-[10px] text-white"
                                    >
                                      {WIGGLE_LABELS.map((w) => (
                                        <option key={w.id} value={w.id}>{w.label}</option>
                                      ))}
                                    </select>
                                    <input
                                      type="range"
                                      min={0.6}
                                      max={1.8}
                                      step={0.1}
                                      value={pl.scale}
                                      onChange={(e) => updateItemStickerSlot(item, sIdx, { scale: Number(e.target.value) })}
                                      className="w-16 accent-fuchsia-500"
                                      title={`Size ${pl.scale.toFixed(1)}x`}
                                    />
                                    <button
                                      type="button"
                                      onClick={() => updateItemStickerSlot(item, sIdx, { flipX: !pl.flipX })}
                                      className={`p-1 rounded border ${pl.flipX ? 'bg-fuchsia-500/25 border-fuchsia-400 text-fuchsia-200' : 'bg-studio-bg border-studio-border text-gray-300'}`}
                                    >
                                      <FlipHorizontal className="w-3 h-3" />
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setPickerContext({ itemId: item.id, slotIdx: sIdx });
                                        setPickerEmotionFilter(item.emotion);
                                        setUploadEmotion(item.emotion);
                                      }}
                                      className="bg-indigo-500/20 border border-indigo-400/40 text-indigo-200 text-[10px] font-bold px-2 py-1 rounded"
                                    >
                                      Đổi
                                    </button>
                                    {sIdx > 0 && (
                                      <button
                                        type="button"
                                        onClick={() => updateItem(item.id, { stickers: itemStickers.filter((_, k) => k !== sIdx) })}
                                        className="p-1 rounded bg-rose-500/15 text-rose-300"
                                      >
                                        <Trash2 className="w-3 h-3" />
                                      </button>
                                    )}
                                  </div>
                                ))}
                              </div>

                              {/* Punchline / Stacked + Floating Meme & Meme Pair Detail */}
                              <div className="space-y-2 pt-2 border-t border-white/10 text-[11px]">
                                <div className="flex flex-wrap items-center gap-4">
                                  <label className="inline-flex items-center gap-1.5 text-amber-200 cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={Boolean(item.punchlineReveal)}
                                      onChange={(e) => updateItem(item.id, { punchlineReveal: e.target.checked })}
                                      className="accent-amber-400"
                                    />
                                    Bung chốt hạ (||)
                                  </label>
                                  {!isOp && commentIdx > 0 && (
                                    <label className="inline-flex items-center gap-1.5 text-sky-200 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={Boolean(item.stackedWithPrev)}
                                        onChange={(e) => updateItem(item.id, { stackedWithPrev: e.target.checked })}
                                        className="accent-sky-400"
                                      />
                                      Nối dưới cmt trước
                                    </label>
                                  )}
                                  {!isOp && (
                                    <label className="inline-flex items-center gap-1.5 text-rose-200 font-bold cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={Boolean(item.reactionPunchline?.enabled)}
                                        onChange={(e) =>
                                          updateItem(item.id, {
                                            reactionPunchline: {
                                              enabled: e.target.checked,
                                              reactionId: item.reactionPunchline?.reactionId || 'smart_sfx_only',
                                              sfxId: item.reactionPunchline?.sfxId || 'laugh_burst.wav',
                                              memeStyle: item.reactionPunchline?.memeStyle || 'auto',
                                              placement: item.reactionPunchline?.placement || 'below_card',
                                              chromaKeyGreen: Boolean(item.reactionPunchline?.chromaKeyGreen),
                                              durationSec: item.reactionPunchline?.durationSec || 1.45,
                                              useAssetAudio: true,
                                              emotion: item.reactionPunchline?.emotion,
                                              assetPath: item.reactionPunchline?.assetPath,
                                              assetUrl: item.reactionPunchline?.assetUrl,
                                            },
                                          })
                                        }
                                        className="accent-rose-500"
                                      />
                                      Floating Meme / SFX
                                    </label>
                                  )}
                                </div>

                                {!isOp && item.reactionPunchline?.enabled && (
                                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                                    <select
                                      value={item.reactionPunchline.reactionId || item.reactionPunchline.assetId || 'smart_sfx_only'}
                                      onChange={(e) => {
                                        const rid = e.target.value;
                                        const picked = assets?.reactions?.find((r) => r.id === rid);
                                        updateItem(item.id, {
                                          reactionPunchline: {
                                            ...item.reactionPunchline!,
                                            reactionId: rid,
                                            assetId: rid,
                                            assetUrl: picked?.url || null,
                                            emotion: picked?.emotion || item.reactionPunchline?.emotion,
                                            sfxId: picked?.defaultSfxId || item.reactionPunchline?.sfxId || 'laugh_burst.wav',
                                          },
                                        });
                                      }}
                                      className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                    >
                                      <option value="smart_sfx_only">🔊 Chỉ Smart SFX</option>
                                      <option value="auto">🎬 Tự chọn Meme</option>
                                      {(assets?.reactions || []).map((rc) => (
                                        <option key={rc.id} value={rc.id}>
                                          {rc.isCustom ? '⭐ ' : ''}{rc.name} ({rc.emotion})
                                        </option>
                                      ))}
                                    </select>

                                    <select
                                      value={item.reactionPunchline.placement || 'below_card'}
                                      onChange={(e) =>
                                        updateItem(item.id, {
                                          reactionPunchline: { ...item.reactionPunchline!, placement: e.target.value as MemePlacement },
                                        })
                                      }
                                      className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                    >
                                      <option value="below_card">⬇ Dưới thẻ</option>
                                      <option value="top_right_corner">↗ Góc trên-phải</option>
                                      <option value="fullscreen_cutaway">🎬 Cutaway toàn khung</option>
                                    </select>

                                    <div className="flex items-center gap-1">
                                      <select
                                        value={item.reactionPunchline.sfxId || 'laugh_burst.wav'}
                                        onChange={(e) =>
                                          updateItem(item.id, {
                                            reactionPunchline: { ...item.reactionPunchline!, sfxId: e.target.value },
                                          })
                                        }
                                        className="flex-1 min-w-0 bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                      >
                                        {(assets?.sfxList || []).map((sfx) => (
                                          <option key={sfx.filename} value={sfx.filename}>{sfx.name}</option>
                                        ))}
                                      </select>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          const s = assets?.sfxList?.find(
                                            (x) => x.filename === item.reactionPunchline?.sfxId || x.id === item.reactionPunchline?.sfxId
                                          );
                                          if (s) playSfxSample(s.url);
                                        }}
                                        className="p-1 rounded bg-cyan-500/20 text-cyan-200"
                                      >
                                        <Play className="w-3 h-3" />
                                      </button>
                                      <label className="inline-flex items-center gap-0.5 text-[10px] text-emerald-300 cursor-pointer shrink-0">
                                        <input
                                          type="checkbox"
                                          checked={Boolean(item.reactionPunchline?.chromaKeyGreen)}
                                          onChange={(e) =>
                                            updateItem(item.id, {
                                              reactionPunchline: { ...item.reactionPunchline!, chromaKeyGreen: e.target.checked },
                                            })
                                          }
                                          className="accent-emerald-400"
                                        />
                                        🟩
                                      </label>
                                    </div>

                                    {item.reactionPunchline.placement === 'fullscreen_cutaway' && (
                                      <select
                                        value={item.reactionPunchline.memeStyle || 'auto'}
                                        onChange={(e) =>
                                          updateItem(item.id, {
                                            reactionPunchline: { ...item.reactionPunchline!, memeStyle: e.target.value as MemeStyle },
                                          })
                                        }
                                        className="sm:col-span-3 bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                      >
                                        {MEME_STYLE_OPTIONS.map((opt) => (
                                          <option key={opt.id} value={opt.id}>{opt.label}</option>
                                        ))}
                                      </select>
                                    )}
                                  </div>
                                )}

                                {!isOp && item.memePair && item.memePair.mode !== 'none' && (
                                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-1.5 pt-1">
                                    <select
                                      value={item.memePair.mode}
                                      onChange={(e) =>
                                        updateItem(item.id, {
                                          memePair: { ...item.memePair!, mode: e.target.value as MemePairMode },
                                        })
                                      }
                                      className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                    >
                                      <option value="setup_payoff">Setup→Payoff</option>
                                      <option value="dual_corner">Dual-Corner</option>
                                      <option value="single">Single</option>
                                    </select>
                                    <select
                                      value={item.memePair.primaryReactionId || ''}
                                      onChange={(e) =>
                                        updateItem(item.id, {
                                          memePair: { ...item.memePair!, primaryReactionId: e.target.value || null },
                                        })
                                      }
                                      className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                    >
                                      <option value="">Meme 1 (Auto)</option>
                                      {(assets?.reactions || []).filter((r) => r.isCustom).map((rc) => (
                                        <option key={rc.id} value={rc.id}>⭐ {rc.name}</option>
                                      ))}
                                    </select>
                                    <select
                                      value={item.memePair.secondaryReactionId || ''}
                                      onChange={(e) =>
                                        updateItem(item.id, {
                                          memePair: { ...item.memePair!, secondaryReactionId: e.target.value || null },
                                        })
                                      }
                                      className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1 text-[10px] text-white"
                                    >
                                      <option value="">Meme 2 (Auto)</option>
                                      {(assets?.reactions || []).filter((r) => r.isCustom).map((rc) => (
                                        <option key={rc.id} value={rc.id}>⭐ {rc.name}</option>
                                      ))}
                                    </select>
                                    <label className="inline-flex items-center gap-1 text-[10px] text-emerald-300 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={Boolean(item.memePair.chromaKeyGreen)}
                                        onChange={(e) =>
                                          updateItem(item.id, {
                                            memePair: { ...item.memePair!, chromaKeyGreen: e.target.checked },
                                          })
                                        }
                                        className="accent-emerald-400"
                                      />
                                      🟩 Xóa phông xanh
                                    </label>
                                  </div>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}

                    {/* Manual Comment Creator Drawer */}
                    {showAddManualCmt && (
                      <div className="bg-sky-950/30 border border-sky-400/40 rounded-2xl p-3.5 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-sky-200">✍️ Tự thêm comment thủ công</span>
                          <button type="button" onClick={() => setShowAddManualCmt(false)} className="text-gray-400 hover:text-white">
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                          <input
                            type="text"
                            value={manualCmtName}
                            onChange={(e) => setManualCmtName(e.target.value)}
                            placeholder="Tên hiển thị (VD: Minh Quân)"
                            className="bg-studio-bg border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                          />
                          <select
                            value={manualCmtEmotion}
                            onChange={(e) => setManualCmtEmotion(e.target.value as EmotionType)}
                            className="bg-studio-bg border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                          >
                            <option value="laugh">😂 Hài</option>
                            <option value="shock">😱 Sốc</option>
                            <option value="sarcastic">😏 Cà khịa</option>
                            <option value="angry">😡 Cọc</option>
                            <option value="sad">😢 Buồn</option>
                            <option value="thinking">🤔 Suy ngẫm</option>
                            <option value="neutral">💬 Bình thường</option>
                          </select>
                          <button
                            type="button"
                            onClick={handleAddManualComment}
                            className="bg-sky-400 hover:bg-sky-300 text-slate-950 font-extrabold text-xs px-3 py-1.5 rounded-lg"
                          >
                            + Thêm vào danh sách
                          </button>
                        </div>
                        <textarea
                          rows={2}
                          value={manualCmtText}
                          onChange={(e) => setManualCmtText(e.target.value)}
                          placeholder="Nội dung comment (dùng || để bung chốt hạ)..."
                          className="w-full bg-studio-bg border border-studio-border rounded-lg p-2 text-xs text-white"
                        />
                      </div>
                    )}

                    {/* Bottom Pool & Manual Comment Bar */}
                    <div className="bg-studio-surface border border-studio-border rounded-2xl p-3 flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setShowAddManualCmt((v) => !v)}
                        className="inline-flex items-center gap-1 bg-sky-500/15 hover:bg-sky-500/30 border border-sky-400/40 text-sky-200 text-xs font-bold px-3 py-2 rounded-xl transition"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        + Tự thêm comment
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAppendFromPool()}
                        disabled={isFetchingMore}
                        className="inline-flex items-center gap-1 bg-indigo-500/15 hover:bg-indigo-500/30 border border-indigo-400/40 text-indigo-200 text-xs font-bold px-3 py-2 rounded-xl transition disabled:opacity-50"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        + Lấy thêm ({availablePoolCount})
                      </button>
                      {post.source === 'playwright' && (
                        <button
                          type="button"
                          onClick={() => void handleFetchMoreComments()}
                          disabled={isFetchingMore}
                          className="inline-flex items-center gap-1 bg-white/5 hover:bg-white/10 border border-studio-border text-gray-200 text-xs font-bold px-3 py-2 rounded-xl transition disabled:opacity-50"
                        >
                          {isFetchingMore ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
                          Cào sâu
                        </button>
                      )}
                    </div>
                  </>
                )}
              </div>
            )}

            {/* TAB 3: Xuất video */}
            {threadsTab === 'export' && (
              <div className="bg-studio-surface border border-studio-border rounded-2xl p-5 space-y-4">
                <h2 className="text-sm font-extrabold text-white flex items-center gap-2">
                  <Film className="w-4 h-4 text-emerald-400" />
                  Tóm tắt &amp; Xuất Video ({settings.aspectRatio})
                </h2>

                {post && settings.enableTopicHook && (
                  <label className="space-y-1 block">
                    <span className="text-xs font-bold text-amber-300">Tiêu đề Topic Hook mở đầu (0.9s)</span>
                    <input
                      type="text"
                      value={post.topicTitle || ''}
                      onChange={(e) => setPost({ ...post, topicTitle: e.target.value })}
                      placeholder="Nhập tiêu đề giật tít..."
                      className="w-full bg-studio-bg border border-studio-border focus:border-amber-400 rounded-xl px-3 py-2 text-xs text-white font-semibold outline-none"
                    />
                  </label>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                  <div className="bg-studio-bg border border-studio-border rounded-xl p-3">
                    <div className="text-gray-400 text-[10px]">Số thẻ dựng</div>
                    <div className="font-extrabold text-white mt-0.5">{allItems.filter((i) => i.enabled).length} thẻ</div>
                  </div>
                  <div className="bg-studio-bg border border-studio-border rounded-xl p-3">
                    <div className="text-gray-400 text-[10px]">Khung hình</div>
                    <div className="font-extrabold text-fuchsia-300 mt-0.5">{settings.aspectRatio}</div>
                  </div>
                  <div className="bg-studio-bg border border-studio-border rounded-xl p-3">
                    <div className="text-gray-400 text-[10px]">Tốc độ đọc</div>
                    <div className="font-extrabold text-amber-300 mt-0.5">{settings.ttsConfig.postSpeed.toFixed(2)}x</div>
                  </div>
                  <div className="bg-studio-bg border border-studio-border rounded-xl p-3">
                    <div className="text-gray-400 text-[10px]">Watermark</div>
                    <div className="font-extrabold text-sky-300 truncate mt-0.5">
                      {watermark.enabled ? watermark.text || 'Bật' : 'Tắt'}
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={handleRenderEdited}
                  disabled={!post || !!isRenderingNow}
                  className="w-full inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-extrabold py-3 rounded-xl shadow-lg transition disabled:opacity-50"
                >
                  {isRenderingNow ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  {isRenderingNow ? `Đang xuất video (${job?.progress || 0}%)...` : `Xuất Video ${settings.aspectRatio}`}
                </button>
              </div>
            )}
          </div>

          {/* RIGHT STICKY SIDEBAR (~35%): Live Preview + Quick Controls + 1 Collapsed Advanced Drawer */}
          <aside className="lg:col-span-4 lg:sticky lg:top-16 space-y-3.5">
            <div className="bg-studio-surface border border-studio-border rounded-2xl p-4 shadow-xl space-y-3.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-extrabold text-white flex items-center gap-1.5">
                  <Film className="w-4 h-4 text-fuchsia-400" />
                  Xem Trước ({settings.aspectRatio})
                </h3>
                {job?.status === 'done' ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-300 bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 rounded-full">
                    <CheckCircle2 className="w-3 h-3" /> {job.durationSec}s
                  </span>
                ) : activePreviewItem && settings.showSticker ? (
                  <span className="text-[10px] text-fuchsia-300 flex items-center gap-1">
                    <Move className="w-3 h-3" /> Kéo sticker
                  </span>
                ) : null}
              </div>

              {isRenderingNow && job && (
                <div className="bg-indigo-500/10 border border-indigo-500/35 rounded-xl p-2.5 space-y-1.5">
                  <div className="flex items-center justify-between text-[11px] font-semibold text-indigo-200">
                    <span className="flex items-center gap-1.5 truncate">
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400 shrink-0" />
                      {job.message || 'Đang dựng...'}
                    </span>
                    <span>{job.progress}%</span>
                  </div>
                  <div className="w-full h-1.5 bg-studio-bg rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 transition-all duration-300"
                      style={{ width: `${job.progress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Live 9:16 / 16:9 Mini Canvas or Exported Video Player */}
              <div
                ref={miniCanvasRef}
                onPointerMove={handleMiniCanvasPointerMove}
                className={`mx-auto w-full ${
                  settings.aspectRatio === '16:9' ? 'aspect-video' : 'max-w-[270px] aspect-[9/16]'
                } rounded-2xl overflow-hidden border border-studio-border bg-studio-bg relative shadow-2xl select-none flex items-center justify-center`}
              >
                {job?.status === 'done' && job.videoUrl ? (
                  <video
                    key={job.videoUrl}
                    src={job.videoUrl}
                    controls
                    autoPlay
                    loop
                    playsInline
                    className="w-full h-full object-contain bg-black"
                  />
                ) : (
                  <div
                    className={`w-full h-full p-3 flex flex-col justify-between relative ${
                      settings.theme === 'dark'
                        ? 'bg-gradient-to-br from-slate-900 via-indigo-950 to-purple-950'
                        : 'bg-gradient-to-br from-slate-200 via-indigo-100 to-purple-100'
                    }`}
                  >
                    {(settings.backgroundType === 'video' || settings.backgroundType === 'youtube_minecraft') &&
                      selectedBgObj?.thumbnailUrl && (
                        <img
                          src={selectedBgObj.thumbnailUrl}
                          alt={selectedBgObj.name}
                          className="absolute inset-0 w-full h-full object-cover opacity-65 pointer-events-none"
                        />
                      )}

                    {activePreviewItem ? (
                      <div
                        className={`relative z-10 my-auto mx-auto w-full ${
                          settings.aspectRatio === '16:9' ? 'max-w-[74%]' : 'max-w-[96%]'
                        }`}
                      >
                        {activePreviewItem.role !== 'op' && post && settings.opCardSize !== 'hidden' && (
                          <div
                            className={`mb-2 rounded-xl px-2.5 py-2 text-[10px] border backdrop-blur-md shadow ${
                              settings.theme === 'dark'
                                ? 'bg-[#121212]/95 border-amber-400/50 text-gray-100'
                                : 'bg-white/95 border-amber-500/50 text-slate-800'
                            }`}
                          >
                            <div className="flex items-center gap-1 mb-0.5">
                              <span className="text-[8px] font-extrabold px-1 py-0.5 rounded bg-amber-500/20 text-amber-300">
                                CHỦ THỚT
                              </span>
                              <span className="font-bold text-amber-300 truncate">
                                {resolvePreviewVisibleName(post.op, settings.hideThreadId)}
                              </span>
                            </div>
                            <p className={settings.opCardSize === 'large' ? 'line-clamp-2 leading-snug' : 'truncate'}>
                              {post.op.displayText}
                            </p>
                          </div>
                        )}

                        <div
                          className={`rounded-xl p-3 shadow-2xl border ${
                            settings.theme === 'dark'
                              ? 'bg-[#121212]/95 border-[#2A2A2A] text-white'
                              : 'bg-white border-slate-200 text-slate-900'
                          }`}
                        >
                          <div className="flex items-center gap-2 mb-1.5">
                            <div className="w-6 h-6 rounded-full bg-gradient-to-br from-indigo-500 to-pink-500 text-white text-[10px] font-extrabold flex items-center justify-center shrink-0">
                              {resolvePreviewVisibleName(activePreviewItem, settings.hideThreadId).charAt(0).toUpperCase()}
                            </div>
                            <div className="min-w-0">
                              <p className="text-[11px] font-bold truncate">
                                {resolvePreviewVisibleName(activePreviewItem, settings.hideThreadId)}
                              </p>
                              <p className="text-[9px] opacity-60 truncate">
                                {settings.hideThreadId ? activePreviewItem.timeAgo : `@${activePreviewItem.username}`}
                              </p>
                            </div>
                          </div>
                          <p className="text-[11px] leading-snug font-medium line-clamp-5">{activePreviewItem.displayText}</p>
                        </div>

                        {activePreviewItem.attachedMedia?.enabled &&
                          activePreviewItem.attachedMedia.revealMode !== 'off' &&
                          (activePreviewItem.mediaPreviewUrls || []).length > 0 && (
                            <div className="mt-2 flex justify-center">
                              <div className="relative rounded-lg overflow-hidden border border-white/80 shadow-lg bg-black/60 max-w-[90%]">
                                <img
                                  src={activePreviewItem.mediaPreviewUrls![0]}
                                  alt="Attached media preview"
                                  className="max-h-24 w-auto object-contain"
                                />
                                <span className="absolute bottom-0.5 right-0.5 text-[8px] font-bold bg-black/80 text-cyan-200 px-1 rounded">
                                  {activePreviewItem.attachedMedia.revealMode === 'after_text'
                                    ? `Pha 2 · ${activePreviewItem.attachedMedia.displayDurationSec}s`
                                    : 'Cùng chữ'}
                                </span>
                              </div>
                            </div>
                          )}
                      </div>
                    ) : (
                      <div className="relative z-10 text-center space-y-1.5 opacity-60 my-auto">
                        <Sticker className="w-9 h-9 mx-auto" />
                        <p className="text-[11px] px-4">Xem trước khung {settings.aspectRatio}</p>
                      </div>
                    )}

                    {/* Draggable Wiggling Stickers */}
                    {activePreviewItem &&
                      settings.showSticker &&
                      activePreviewStickers.map((pl, sIdx) => {
                        if (!pl.stickerUrl) return null;
                        const { leftPct, topPct } = zonePreviewPercent(pl);
                        return (
                          <div
                            key={sIdx}
                            onPointerDown={(e) => {
                              e.stopPropagation();
                              setDraggingSlot({ itemId: activePreviewItem.id, slotIdx: sIdx });
                            }}
                            style={{
                              left: `${leftPct}%`,
                              top: `${topPct}%`,
                              transform: `translate(-50%, -50%) scale(${pl.scale || 1}) ${pl.flipX ? 'scaleX(-1)' : ''}`,
                            }}
                            className="absolute z-20 cursor-grab active:cursor-grabbing"
                          >
                            <img
                              src={pl.stickerUrl}
                              alt="draggable sticker"
                              draggable={false}
                              className={`w-12 h-12 object-contain drop-shadow-xl ${WIGGLE_CLASS_MAP[pl.wiggleStyle]}`}
                            />
                          </div>
                        );
                      })}

                    {settings.showSubtitles && (
                      <div className="relative z-10 pb-3 flex justify-center">
                        <div className="bg-black/85 text-white text-[10px] font-extrabold px-2.5 py-1 rounded-lg">
                          Phụ đề <span className="text-yellow-300">Karaoke</span>
                        </div>
                      </div>
                    )}

                    {watermark.enabled && watermark.text.trim() && (
                      <div
                        style={{
                          opacity: watermark.opacity,
                          fontSize: `${Math.max(8, Math.round(watermark.fontSize * 0.30))}px`,
                        }}
                        className={`absolute z-20 font-extrabold text-white pointer-events-none max-w-[78%] truncate ${
                          watermark.position === 'top_left'
                            ? 'top-3 left-2.5'
                            : watermark.position === 'top_right'
                            ? 'top-3 right-2.5'
                            : watermark.position === 'bottom_left'
                            ? 'bottom-5 left-2.5'
                            : 'bottom-5 right-3'
                        } ${
                          watermark.style === 'glass_pill'
                            ? 'bg-black/55 backdrop-blur-sm border border-white/25 px-1.5 py-0.5 rounded-full'
                            : 'drop-shadow-[0_1px_3px_rgba(0,0,0,0.95)]'
                        }`}
                      >
                        {watermark.text}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Essential Quick Controls: Minecraft BG, Theme, Aspect, Speed, Outro, Export */}
              <div className="space-y-2.5 pt-1 text-xs">
                {!hasRealMinecraftBg && (
                  <button
                    type="button"
                    onClick={() => void handleQuickDownloadMinecraft()}
                    disabled={quickDownloadingMc}
                    className="w-full inline-flex items-center justify-center gap-1.5 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/40 text-emerald-200 text-[11px] font-bold py-1.5 px-3 rounded-xl transition disabled:opacity-50"
                  >
                    {quickDownloadingMc ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Zap className="w-3.5 h-3.5" />}
                    {quickDownloadingMc ? 'Đang tải Minecraft 3D...' : '⚡ Tải nhanh 1 clip Minecraft 3D'}
                  </button>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <div className="grid grid-cols-2 bg-studio-bg border border-studio-border rounded-lg p-0.5 gap-0.5">
                    <button
                      type="button"
                      onClick={() => setSettings({ ...settings, aspectRatio: '9:16' })}
                      className={`py-1.5 rounded text-[11px] font-bold flex items-center justify-center gap-1 ${
                        settings.aspectRatio === '9:16' ? 'bg-fuchsia-500 text-white' : 'text-gray-400'
                      }`}
                    >
                      <Smartphone className="w-3 h-3" /> 9:16
                    </button>
                    <button
                      type="button"
                      onClick={() => setSettings({ ...settings, aspectRatio: '16:9' })}
                      className={`py-1.5 rounded text-[11px] font-bold flex items-center justify-center gap-1 ${
                        settings.aspectRatio === '16:9' ? 'bg-indigo-500 text-white' : 'text-gray-400'
                      }`}
                    >
                      <Monitor className="w-3 h-3" /> 16:9
                    </button>
                  </div>

                  <select
                    value={settings.theme}
                    onChange={(e) => setSettings({ ...settings, theme: e.target.value as ThemeMode })}
                    className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-xs text-white"
                    aria-label="Giao diện thẻ"
                  >
                    <option value="light">☀ Thẻ Sáng</option>
                    <option value="dark">🌙 Thẻ Tối</option>
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={settings.backgroundType}
                    onChange={(e) => setSettings({ ...settings, backgroundType: e.target.value as BackgroundType })}
                    className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-xs text-white"
                    aria-label="Nền video"
                  >
                    <option value="youtube_minecraft">🎮 Minecraft Auto</option>
                    <option value="video">📁 Video trong kho</option>
                    <option value="gradient">🌈 Gradient động</option>
                    <option value="post_media">🖼 Ảnh bài viết</option>
                  </select>

                  <select
                    value={settings.outroStyle}
                    onChange={(e) => {
                      const val = e.target.value as OutroStyle;
                      setSettings({ ...settings, outroStyle: val, enableTvStaticOutro: val === 'tv_static' });
                    }}
                    className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-xs text-white"
                    aria-label="Kiểu kết thúc"
                  >
                    <option value="punch_out">🎬 Kết Punch-Out</option>
                    <option value="tv_static">📺 Nhiễu sóng TV</option>
                    <option value="none">✨ Kết mượt</option>
                  </select>
                </div>

                <label className="flex items-center justify-between gap-2 bg-studio-bg border border-studio-border rounded-lg px-2.5 py-1.5">
                  <span className="text-[11px] text-gray-300 font-semibold">
                    Tốc độ đọc: <b className="text-amber-300">{settings.ttsConfig.postSpeed.toFixed(2)}x</b>
                  </span>
                  <input
                    type="range"
                    min={0.85}
                    max={1.35}
                    step={0.01}
                    value={settings.ttsConfig.postSpeed}
                    onChange={(e) => updateTtsCfg({ postSpeed: Number(e.target.value) })}
                    className="w-28 accent-amber-400"
                  />
                </label>

                <button
                  type="button"
                  onClick={post ? handleRenderEdited : () => handleOneClickRender(false)}
                  disabled={!!isRenderingNow}
                  className="w-full inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs sm:text-sm font-extrabold py-2.5 px-4 rounded-xl shadow-lg transition disabled:opacity-50"
                >
                  {isRenderingNow ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  {isRenderingNow ? `Đang xuất (${job?.progress || 0}%)...` : `Xuất Video ${settings.aspectRatio}`}
                </button>
              </div>

              {/* Completed MP4 Download + Step 5 QA */}
              {job?.status === 'done' && job.videoUrl && (
                <div className="space-y-2 pt-2 border-t border-white/10">
                  {(job.audioQa || job.meta?.audioQa) && (
                    <div className="bg-emerald-500/12 border border-emerald-400/35 rounded-xl px-2.5 py-1.5 text-[10px] text-emerald-100 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-semibold">
                      <ShieldCheck className="w-3.5 h-3.5 text-emerald-300 shrink-0" />
                      <span>{(job.audioQa || job.meta?.audioQa).videoResolution || '1080×1920'}</span>
                      <span>•</span>
                      <span>Voice {(job.audioQa || job.meta?.audioQa).audioMeanDb ?? -16} dB</span>
                      <span>•</span>
                      <span>WM {(job.audioQa || job.meta?.audioQa).watermarkActive ? 'ON' : 'OFF'}</span>
                    </div>
                  )}
                  <a
                    href={job.videoUrl}
                    download={`threads_${settings.aspectRatio === '16:9' ? '16x9' : 'shorts'}_${job.jobId}.mp4`}
                    className="w-full inline-flex items-center justify-center gap-2 bg-indigo-500 hover:bg-indigo-400 text-white text-xs font-extrabold py-2 px-3 rounded-xl transition"
                  >
                    <Download className="w-4 h-4" />
                    Tải MP4 ({job.meta?.resolution || (settings.aspectRatio === '16:9' ? '1920×1080' : '1080×1920')})
                  </a>
                </div>
              )}

              {/* ONE Collapsed-by-Default "Tùy chỉnh nâng cao" Drawer */}
              <div className="border-t border-white/10 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAdvancedDrawer((v) => !v)}
                  className="w-full flex items-center justify-between text-xs font-bold text-gray-300 hover:text-white py-1"
                >
                  <span className="flex items-center gap-1.5">
                    <Sliders className="w-3.5 h-3.5 text-indigo-300" />
                    Tùy chỉnh nâng cao (Giọng · Watermark · Hiệu ứng)
                  </span>
                  {showAdvancedDrawer ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>

                {showAdvancedDrawer && (
                  <div className="mt-2.5 space-y-3 text-[11px] bg-studio-bg/85 border border-studio-border rounded-xl p-3">
                    {/* Quick Watermark Override Button */}
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-gray-300 flex items-center gap-1">
                        <Tag className="w-3.5 h-3.5 text-sky-400" />
                        Watermark: <b className="text-white">{watermark.enabled ? watermark.text || 'Bật' : 'Tắt'}</b>
                      </span>
                      <button
                        type="button"
                        onClick={() => setShowWatermarkModal(true)}
                        className="px-2 py-1 rounded bg-sky-500/20 border border-sky-400/40 text-sky-200 font-bold text-[10px]"
                      >
                        Chỉnh nhanh
                      </button>
                    </div>

                    {/* Display & Audio Selectors */}
                    <div className="grid grid-cols-2 gap-2">
                      <label className="space-y-0.5">
                        <span className="text-gray-400 text-[10px] flex items-center gap-1"><Palette className="w-3 h-3" /> Thẻ Chủ Thớt</span>
                        <select
                          value={settings.opCardSize}
                          onChange={(e) => setSettings({ ...settings, opCardSize: e.target.value as OpCardSize })}
                          className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                        >
                          <option value="large">Lớn</option>
                          <option value="compact">Gọn</option>
                          <option value="hidden">Ẩn</option>
                        </select>
                      </label>

                      <label className="space-y-0.5">
                        <span className="text-gray-400 text-[10px] flex items-center gap-1"><Music className="w-3 h-3" /> Nhạc nền</span>
                        <select
                          value={settings.bgmId}
                          onChange={(e) => setSettings({ ...settings, bgmId: e.target.value })}
                          className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                        >
                          <option value="none">Không nhạc</option>
                          {(assets?.bgmList || [{ id: 'warm_lofi', name: 'Warm Lo-Fi' }]).map((b) => (
                            <option key={b.id} value={b.id}>{b.name}</option>
                          ))}
                        </select>
                      </label>

                      <label className="space-y-0.5">
                        <span className="text-gray-400 text-[10px]">Chuyển thẻ</span>
                        <select
                          value={settings.transitionStyle}
                          onChange={(e) => setSettings({ ...settings, transitionStyle: e.target.value as TransitionStyle })}
                          className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                        >
                          <option value="clean_pop">Pop-in êm</option>
                          <option value="cut">Cắt thẳng</option>
                          <option value="tv_glitch_flash">TV Glitch</option>
                        </select>
                      </label>

                      <label className="space-y-0.5">
                        <span className="text-gray-400 text-[10px] flex items-center gap-1"><Tv className="w-3 h-3" /> Mờ nền</span>
                        <select
                          value={settings.backgroundBlur}
                          onChange={(e) => setSettings({ ...settings, backgroundBlur: e.target.value as BackgroundBlurLevel })}
                          className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                        >
                          <option value="none">Rõ nét</option>
                          <option value="light">Mờ nhẹ</option>
                          <option value="medium">Mờ vừa</option>
                        </select>
                      </label>
                    </div>

                    <label className="flex items-center justify-between gap-2">
                      <span className="text-gray-300">Số cmt tối đa: <b>{settings.maxComments}</b></span>
                      <input
                        type="range"
                        min={2}
                        max={10}
                        value={settings.maxComments}
                        onChange={(e) => setSettings({ ...settings, maxComments: Number(e.target.value) })}
                        className="w-28 accent-indigo-500"
                      />
                    </label>

                    {/* Compact Checkboxes */}
                    <div className="grid grid-cols-2 gap-1.5 pt-1 border-t border-white/10">
                      <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                        <input type="checkbox" checked={settings.showSticker} onChange={(e) => setSettings({ ...settings, showSticker: e.target.checked })} className="accent-fuchsia-500" />
                        Sticker Lắc
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                        <input type="checkbox" checked={settings.showSubtitles} onChange={(e) => setSettings({ ...settings, showSubtitles: e.target.checked })} className="accent-indigo-500" />
                        <Subtitles className="w-3 h-3 text-amber-300" /> Karaoke
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-emerald-200 cursor-pointer">
                        <input type="checkbox" checked={settings.hideThreadId} onChange={(e) => setSettings({ ...settings, hideThreadId: e.target.checked })} className="accent-emerald-500" />
                        <EyeOff className="w-3 h-3" /> Ẩn @ID
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-amber-200 cursor-pointer">
                        <input type="checkbox" checked={Boolean(settings.preferAdamOp)} onChange={(e) => setSettings({ ...settings, preferAdamOp: e.target.checked })} className="accent-amber-500" />
                        🔥 Adam OP
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                        <input type="checkbox" checked={settings.enableReactionPunchlines} onChange={(e) => setSettings({ ...settings, enableReactionPunchlines: e.target.checked })} className="accent-rose-500" />
                        Meme &amp; SFX
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={settings.showTopicHookIntro}
                          onChange={(e) => setSettings({ ...settings, showTopicHookIntro: e.target.checked, enableTopicHook: e.target.checked })}
                          className="accent-amber-400"
                        />
                        Bảng Topic đầu
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-gray-300 cursor-pointer">
                        <input type="checkbox" checked={settings.ttsConfig.smartTrimSilence} onChange={(e) => updateTtsCfg({ smartTrimSilence: e.target.checked })} className="accent-emerald-500" />
                        Cắt lặng thừa
                      </label>
                      <label className="inline-flex items-center gap-1.5 text-gray-300 cursor-pointer">
                        <input type="checkbox" checked={settings.ttsConfig.autoProsodyTags} onChange={(e) => updateTtsCfg({ autoProsodyTags: e.target.checked })} className="accent-fuchsia-500" />
                        Tự gắn [tag]
                      </label>
                    </div>

                    {/* TTS Provider & ElevenLabs v3 Config */}
                    <div className="space-y-2 pt-2 border-t border-white/10">
                      <div className="grid grid-cols-2 gap-1 bg-studio-surface p-0.5 rounded-lg border border-studio-border">
                        <button
                          type="button"
                          onClick={() => updateTtsCfg({ provider: 'edge_tts_expressive' })}
                          className={`py-1 rounded text-[10px] font-bold ${
                            settings.ttsConfig.provider === 'edge_tts_expressive' ? 'bg-indigo-500 text-white' : 'text-gray-400'
                          }`}
                        >
                          Edge-TTS (Free)
                        </button>
                        <button
                          type="button"
                          onClick={() => updateTtsCfg({ provider: 'elevenlabs_v3' })}
                          className={`py-1 rounded text-[10px] font-bold ${
                            settings.ttsConfig.provider === 'elevenlabs_v3' ? 'bg-fuchsia-500 text-white' : 'text-gray-400'
                          }`}
                        >
                          ElevenLabs v3
                        </button>
                      </div>

                      {settings.ttsConfig.provider === 'elevenlabs_v3' && (
                        <div className="space-y-2">
                          <label className="block space-y-0.5">
                            <span className="text-[10px] text-gray-400 flex items-center gap-1"><KeyRound className="w-3 h-3" /> API Key</span>
                            <input
                              type="password"
                              value={settings.ttsConfig.elevenApiKey || ''}
                              onChange={(e) => updateTtsCfg({ elevenApiKey: e.target.value })}
                              placeholder="sk_... / GenMax Key"
                              className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                            />
                          </label>
                          <input
                            type="text"
                            value={settings.ttsConfig.elevenBaseUrl}
                            onChange={(e) => updateTtsCfg({ elevenBaseUrl: e.target.value })}
                            placeholder="https://api.elevenlabs.io"
                            className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                          />
                          <div className="grid grid-cols-2 gap-1.5">
                            <select
                              value={settings.ttsConfig.stabilityMode}
                              onChange={(e) => updateTtsCfg({ stabilityMode: e.target.value as ElevenStabilityMode })}
                              className="bg-studio-surface border border-studio-border rounded px-1.5 py-1 text-white"
                            >
                              <option value="creative">Creative (0.0)</option>
                              <option value="natural">Natural (0.5)</option>
                              <option value="robust">Robust (1.0)</option>
                            </select>
                            <select
                              value={settings.ttsConfig.elevenModelId}
                              onChange={(e) => updateTtsCfg({ elevenModelId: e.target.value })}
                              className="bg-studio-surface border border-studio-border rounded px-1.5 py-1 text-white"
                            >
                              <option value="eleven_v3">eleven_v3</option>
                              <option value="eleven_multilingual_v2">multilingual_v2</option>
                            </select>
                          </div>
                          <button
                            type="button"
                            onClick={handleLoadElevenVoices}
                            disabled={loadingVoices}
                            className="w-full bg-indigo-500/20 border border-indigo-400/40 text-indigo-200 font-bold py-1.5 rounded-lg"
                          >
                            {loadingVoices ? 'Đang tải giọng...' : 'Tải danh sách giọng v3'}
                          </button>
                          <input
                            type="text"
                            value={(settings.ttsConfig.maleVoiceIds || []).join(', ') || settings.ttsConfig.maleVoiceId || ''}
                            onChange={(e) => {
                              const list = e.target.value.split(',').map((s) => s.trim()).filter(Boolean);
                              updateTtsCfg({ maleVoiceIds: list, maleVoiceId: list[0] || '' });
                            }}
                            placeholder="Voice ID Nam (phẩy cách)"
                            className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                          />
                          <input
                            type="text"
                            value={(settings.ttsConfig.femaleVoiceIds || []).join(', ') || settings.ttsConfig.femaleVoiceId || ''}
                            onChange={(e) => {
                              const list = e.target.value.split(',').map((s) => s.trim()).filter(Boolean);
                              updateTtsCfg({ femaleVoiceIds: list, femaleVoiceId: list[0] || '' });
                            }}
                            placeholder="Voice ID Nữ (phẩy cách)"
                            className="w-full bg-studio-surface border border-studio-border rounded px-2 py-1 text-white"
                          />
                          <label className="inline-flex items-center gap-1.5 text-gray-300 cursor-pointer">
                            <input type="checkbox" checked={settings.ttsConfig.autoElongateEmphasis} onChange={(e) => updateTtsCfg({ autoElongateEmphasis: e.target.checked })} className="accent-indigo-500" />
                            Kéo dài từ khóa (v3)
                          </label>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </aside>
        </section>
      </main>

      {/* Sticker Picker & Multi-Upload + Delete Modal */}
      {pickerContext && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setPickerContext(null)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white flex items-center gap-2">
                  <Sticker className="w-5 h-5 text-fuchsia-400" />
                  Kho Sticker Lắc Lắc Viền Trắng
                </h3>
                <p className="text-xs text-gray-400">
                  Hỗ trợ tải lên nhiều PNG/WebP/GIF cùng lúc hoặc xóa sticker không dùng
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPickerContext(null)}
                className="p-1.5 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="px-5 py-3 border-b border-studio-border flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => setPickerEmotionFilter('all')}
                className={`text-xs px-3 py-1 rounded-full font-semibold ${
                  pickerEmotionFilter === 'all' ? 'bg-indigo-500 text-white' : 'bg-studio-card text-gray-300'
                }`}
              >
                Tất cả
              </button>
              {(Object.keys(EMOTION_LABELS) as EmotionType[]).map((emo) => (
                <button
                  key={emo}
                  type="button"
                  onClick={() => {
                    setPickerEmotionFilter(emo);
                    setUploadEmotion(emo);
                  }}
                  className={`text-xs px-3 py-1 rounded-full font-semibold ${
                    pickerEmotionFilter === emo ? 'bg-indigo-500 text-white' : 'bg-studio-card text-gray-300'
                  }`}
                >
                  {EMOTION_LABELS[emo].label}
                </button>
              ))}
            </div>

            <div className="p-5 overflow-y-auto grid grid-cols-3 sm:grid-cols-4 gap-3 flex-1">
              {pickerStickers.map((st) => (
                <div
                  key={st.id}
                  onClick={() => {
                    if (pickerContext.itemId && post) {
                      const target = [post.op, ...post.comments].find((i) => i.id === pickerContext.itemId);
                      if (target) {
                        updateItemStickerSlot(target, pickerContext.slotIdx, {
                          stickerId: st.id,
                          stickerUrl: st.url,
                        });
                      }
                    }
                    setPickerContext(null);
                  }}
                  className="relative bg-studio-bg hover:bg-studio-card border border-studio-border hover:border-fuchsia-400 rounded-xl p-3 flex flex-col items-center gap-1.5 transition group cursor-pointer"
                >
                  <button
                    type="button"
                    onClick={(e) => handleDeleteSticker(st, e)}
                    className="absolute top-1.5 right-1.5 p-1 rounded-lg bg-black/50 text-gray-400 hover:text-rose-300 opacity-0 group-hover:opacity-100 transition"
                    title="Xóa sticker này"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                  <img
                    src={st.url}
                    alt={st.filename}
                    className="w-20 h-20 object-contain group-hover:animate-sticker-pendulum"
                  />
                  <span className="text-[10px] text-gray-400 truncate w-full text-center">
                    {EMOTION_LABELS[st.emotion]?.label || st.emotion}
                  </span>
                </div>
              ))}
            </div>

            <div className="px-5 py-4 bg-studio-bg/90 border-t border-studio-border flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={uploadEmotion}
                  onChange={(e) => setUploadEmotion(e.target.value as EmotionType)}
                  className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                >
                  {(Object.keys(EMOTION_LABELS) as EmotionType[]).map((emo) => (
                    <option key={emo} value={emo}>
                      Cảm xúc: {EMOTION_LABELS[emo].label}
                    </option>
                  ))}
                </select>
                <label className="inline-flex items-center gap-1.5 text-xs text-gray-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={uploadOutline}
                    onChange={(e) => setUploadOutline(e.target.checked)}
                    className="accent-fuchsia-500"
                  />
                  Viền trắng 8px + Bóng đổ
                </label>
              </div>

              <input
                ref={stickerUploadInputRef}
                type="file"
                multiple
                accept=".png,.webp,.gif,image/png,image/webp,image/gif"
                onChange={handleUploadStickersBatch}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => stickerUploadInputRef.current?.click()}
                disabled={isUploadingSticker}
                className="inline-flex items-center gap-2 bg-fuchsia-500 hover:bg-fuchsia-400 text-slate-950 text-xs font-extrabold px-4 py-2 rounded-xl transition disabled:opacity-50"
              >
                {isUploadingSticker ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                <Upload className="w-3.5 h-3.5" />
                + Thêm Sticker của bạn (Nhiều file)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Gameplay / Minecraft Background Manager Modal */}
      {showBgModal && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setShowBgModal(false)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-3xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white flex items-center gap-2">
                  <Gamepad2 className="w-5 h-5 text-emerald-400" />
                  Thư Viện Video Nền Gameplay / Minecraft
                </h3>
                <p className="text-xs text-gray-400">
                  Tự động random điểm bắt đầu &amp; cắt 9:16. Tải lên video Minecraft Parkour thật để dùng lại lâu dài.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowBgModal(false)}
                className="p-1.5 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="px-5 pt-3 pb-2 border-b border-studio-border flex items-center gap-2 bg-studio-bg/50">
              <button
                type="button"
                onClick={() => setBgModalTab('library')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                  bgModalTab === 'library'
                    ? 'bg-emerald-500 text-slate-950'
                    : 'bg-studio-card text-gray-300 hover:text-white'
                }`}
              >
                Kho nền trong máy ({(assets?.backgrounds || []).length})
              </button>
              <button
                type="button"
                onClick={() => setBgModalTab('youtube')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                  bgModalTab === 'youtube'
                    ? 'bg-rose-500 text-white'
                    : 'bg-studio-card text-gray-300 hover:text-white'
                }`}
              >
                <Search className="w-3.5 h-3.5" />
                Tìm YouTube Minecraft Parkour
              </button>
            </div>

            {bgModalTab === 'youtube' ? (
              <div className="p-5 overflow-y-auto flex-1 space-y-4">
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={ytQuery}
                    onChange={(e) => setYtQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') void handleSearchYoutubeBg();
                    }}
                    placeholder="Nhập từ khóa YouTube (VD: minecraft game parkour no copyright)"
                    className="flex-1 bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-xs text-white"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSearchYoutubeBg()}
                    disabled={searchingYt}
                    className="inline-flex items-center gap-1.5 bg-rose-500 hover:bg-rose-400 text-white text-xs font-bold px-4 py-2 rounded-xl transition disabled:opacity-50"
                  >
                    {searchingYt ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
                    Tìm YouTube
                  </button>
                </div>

                {ytResults.length === 0 ? (
                  <p className="text-xs text-gray-400 text-center py-8">
                    Bấm <strong>Tìm YouTube</strong> để lấy danh sách clip Minecraft game parkour tải thẳng vào kho nền.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {ytResults.map((yt) => (
                      <div
                        key={yt.videoId}
                        className="rounded-xl border border-studio-border bg-studio-bg overflow-hidden flex flex-col"
                      >
                        <div className="aspect-video bg-black relative overflow-hidden">
                          {yt.thumbnailUrl ? (
                            <img src={yt.thumbnailUrl} alt={yt.title} className="w-full h-full object-cover" />
                          ) : null}
                          <span className="absolute bottom-1.5 right-1.5 bg-black/80 text-white text-[10px] font-bold px-1.5 py-0.5 rounded">
                            {Math.floor((yt.durationSec || 0) / 60)}:{String(Math.floor((yt.durationSec || 0) % 60)).padStart(2, '0')}
                          </span>
                        </div>
                        <div className="p-3 flex flex-col gap-2 flex-1 justify-between">
                          <div>
                            <p className="text-xs font-bold text-white line-clamp-2">{yt.title}</p>
                            <p className="text-[11px] text-gray-400 truncate mt-0.5">{yt.channel}</p>
                          </div>
                          <button
                            type="button"
                            onClick={() => void handleDownloadYoutubeBg(yt)}
                            disabled={downloadingYtId !== null}
                            className="w-full inline-flex items-center justify-center gap-1.5 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold px-3 py-1.5 rounded-lg transition disabled:opacity-50"
                          >
                            {downloadingYtId === yt.videoId ? (
                              <>
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                Đang tải về kho nền...
                              </>
                            ) : (
                              '⬇ Tải về làm nền'
                            )}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
            <>
            <div className="p-5 overflow-y-auto grid grid-cols-2 sm:grid-cols-3 gap-4 flex-1">
              {(assets?.backgrounds || []).map((bg) => {
                const isSelected = settings.backgroundAsset === bg.id;
                return (
                  <div
                    key={bg.id}
                    onClick={() => {
                      setSettings({ ...settings, backgroundType: 'video', backgroundAsset: bg.id });
                      setShowBgModal(false);
                    }}
                    className={`rounded-xl border overflow-hidden cursor-pointer transition group relative ${
                      isSelected
                        ? 'border-emerald-400 ring-2 ring-emerald-400/30 bg-studio-card'
                        : 'border-studio-border hover:border-white/30 bg-studio-bg'
                    }`}
                  >
                    <div className="aspect-[9/16] max-h-48 bg-black relative flex items-center justify-center overflow-hidden">
                      {bg.thumbnailUrl ? (
                        <img src={bg.thumbnailUrl} alt={bg.name} className="w-full h-full object-cover" />
                      ) : (
                        <Gamepad2 className="w-8 h-8 text-gray-600" />
                      )}
                      <span className="absolute top-2 left-2 text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-black/70 text-emerald-300 border border-emerald-400/30">
                        {bg.category}
                      </span>
                      {bg.durationSec > 0 && (
                        <span className="absolute bottom-2 right-2 text-[10px] font-mono px-1.5 py-0.5 rounded bg-black/75 text-white">
                          {bg.durationSec.toFixed(1)}s
                        </span>
                      )}
                      {bg.isCustom && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteBackground(bg.id);
                          }}
                          className="absolute top-2 right-2 p-1.5 rounded-lg bg-rose-500/80 hover:bg-rose-500 text-white opacity-0 group-hover:opacity-100 transition"
                          title="Xóa video nền"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                    <div className="p-2.5">
                      <p className="text-xs font-bold text-white truncate">{bg.name}</p>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="px-5 py-4 bg-studio-bg/90 border-t border-studio-border flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={bgUploadName}
                  onChange={(e) => setBgUploadName(e.target.value)}
                  placeholder="Tên hiển thị (VD: Minecraft Parkour Night)"
                  className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                />
                <select
                  value={bgUploadCat}
                  onChange={(e) => setBgUploadCat(e.target.value)}
                  className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="minecraft">Minecraft</option>
                  <option value="parkour">Parkour</option>
                  <option value="aesthetic">Aesthetic</option>
                  <option value="custom">Khác</option>
                </select>
              </div>

              <input
                ref={bgUploadInputRef}
                type="file"
                accept=".mp4,.mov,.webm,video/mp4,video/quicktime,video/webm"
                onChange={handleUploadBackground}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => bgUploadInputRef.current?.click()}
                disabled={isUploadingBg}
                className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold px-4 py-2 rounded-xl transition disabled:opacity-50"
              >
                {isUploadingBg ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
                + Tải lên video Minecraft / Gameplay của bạn
              </button>
            </div>
            </>
            )}
          </div>
        </div>
      )}

      {showReactionsModal && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setShowReactionsModal(false)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-4xl w-full max-h-[88vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white">
                  🎬 Kho Reaction Meme Cutaway & Sound Effects (SFX)
                </h3>
                <p className="text-xs text-gray-400">
                  Tải clip meme ngắn (.mp4/.webm/.gif/.png) chèn cuối comment và nghe thử / thêm SFX hài hước.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowReactionsModal(false)}
                className="p-1.5 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="px-5 py-3 border-b border-studio-border flex flex-wrap items-center gap-2 bg-studio-bg/50">
              <button
                type="button"
                onClick={() => setReactionsModalTab('local')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                  reactionsModalTab === 'local'
                    ? 'bg-amber-400 text-slate-950'
                    : 'bg-studio-card text-gray-300 hover:text-white'
                }`}
              >
                📦 Kho Meme &amp; SFX cục bộ ({(assets?.reactions || []).length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setReactionsModalTab('online');
                  if (onlineMemeResults.length === 0) {
                    void handleSearchOnlineMemes('', 'all', 'all');
                  }
                }}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                  reactionsModalTab === 'online'
                    ? 'bg-fuchsia-500 text-white'
                    : 'bg-studio-card text-gray-300 hover:text-white'
                }`}
              >
                🌐 Tìm &amp; Tải Meme Online (Tenor / GIPHY / Green Screen)
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-6 flex-1">
              {reactionsModalTab === 'online' ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={onlineMemeQuery}
                      onChange={(e) => setOnlineMemeQuery(e.target.value)}
                      placeholder="Tìm meme (VD: cat huh, pepe dance, sad hamster, side eye)..."
                      className="flex-1 min-w-[200px] bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-xs text-white"
                    />
                    <select
                      value={onlineMemeEmotion}
                      onChange={(e) => {
                        setOnlineMemeEmotion(e.target.value);
                        void handleSearchOnlineMemes(onlineMemeQuery, e.target.value, onlineMemeSource);
                      }}
                      className="bg-studio-card border border-studio-border rounded-xl px-2.5 py-2 text-xs text-white"
                    >
                      <option value="all">Tất cả 6 cảm xúc</option>
                      <option value="shock">😱 Shock</option>
                      <option value="laugh">😂 Laugh</option>
                      <option value="sarcastic">😏 Sarcastic</option>
                      <option value="sad">😢 Sad</option>
                      <option value="angry">😡 Angry</option>
                      <option value="thinking">🤔 Thinking</option>
                    </select>
                    <select
                      value={onlineMemeSource}
                      onChange={(e) =>
                        setOnlineMemeSource(e.target.value as 'all' | 'curated' | 'youtube_greenscreen')
                      }
                      className="bg-studio-card border border-studio-border rounded-xl px-2.5 py-2 text-xs text-white"
                    >
                      <option value="all">Tất cả (Catalog + Tenor/GIPHY)</option>
                      <option value="youtube_greenscreen">🟩 YouTube Green Screen (yt-dlp)</option>
                      <option value="curated">⭐ Curated 6-Emotion Pack</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => void handleSearchOnlineMemes()}
                      disabled={searchingOnlineMemes}
                      className="inline-flex items-center gap-1.5 bg-fuchsia-500 hover:bg-fuchsia-400 text-white text-xs font-extrabold px-4 py-2 rounded-xl disabled:opacity-50"
                    >
                      {searchingOnlineMemes ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                      Tìm kiếm
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    {onlineMemeResults.map((m) => (
                      <div
                        key={m.id}
                        className="rounded-xl border border-studio-border bg-studio-bg p-3 flex flex-col justify-between gap-2.5"
                      >
                        <div className="space-y-1.5">
                          {m.previewUrl && (
                            <div className="aspect-video bg-black/50 rounded-lg overflow-hidden flex items-center justify-center">
                              <img src={m.previewUrl} alt={m.title} className="w-full h-full object-contain" />
                            </div>
                          )}
                          <p className="text-xs font-bold text-white line-clamp-2">{m.title}</p>
                          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                            <span className="px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-200 font-semibold">
                              {m.emotion}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-white/10 text-gray-300">
                              {m.source}
                            </span>
                            {m.chromaKeyGreen && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-bold">
                                🟩 Auto Chroma Key
                              </span>
                            )}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleImportOnlineMeme(m)}
                          disabled={importingMemeId === m.id}
                          className="w-full inline-flex items-center justify-center gap-1.5 bg-emerald-400 hover:bg-emerald-300 text-slate-950 text-xs font-extrabold py-1.5 px-3 rounded-lg transition disabled:opacity-50"
                        >
                          {importingMemeId === m.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Download className="w-3.5 h-3.5" />
                          )}
                          {importingMemeId === m.id ? 'Đang tải & cắt 2.6s...' : 'Tải vào kho Meme'}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
              <>
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-bold text-amber-300">
                    1. Reaction Meme ({(assets?.reactions || []).length})
                  </h4>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={reactionUploadEmotion}
                      onChange={(e) => setReactionUploadEmotion(e.target.value as ReactionEmotionType)}
                      className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                    >
                      {(Object.entries(REACTION_EMOTION_LABELS) as [ReactionEmotionType, string][]).map(([k, label]) => (
                        <option key={k} value={k}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      value={reactionUploadName}
                      onChange={(e) => setReactionUploadName(e.target.value)}
                      placeholder="Tên meme (tùy chọn)"
                      className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                    />
                    <label className="inline-flex items-center gap-1 text-[11px] text-emerald-300 font-semibold cursor-pointer">
                      <input
                        type="checkbox"
                        checked={reactionUploadChromaGreen}
                        onChange={(e) => setReactionUploadChromaGreen(e.target.checked)}
                        className="accent-emerald-400"
                      />
                      🟩 Xóa phông xanh
                    </label>
                    <input
                      ref={reactionUploadInputRef}
                      type="file"
                      accept=".mp4,.webm,.gif,.png,.webp,video/mp4,video/webm,image/gif,image/png,image/webp"
                      onChange={handleUploadReaction}
                      className="hidden"
                    />
                    <button
                      type="button"
                      onClick={() => reactionUploadInputRef.current?.click()}
                      disabled={isUploadingReaction}
                      className="inline-flex items-center gap-1.5 bg-amber-400 hover:bg-amber-300 text-slate-950 text-xs font-extrabold px-3 py-1.5 rounded-lg transition disabled:opacity-50"
                    >
                      {isUploadingReaction ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
                      + Thêm Meme
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {(assets?.reactions || []).map((rc) => (
                    <div
                      key={rc.id}
                      className="rounded-xl border border-studio-border bg-studio-bg overflow-hidden relative group"
                    >
                      <div className="aspect-video bg-black flex items-center justify-center overflow-hidden relative">
                        {rc.thumbnailUrl || rc.url ? (
                          <img
                            src={rc.thumbnailUrl || rc.url}
                            alt={rc.name}
                            className="w-full h-full object-contain"
                          />
                        ) : null}
                        {rc.isCustom && (
                          <button
                            type="button"
                            onClick={() => void handleDeleteReaction(rc)}
                            className="absolute top-1.5 right-1.5 p-1 rounded-md bg-rose-500/85 hover:bg-rose-500 text-white opacity-0 group-hover:opacity-100 transition"
                            title="Xóa meme"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                      <div className="p-2">
                        <p className="text-[11px] font-bold text-white truncate">{rc.name}</p>
                        <p className="text-[10px] text-gray-400 truncate">
                          {REACTION_EMOTION_LABELS[rc.emotion] || rc.emotion}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-3 border-t border-studio-border pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-bold text-cyan-300">
                    2. Kho Sound Effects ({(assets?.sfxList || []).length})
                  </h4>
                  <div>
                    <input
                      ref={sfxUploadInputRef}
                      type="file"
                      accept=".wav,.mp3,.ogg,.m4a,audio/*"
                      onChange={handleUploadSfx}
                      className="hidden"
                    />
                    <button
                      type="button"
                      onClick={() => sfxUploadInputRef.current?.click()}
                      className="inline-flex items-center gap-1.5 bg-cyan-400 hover:bg-cyan-300 text-slate-950 text-xs font-extrabold px-3 py-1.5 rounded-lg transition"
                    >
                      <Upload className="w-3.5 h-3.5" />
                      + Tải SFX (.wav/.mp3)
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {(assets?.sfxList || []).map((sfx) => (
                    <button
                      key={sfx.id}
                      type="button"
                      onClick={() => playSfxSample(sfx.url)}
                      className="flex items-center justify-between gap-2 px-3 py-2 rounded-xl border border-studio-border bg-studio-bg hover:border-cyan-400/60 hover:bg-studio-card text-left transition"
                    >
                      <span className="text-xs text-gray-200 truncate">{sfx.name || sfx.filename}</span>
                      <span className="text-[11px] font-bold text-cyan-300 shrink-0">▶ Nghe</span>
                    </button>
                  ))}
                </div>
              </div>
              </>
              )}
            </div>
          </div>
        </div>
      )}
      {/* Quick Channel Watermark Edit Modal */}
      {showWatermarkModal && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setShowWatermarkModal(false)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-md w-full p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-studio-border pb-3">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Tag className="w-4 h-4 text-sky-400" />
                Chỉnh nhanh Watermark Kênh
              </h3>
              <button
                type="button"
                onClick={() => setShowWatermarkModal(false)}
                className="p-1 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <label className="inline-flex items-center gap-2 font-bold text-white cursor-pointer">
                <input
                  type="checkbox"
                  checked={watermark.enabled}
                  onChange={(e) => setWatermark({ ...watermark, enabled: e.target.checked })}
                  className="accent-sky-400"
                />
                Bật gắn Watermark lên video
              </label>

              <label className="space-y-1 block">
                <span className="text-gray-400 font-semibold">Nội dung Watermark</span>
                <input
                  type="text"
                  value={watermark.text}
                  onChange={(e) => setWatermark({ ...watermark, text: e.target.value })}
                  className="w-full bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-white font-semibold"
                />
              </label>

              <div className="grid grid-cols-2 gap-2">
                {(
                  [
                    { id: 'top_left', label: '↖ Trên-Trái' },
                    { id: 'top_right', label: '↗ Trên-Phải' },
                    { id: 'bottom_left', label: '↙ Dưới-Trái' },
                    { id: 'bottom_right', label: '↘ Dưới-Phải' },
                  ] as Array<{ id: WatermarkPosition; label: string }>
                ).map((pos) => (
                  <button
                    key={pos.id}
                    type="button"
                    onClick={() => setWatermark({ ...watermark, position: pos.id })}
                    className={`py-1.5 rounded-lg border font-bold ${
                      watermark.position === pos.id
                        ? 'bg-sky-500/25 border-sky-400 text-sky-100'
                        : 'bg-studio-bg border-studio-border text-gray-400'
                    }`}
                  >
                    {pos.label}
                  </button>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <label className="space-y-1">
                  <span className="text-gray-400">Kiểu hiển thị</span>
                  <select
                    value={watermark.style}
                    onChange={(e) => setWatermark({ ...watermark, style: e.target.value as WatermarkStyle })}
                    className="w-full bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-white"
                  >
                    <option value="clean_shadow">Chữ bóng mờ</option>
                    <option value="glass_pill">Thẻ kính mờ</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-gray-400">Độ mờ ({Math.round(watermark.opacity * 100)}%)</span>
                  <input
                    type="range"
                    min={0.3}
                    max={1.0}
                    step={0.02}
                    value={watermark.opacity}
                    onChange={(e) => setWatermark({ ...watermark, opacity: Number(e.target.value) })}
                    className="w-full accent-sky-400"
                  />
                </label>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-studio-border">
              <button
                type="button"
                onClick={() => setShowWatermarkModal(false)}
                className="px-3 py-1.5 rounded-xl bg-studio-card text-gray-300 text-xs font-bold"
              >
                Đóng (chỉ áp dụng video này)
              </button>
              <button
                type="button"
                onClick={() => void handleSaveWatermarkQuick()}
                disabled={savingWatermark}
                className="px-4 py-1.5 rounded-xl bg-sky-400 hover:bg-sky-300 text-slate-950 text-xs font-extrabold disabled:opacity-50"
              >
                {savingWatermark ? 'Đang lưu...' : 'Lưu mặc định cho kênh'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Personal Pronunciation / Slang Dictionary Modal */}
      {showDictModal && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setShowDictModal(false)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-xl w-full max-h-[82vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white flex items-center gap-2">
                  <BookOpen className="w-5 h-5 text-cyan-400" />
                  Từ điển viết tắt &amp; phát âm cá nhân
                </h3>
                <p className="text-xs text-gray-400">
                  Tự lưu trên trình duyệt và tự động áp dụng khi bấm ✨ Dịch viết tắt hoặc tạo TTS.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowDictModal(false)}
                className="p-1.5 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-4 overflow-y-auto flex-1">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={dictKeyInput}
                  onChange={(e) => setDictKeyInput(e.target.value)}
                  placeholder="Từ viết tắt (VD: hcmc)"
                  className="w-36 bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-xs text-white"
                />
                <input
                  type="text"
                  value={dictValInput}
                  onChange={(e) => setDictValInput(e.target.value)}
                  placeholder="Cách AI đọc chuẩn (VD: thành phố hồ chí minh)"
                  className="flex-1 bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => {
                    const k = dictKeyInput.trim().toLowerCase();
                    const v = dictValInput.trim();
                    if (!k || !v) return;
                    updateTtsCfg({
                      customPronunciationDict: {
                        ...(settings.ttsConfig.customPronunciationDict || {}),
                        [k]: v,
                      },
                    });
                    setDictKeyInput('');
                    setDictValInput('');
                  }}
                  className="bg-cyan-400 hover:bg-cyan-300 text-slate-950 font-extrabold text-xs px-3.5 py-2 rounded-xl"
                >
                  + Thêm
                </button>
              </div>

              <div className="space-y-2">
                {Object.entries(settings.ttsConfig.customPronunciationDict || {}).length === 0 ? (
                  <p className="text-xs text-gray-400 text-center py-6">
                    Chưa có từ cá nhân nào (hệ thống đã tích hợp sẵn hơn 60 từ viết tắt Threads như ko, đc, mn, ngta, wc, lp, trg, thg, d.a.o...).
                  </p>
                ) : (
                  Object.entries(settings.ttsConfig.customPronunciationDict || {}).map(([k, v]) => (
                    <div
                      key={k}
                      className="flex items-center justify-between gap-3 bg-studio-bg border border-studio-border rounded-xl px-3 py-2 text-xs"
                    >
                      <div>
                        <code className="text-amber-300 font-bold">{k}</code>
                        <span className="text-gray-500 mx-2">→</span>
                        <span className="text-white">{v}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          const next = { ...(settings.ttsConfig.customPronunciationDict || {}) };
                          delete next[k];
                          updateTtsCfg({ customPronunciationDict: next });
                        }}
                        className="text-rose-300 hover:text-white p-1"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
