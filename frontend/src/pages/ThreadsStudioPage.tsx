import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Header } from '../components/layout/Header';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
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
  Scissors,
  Search,
  Sliders,
  Smartphone,
  Sparkles,
  Sticker,
  Subtitles,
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
type AspectRatio = '16:9' | '9:16';
type TransitionStyle = 'tv_glitch_flash' | 'cut';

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

interface ReactionPunchlineSpec {
  enabled: boolean;
  assetId?: string | null;
  assetPath?: string | null;
  assetUrl?: string | null;
  type: 'video' | 'image';
  emotion: ReactionEmotionType;
  sfxId: string;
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
  source: 'playwright' | 'http' | 'manual' | 'mock';
  topicTitle?: string | null;
  op: ThreadsItem;
  comments: ThreadsItem[];
  warnings: string[];
}

interface RenderSettings {
  aspectRatio: AspectRatio;
  hideThreadId: boolean;
  enableTopicHook: boolean;
  enableTvStaticOutro: boolean;
  transitionStyle: TransitionStyle;
  enableReactionPunchlines: boolean;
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
  type: 'video' | 'image';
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
    return {
      aspectRatio: '16:9',
      hideThreadId: true,
      enableTopicHook: true,
      enableTvStaticOutro: true,
      transitionStyle: 'tv_glitch_flash',
      enableReactionPunchlines: true,
      theme: 'dark',
      backgroundType: 'youtube_minecraft',
      backgroundAsset: null,
      backgroundBlur: 'none',
      randomStartOffset: true,
      opCardSize: 'large',
      showSubtitles: true,
      showSticker: true,
      defaultWiggleStyle: 'wiggle_pendulum',
      bgmId: 'warm_lofi',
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
        postSpeed: 1.08,
        smartTrimSilence: true,
        autoProsodyTags: true,
        autoElongateEmphasis: false,
      },
    };
  });

  const [envHealth, setEnvHealth] = useState<EnvironmentHealth | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);

  const [assets, setAssets] = useState<AssetsInventory | null>(null);
  const [elevenVoices, setElevenVoices] = useState<ElevenVoiceInfo[]>([]);
  const [loadingVoices, setLoadingVoices] = useState(false);
  const [showTtsPanel, setShowTtsPanel] = useState(false);

  const [post, setPost] = useState<ThreadsPostData | null>(null);
  const [estimatedSec, setEstimatedSec] = useState<number>(0);
  const [selectedPreviewId, setSelectedPreviewId] = useState<string>('op');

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

  // Reaction Meme & 14+ SFX Modal
  const [showReactionsModal, setShowReactionsModal] = useState(false);
  const [reactionUploadEmotion, setReactionUploadEmotion] = useState<ReactionEmotionType>('laugh');
  const [reactionUploadName, setReactionUploadName] = useState('');
  const [isUploadingReaction, setIsUploadingReaction] = useState(false);
  const reactionUploadInputRef = useRef<HTMLInputElement | null>(null);
  const sfxUploadInputRef = useRef<HTMLInputElement | null>(null);

  // Interactive Drag & Drop Sticker Preview state
  const miniCanvasRef = useRef<HTMLDivElement | null>(null);
  const [draggingSlot, setDraggingSlot] = useState<{ itemId: string; slotIdx: number } | null>(null);

  const loadAssets = async () => {
    try {
      const resp = await fetch('/api/v1/threads/assets');
      if (resp.ok) {
        const data: AssetsInventory = await resp.json();
        setAssets(data);
        if (!settings.backgroundAsset && data.backgrounds.length > 0) {
          setSettings((prev) => ({ ...prev, backgroundAsset: data.backgrounds[0].id }));
        }
      }
    } catch {
      // Non-fatal
    }
  };

  useEffect(() => {
    loadAssets();
    fetch('/api/v1/threads/health')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setEnvHealth(d);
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
  }, [
    settings.ttsConfig.elevenApiKey,
    settings.ttsConfig.elevenBaseUrl,
    settings.ttsConfig.maleVoiceId,
    settings.ttsConfig.femaleVoiceId,
    settings.ttsConfig.maleVoiceIds,
    settings.ttsConfig.femaleVoiceIds,
  ]);

  // Poll active render job until terminal state
  useEffect(() => {
    if (!job || job.status === 'done' || job.status === 'error') {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const resp = await fetch(`/api/v1/threads/jobs/${job.jobId}`);
        if (resp.ok) {
          const next: JobStatus = await resp.json();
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
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Không thể tải danh sách giọng.');
      setElevenVoices(data);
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
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Không thể lấy dữ liệu bài viết Threads.');
      setPost(data.post);
      setEstimatedSec(data.estimatedDurationSec || 0);
      setSelectedPreviewId(data.post.op.id);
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
          settings,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Không thể khởi chạy job 1-Click.');
      setJob(data);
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
        body: JSON.stringify({ post, settings }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Không thể tạo video từ danh sách thẻ.');
      setJob(data);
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
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Nghe thử giọng thất bại.');
      updateItem(item.id, {
        previewAudioUrl: data.audioUrl,
        audioDurationMs: data.durationMs,
        waveformPeaks: data.waveformPeaks,
        wordTimings: data.wordTimings,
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
      const data: StickerAssetInfo[] = await resp.json();
      if (!resp.ok) throw new Error((data as any)?.detail || 'Upload sticker thất bại.');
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
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Upload video nền thất bại.');
      await loadAssets();
      setSettings((prev) => ({
        ...prev,
        backgroundType: 'video',
        backgroundAsset: data.id,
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
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Tìm kiếm YouTube thất bại.');
      setYtResults(Array.isArray(data) ? data : []);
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
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Tải video YouTube thất bại.');
      await loadAssets();
      setSettings((prev) => ({
        ...prev,
        backgroundType: 'youtube_minecraft',
        backgroundAsset: data.id,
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
      if (reactionUploadName.trim()) fd.append('name', reactionUploadName.trim());
      const resp = await fetch('/api/v1/threads/reactions/upload', { method: 'POST', body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Upload meme reaction thất bại.');
      setReactionUploadName('');
      await loadAssets();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi tải lên meme reaction.');
    } finally {
      setIsUploadingReaction(false);
      if (reactionUploadInputRef.current) reactionUploadInputRef.current.value = '';
    }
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

      <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-5 flex-1">
        {/* Dependency Health Warning Banner */}
        {envHealth && envHealth.missing.length > 0 && (
          <div className="bg-amber-500/12 border border-amber-400/40 rounded-2xl px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start gap-2.5 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <p className="font-bold">
                  Thiếu công cụ hệ thống: <code className="text-amber-300">{envHealth.missing.join(', ')}</code>
                </p>
                <p className="text-[11px] text-amber-200/80 mt-0.5 font-mono break-all">
                  {envHealth.installCommand}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard?.writeText(envHealth.installCommand);
                setCopiedCmd(true);
                window.setTimeout(() => setCopiedCmd(false), 1800);
              }}
              className="inline-flex items-center gap-1.5 bg-amber-400 text-slate-950 font-extrabold text-xs px-3 py-1.5 rounded-xl shrink-0 hover:bg-amber-300 transition"
            >
              {copiedCmd ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copiedCmd ? 'Đã copy lệnh!' : 'Copy 1 lệnh cài'}
            </button>
          </div>
        )}

        {/* Hero Input & Quick Controls */}
        <section className="bg-studio-surface border border-studio-border rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-fuchsia-300 bg-fuchsia-500/15 border border-fuchsia-500/30 px-3 py-1 rounded-full mb-2">
                <MessageSquare className="w-3.5 h-3.5" />
                Threads Reader Studio V3 • Viral 16:9 / 9:16 + Meme Cutaway + TV Static
              </div>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                Biến bài viết &amp; comment Threads thành Video Viral 16:9 &amp; 9:16
              </h1>
              <p className="text-sm text-gray-400 mt-1">
                Tự tìm Minecraft Parkour YouTube, mở đầu Topic Hook, chèn Meme Cutaway giảm nhạc -30dB, ẩn @ID sạch sẽ &amp; 8 Persona đa giọng.
              </p>
            </div>
            <div className="flex flex-wrap gap-2 shrink-0">
              <button
                type="button"
                onClick={() => handleFetchComments(true)}
                disabled={isFetching || !!isRenderingNow}
                className="inline-flex items-center gap-2 bg-amber-500/15 hover:bg-amber-500/25 border border-amber-400/40 text-amber-200 text-xs sm:text-sm font-bold px-3.5 py-2.5 rounded-xl transition disabled:opacity-50"
              >
                <Sparkles className="w-4 h-4" />
                Demo Mock
              </button>
              <button
                type="button"
                onClick={() => {
                  setPickerContext({ itemId: null, slotIdx: 0 });
                  setPickerEmotionFilter('all');
                }}
                className="inline-flex items-center gap-1.5 bg-fuchsia-500/15 hover:bg-fuchsia-500/25 border border-fuchsia-400/40 text-fuchsia-200 text-xs font-bold px-3 py-2.5 rounded-xl transition"
              >
                <Sticker className="w-4 h-4" />
                Sticker
              </button>
              <button
                type="button"
                onClick={() => setShowReactionsModal(true)}
                className="inline-flex items-center gap-1.5 bg-rose-500/15 hover:bg-rose-500/25 border border-rose-400/40 text-rose-200 text-xs font-bold px-3 py-2.5 rounded-xl transition"
              >
                <Flame className="w-4 h-4" />
                Meme &amp; 14+ SFX
              </button>
              <button
                type="button"
                onClick={() => setShowBgModal(true)}
                className="inline-flex items-center gap-1.5 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/40 text-emerald-200 text-xs font-bold px-3 py-2.5 rounded-xl transition"
              >
                <Youtube className="w-4 h-4" />
                Nền Minecraft ({assets?.backgrounds.length || 0})
              </button>
            </div>
          </div>

          {/* URL Bar + Primary Actions */}
          <div className="flex flex-col lg:flex-row gap-3">
            <div className="relative flex-1">
              <Link2 className="w-4 h-4 text-gray-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="Dán link bài viết Threads (https://www.threads.net/@.../post/... hoặc threads.com/share/...)"
                className="w-full bg-studio-bg border border-studio-border focus:border-studio-primary rounded-xl pl-10 pr-4 py-3 text-sm text-white placeholder-gray-500 outline-none transition"
              />
            </div>
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => handleOneClickRender(false)}
                disabled={isFetching || !!isRenderingNow}
                className="inline-flex items-center gap-2 bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 hover:brightness-110 text-white text-sm font-bold px-5 py-3 rounded-xl shadow-lg transition disabled:opacity-50"
              >
                <Zap className="w-4 h-4" />
                Tạo Video Ngay (1-Click)
              </button>
              <button
                type="button"
                onClick={() => handleFetchComments(false)}
                disabled={isFetching || !!isRenderingNow}
                className="inline-flex items-center gap-2 bg-studio-card hover:bg-studio-border border border-studio-border text-gray-100 text-sm font-semibold px-4 py-3 rounded-xl transition disabled:opacity-50"
              >
                {isFetching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4 text-indigo-400" />}
                Lấy Comment để duyệt trước
              </button>
              <button
                type="button"
                onClick={() => setShowManualFallback((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-gray-400 hover:text-gray-200 px-3 py-2 rounded-xl border border-studio-border/70 bg-studio-bg/50"
              >
                {showManualFallback ? 'Ẩn dán thủ công' : 'Dán nội dung thủ công'}
              </button>
            </div>
          </div>

          {showManualFallback && (
            <div className="bg-studio-bg/80 border border-studio-border rounded-xl p-4 space-y-2">
              <p className="text-xs text-gray-300 font-medium">
                Nếu bài viết riêng tư, dán theo dạng <code className="text-amber-300">@ten_user: Nội dung</code> (dòng 1 là OP) hoặc JSON:
              </p>
              <textarea
                rows={3}
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
                placeholder={'@minh.saigon: Lương 15 triệu ở Sài Gòn sao tháng nào cũng hết tiền từ ngày 20 vậy mn?\n@tuananh: Sáng cà phê 55k tối trà sữa 90k là bay màu rồi b ơi 😂'}
                className="w-full bg-studio-surface border border-studio-border rounded-xl p-3 text-xs text-gray-100 placeholder-gray-500 outline-none"
              />
            </div>
          )}

          {/* Quick Studio Controls V3 */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 pt-2 border-t border-studio-border/70">
            <div className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold block">
                Khung hình
              </span>
              <div className="grid grid-cols-2 bg-studio-card border border-studio-border rounded-lg p-0.5 gap-0.5">
                <button
                  type="button"
                  onClick={() => setSettings({ ...settings, aspectRatio: '16:9' })}
                  className={`py-1.5 px-1.5 rounded-md text-[11px] font-bold flex items-center justify-center gap-1 transition ${
                    settings.aspectRatio === '16:9'
                      ? 'bg-indigo-500 text-white'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  <Monitor className="w-3 h-3" /> 16:9
                </button>
                <button
                  type="button"
                  onClick={() => setSettings({ ...settings, aspectRatio: '9:16' })}
                  className={`py-1.5 px-1.5 rounded-md text-[11px] font-bold flex items-center justify-center gap-1 transition ${
                    settings.aspectRatio === '9:16'
                      ? 'bg-fuchsia-500 text-white'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  <Smartphone className="w-3 h-3" /> 9:16
                </button>
              </div>
            </div>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <Palette className="w-3 h-3" /> Giao diện Thẻ
              </span>
              <select
                value={settings.theme}
                onChange={(e) => setSettings({ ...settings, theme: e.target.value as ThemeMode })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
              >
                <option value="dark">Threads Tối (#121212)</option>
                <option value="light">Threads Sáng (Light)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold block">
                Thẻ Chủ Thớt Ghim
              </span>
              <select
                value={settings.opCardSize}
                onChange={(e) => setSettings({ ...settings, opCardSize: e.target.value as OpCardSize })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
              >
                <option value="large">Lớn (Đọc đủ nội dung)</option>
                <option value="compact">Gọn (1 dòng)</option>
                <option value="hidden">Ẩn khi đọc cmt</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <ImageIcon className="w-3 h-3" /> Kiểu Nền Video
              </span>
              <select
                value={settings.backgroundType}
                onChange={(e) => setSettings({ ...settings, backgroundType: e.target.value as BackgroundType })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
              >
                <option value="youtube_minecraft">Minecraft Parkour (Auto)</option>
                <option value="video">Video Đã Tải (Kho)</option>
                <option value="gradient">Gradient Động Đẹp</option>
                <option value="post_media">Ảnh Bài Viết (Blur)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <Music className="w-3 h-3" /> Nhạc Nền (-22dB)
              </span>
              <select
                value={settings.bgmId}
                onChange={(e) => setSettings({ ...settings, bgmId: e.target.value })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
              >
                <option value="none">Không nhạc nền</option>
                {(assets?.bgmList || [
                  { id: 'warm_lofi', name: 'Warm Lo-Fi Rhodes' },
                  { id: 'upbeat_chill', name: 'Upbeat Pluck' },
                  { id: 'night_story', name: 'Night Story' },
                ]).map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold block">
                Số Comment ({settings.maxComments})
              </span>
              <input
                type="range"
                min={2}
                max={10}
                value={settings.maxComments}
                onChange={(e) => setSettings({ ...settings, maxComments: Number(e.target.value) })}
                className="w-full accent-indigo-500 mt-2"
              />
            </label>

            <div className="flex flex-col justify-center gap-1.5">
              <label className="inline-flex items-center gap-2 text-xs text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.showSticker}
                  onChange={(e) => setSettings({ ...settings, showSticker: e.target.checked })}
                  className="accent-fuchsia-500 rounded"
                />
                <Sticker className="w-3.5 h-3.5 text-fuchsia-400" /> Bật Sticker Lắc
              </label>
              <label className="inline-flex items-center gap-2 text-xs text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.showSubtitles}
                  onChange={(e) => setSettings({ ...settings, showSubtitles: e.target.checked })}
                  className="accent-indigo-500 rounded"
                />
                <Subtitles className="w-3.5 h-3.5 text-amber-300" /> Phụ đề Karaoke
              </label>
            </div>

            <div className="flex flex-col justify-center">
              <button
                type="button"
                onClick={() => setShowTtsPanel((v) => !v)}
                className={`w-full py-2 px-2.5 rounded-xl border text-xs font-bold flex items-center justify-center gap-1.5 transition ${
                  showTtsPanel || settings.ttsConfig.provider === 'elevenlabs_v3'
                    ? 'bg-indigo-500/20 border-indigo-400/50 text-indigo-200'
                    : 'bg-studio-card border-studio-border text-gray-200 hover:border-white/25'
                }`}
              >
                <Sliders className="w-3.5 h-3.5" />
                {settings.ttsConfig.provider === 'elevenlabs_v3' ? 'Eleven v3' : 'Giọng & Hậu kỳ'}
              </button>
            </div>
          </div>

          {/* V3 Format & Privacy Bar (Hide @ID + Topic Hook + Meme Cutaway + TV Static Outro) */}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-2 border-t border-studio-border/50 text-xs">
            <label className="inline-flex items-center gap-2 text-emerald-200 font-semibold cursor-pointer">
              <input
                type="checkbox"
                checked={settings.hideThreadId}
                onChange={(e) => setSettings({ ...settings, hideThreadId: e.target.checked })}
                className="accent-emerald-500"
              />
              <EyeOff className="w-3.5 h-3.5 text-emerald-400" />
              Ẩn @ID Threads (Chỉ hiện Avatar &amp; Tên)
            </label>
            <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
              <input
                type="checkbox"
                checked={settings.enableTopicHook}
                onChange={(e) => setSettings({ ...settings, enableTopicHook: e.target.checked })}
                className="accent-amber-400"
              />
              Mở đầu Topic Hook (0.9s)
            </label>
            <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
              <input
                type="checkbox"
                checked={settings.enableReactionPunchlines}
                onChange={(e) => setSettings({ ...settings, enableReactionPunchlines: e.target.checked })}
                className="accent-rose-500"
              />
              Reaction Meme + Duck nhạc -30dB
            </label>
            <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
              <input
                type="checkbox"
                checked={settings.enableTvStaticOutro}
                onChange={(e) => setSettings({ ...settings, enableTvStaticOutro: e.target.checked })}
                className="accent-sky-400"
              />
              <Tv className="w-3.5 h-3.5 text-sky-300" /> TV Static Outro (0.85s)
            </label>
            <label className="inline-flex items-center gap-1.5 text-gray-300">
              <span>Chuyển cảnh:</span>
              <select
                value={settings.transitionStyle}
                onChange={(e) => setSettings({ ...settings, transitionStyle: e.target.value as TransitionStyle })}
                className="bg-studio-card border border-studio-border rounded-lg px-2 py-1 text-xs text-white"
              >
                <option value="tv_glitch_flash">TV Glitch Flash (160ms)</option>
                <option value="cut">Cắt thẳng mượt</option>
              </select>
            </label>
            <label className="inline-flex items-center gap-1.5 text-gray-300">
              <span>Mờ nền:</span>
              <select
                value={settings.backgroundBlur}
                onChange={(e) => setSettings({ ...settings, backgroundBlur: e.target.value as BackgroundBlurLevel })}
                className="bg-studio-card border border-studio-border rounded-lg px-2 py-1 text-xs text-white"
              >
                <option value="none">Rõ nét</option>
                <option value="light">Mờ nhẹ</option>
                <option value="medium">Mờ vừa</option>
              </select>
            </label>
          </div>

          {/* Dual-Engine TTS & CapCut Audio Post-Processing Settings Bar */}
          {(showTtsPanel || settings.ttsConfig.provider === 'elevenlabs_v3') && (
            <div className="bg-studio-bg/85 border border-indigo-500/30 rounded-2xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-extrabold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
                    <Volume2 className="w-4 h-4" /> Engine Giọng AI &amp; Hậu Kỳ CapCut
                  </span>
                  <div className="inline-flex bg-studio-surface rounded-xl p-1 border border-studio-border">
                    <button
                      type="button"
                      onClick={() => updateTtsCfg({ provider: 'edge_tts_expressive' })}
                      className={`text-xs font-bold px-3 py-1 rounded-lg transition ${
                        settings.ttsConfig.provider === 'edge_tts_expressive'
                          ? 'bg-indigo-500 text-white'
                          : 'text-gray-400 hover:text-white'
                      }`}
                    >
                      Edge-TTS Expressive (Miễn phí)
                    </button>
                    <button
                      type="button"
                      onClick={() => updateTtsCfg({ provider: 'elevenlabs_v3' })}
                      className={`text-xs font-bold px-3 py-1 rounded-lg transition ${
                        settings.ttsConfig.provider === 'elevenlabs_v3'
                          ? 'bg-fuchsia-500 text-white'
                          : 'text-gray-400 hover:text-white'
                      }`}
                    >
                      ElevenLabs v3 / Custom Proxy
                    </button>
                  </div>
                </div>

                {/* CapCut Speed + Trim + Auto Tags */}
                <div className="flex flex-wrap items-center gap-4 text-xs">
                  <label className="flex items-center gap-2">
                    <span className="text-gray-300 font-semibold">
                      Tốc độ hậu kỳ: <b className="text-amber-300">{settings.ttsConfig.postSpeed.toFixed(2)}x</b>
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
                  <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.ttsConfig.smartTrimSilence}
                      onChange={(e) => updateTtsCfg({ smartTrimSilence: e.target.checked })}
                      className="accent-emerald-500"
                    />
                    Tự cắt lặng thừa
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.ttsConfig.autoProsodyTags}
                      onChange={(e) => updateTtsCfg({ autoProsodyTags: e.target.checked })}
                      className="accent-fuchsia-500"
                    />
                    Tự gắn thẻ [tag]
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-gray-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.ttsConfig.autoElongateEmphasis}
                      onChange={(e) => updateTtsCfg({ autoElongateEmphasis: e.target.checked })}
                      className="accent-indigo-500"
                    />
                    Kéo dài từ khóa (v3)
                  </label>
                </div>
              </div>

              {settings.ttsConfig.provider === 'elevenlabs_v3' && (
                <div className="grid grid-cols-1 md:grid-cols-12 gap-3 pt-2 border-t border-white/10 items-end">
                  <label className="md:col-span-3 space-y-1">
                    <span className="text-[11px] text-gray-400 flex items-center gap-1">
                      <KeyRound className="w-3 h-3" /> API Key (lưu localStorage)
                    </span>
                    <input
                      type="password"
                      value={settings.ttsConfig.elevenApiKey || ''}
                      onChange={(e) => updateTtsCfg({ elevenApiKey: e.target.value })}
                      placeholder="sk_... hoặc GenMax Key"
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
                    />
                  </label>
                  <label className="md:col-span-3 space-y-1">
                    <span className="text-[11px] text-gray-400 block">Base URL (ElevenLabs hoặc Proxy)</span>
                    <input
                      type="text"
                      value={settings.ttsConfig.elevenBaseUrl}
                      onChange={(e) => updateTtsCfg({ elevenBaseUrl: e.target.value })}
                      placeholder="https://api.elevenlabs.io"
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
                    />
                  </label>
                  <div className="md:col-span-2">
                    <button
                      type="button"
                      onClick={handleLoadElevenVoices}
                      disabled={loadingVoices}
                      className="w-full bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/40 text-indigo-200 text-xs font-bold py-2 px-3 rounded-lg flex items-center justify-center gap-1.5"
                    >
                      {loadingVoices ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : 'Tải danh sách giọng'}
                    </button>
                  </div>
                  <label className="md:col-span-2 space-y-1">
                    <span className="text-[11px] text-gray-400 block">Stability (v3)</span>
                    <select
                      value={settings.ttsConfig.stabilityMode}
                      onChange={(e) => updateTtsCfg({ stabilityMode: e.target.value as ElevenStabilityMode })}
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
                    >
                      <option value="creative">Creative (0.0 • Cảm xúc nhất)</option>
                      <option value="natural">Natural (0.5 • Cân bằng)</option>
                      <option value="robust">Robust (1.0 • Ổn định)</option>
                    </select>
                  </label>
                  <label className="md:col-span-2 space-y-1">
                    <span className="text-[11px] text-gray-400 block">Model ID</span>
                    <select
                      value={settings.ttsConfig.elevenModelId}
                      onChange={(e) => updateTtsCfg({ elevenModelId: e.target.value })}
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2 py-2 text-xs text-white"
                    >
                      <option value="eleven_v3">eleven_v3</option>
                      <option value="eleven_multilingual_v2">eleven_multilingual_v2</option>
                    </select>
                  </label>

                  <label className="md:col-span-6 space-y-1">
                    <span className="text-[11px] text-gray-400 block">
                      Danh sách Voice ID Nam (cách nhau dấu phẩy để xoay vòng không lặp)
                    </span>
                    <input
                      type="text"
                      value={(settings.ttsConfig.maleVoiceIds || []).join(', ') || settings.ttsConfig.maleVoiceId || ''}
                      onChange={(e) => {
                        const list = e.target.value.split(',').map((s) => s.trim()).filter(Boolean);
                        updateTtsCfg({ maleVoiceIds: list, maleVoiceId: list[0] || '' });
                      }}
                      placeholder="VD: ErXwobaYiN019PkySvjV, TxGEqnHWrfWFTfGW9XjX"
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
                    />
                    {elevenVoices.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {elevenVoices.slice(0, 6).map((v) => (
                          <button
                            key={`m-${v.voiceId}`}
                            type="button"
                            onClick={() => {
                              const cur = settings.ttsConfig.maleVoiceIds || [];
                              const next = cur.includes(v.voiceId) ? cur : [...cur, v.voiceId];
                              updateTtsCfg({ maleVoiceIds: next, maleVoiceId: next[0] || v.voiceId });
                            }}
                            className="text-[10px] px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-400/30 text-indigo-200 hover:bg-indigo-500/30"
                          >
                            + {v.name}
                          </button>
                        ))}
                      </div>
                    )}
                  </label>
                  <label className="md:col-span-6 space-y-1">
                    <span className="text-[11px] text-gray-400 block">
                      Danh sách Voice ID Nữ (cách nhau dấu phẩy để xoay vòng không lặp)
                    </span>
                    <input
                      type="text"
                      value={(settings.ttsConfig.femaleVoiceIds || []).join(', ') || settings.ttsConfig.femaleVoiceId || ''}
                      onChange={(e) => {
                        const list = e.target.value.split(',').map((s) => s.trim()).filter(Boolean);
                        updateTtsCfg({ femaleVoiceIds: list, femaleVoiceId: list[0] || '' });
                      }}
                      placeholder="VD: 21m00Tcm4TlvDq8ikWAM, EXAVITQu4vr4xnSDxMaL"
                      className="w-full bg-studio-surface border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
                    />
                    {elevenVoices.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {elevenVoices.slice(0, 6).map((v) => (
                          <button
                            key={`f-${v.voiceId}`}
                            type="button"
                            onClick={() => {
                              const cur = settings.ttsConfig.femaleVoiceIds || [];
                              const next = cur.includes(v.voiceId) ? cur : [...cur, v.voiceId];
                              updateTtsCfg({ femaleVoiceIds: next, femaleVoiceId: next[0] || v.voiceId });
                            }}
                            className="text-[10px] px-2 py-0.5 rounded bg-fuchsia-500/15 border border-fuchsia-400/30 text-fuchsia-200 hover:bg-fuchsia-500/30"
                          >
                            + {v.name}
                          </button>
                        ))}
                      </div>
                    )}
                  </label>
                </div>
              )}
            </div>
          )}

          {errorMsg && (
            <div className="bg-red-500/15 border border-red-500/40 text-red-200 text-xs rounded-xl px-4 py-3">
              {errorMsg}
            </div>
          )}
        </section>

        {/* Main 2-Column Workspace */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: Cards Editor */}
          <div className={`${settings.aspectRatio === '16:9' ? 'lg:col-span-6' : 'lg:col-span-7'} space-y-4`}>
            <div className="flex items-center justify-between bg-studio-surface border border-studio-border rounded-2xl px-4 py-3">
              <div>
                <h2 className="text-sm font-bold text-white flex items-center gap-2">
                  <Film className="w-4 h-4 text-indigo-400" />
                  Kịch bản V3 ({allItems.filter((i) => i.enabled).length} thẻ • {settings.aspectRatio})
                </h2>
                <p className="text-xs text-gray-400">
                  {post
                    ? `Nguồn: ${post.source.toUpperCase()} • ${selectedBgObj ? `Nền: ${selectedBgObj.name}` : 'Minecraft / Gradient'} • ~${estimatedSec}s`
                    : 'Bấm "Lấy Comment để duyệt trước" hoặc "Demo Mock".'}
                </p>
              </div>
              {post && (
                <button
                  type="button"
                  onClick={handleRenderEdited}
                  disabled={!!isRenderingNow}
                  className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold px-4 py-2.5 rounded-xl shadow transition disabled:opacity-50"
                >
                  {isRenderingNow ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  Xuất Video {settings.aspectRatio}
                </button>
              )}
            </div>

            {post && settings.enableTopicHook && (
              <div className="bg-sky-950/35 border border-sky-400/35 rounded-2xl p-3.5 space-y-1.5">
                <label className="text-[11px] font-bold uppercase tracking-wider text-amber-300 block">
                  Tiêu đề Topic Hook (Hiện 0.9s mở đầu video)
                </label>
                <input
                  type="text"
                  value={post.topicTitle || ''}
                  onChange={(e) => setPost({ ...post, topicTitle: e.target.value })}
                  placeholder="Nhập tiêu đề giật tít cho thẻ Topic đầu video..."
                  className="w-full bg-studio-bg border border-studio-border focus:border-amber-400 rounded-xl px-3 py-2 text-xs text-white font-semibold outline-none"
                />
              </div>
            )}

            {!post ? (
              <div className="bg-studio-surface/60 border border-dashed border-studio-border rounded-2xl p-10 text-center space-y-3">
                <MessageSquare className="w-10 h-10 text-gray-500 mx-auto" />
                <p className="text-sm text-gray-300 font-medium">Chưa có bài viết Threads nào được nạp</p>
                <p className="text-xs text-gray-500 max-w-md mx-auto">
                  Dán link bài Threads (kể cả link rút gọn <code className="text-fuchsia-300">/share/...</code>) hoặc dùng Demo Mock để kiểm thử bộ lọc trùng lặp, 15 thẻ cảm xúc, nền Minecraft và Sticker vùng trống.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {allItems.map((item, idx) => {
                  const isOp = item.role === 'op';
                  const commentIdx = idx - 1;
                  const emoMeta = EMOTION_LABELS[item.emotion] || EMOTION_LABELS.neutral;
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

                  return (
                    <div
                      key={item.id}
                      onClick={() => setSelectedPreviewId(item.id)}
                      className={`rounded-2xl border p-4 transition cursor-pointer space-y-3 ${
                        selectedPreviewId === item.id
                          ? 'bg-studio-card border-indigo-500/70 shadow-lg'
                          : 'bg-studio-surface border-studio-border hover:border-studio-border/90'
                      } ${!item.enabled ? 'opacity-55' : ''}`}
                    >
                      {/* Top Bar with editable Display Name & @ID privacy indicator */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            type="checkbox"
                            checked={item.enabled}
                            onChange={(e) => updateItem(item.id, { enabled: e.target.checked })}
                            className="accent-emerald-500 w-4 h-4"
                          />
                          <span
                            className={`text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full ${
                              isOp
                                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                                : item.isAuthorReply
                                ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/40'
                                : 'bg-slate-700/60 text-gray-300'
                            }`}
                          >
                            {isOp ? 'Chủ Thớt (OP)' : item.isAuthorReply ? 'Tác giả Rep' : `Comment #${commentIdx + 1}`}
                          </span>
                          <input
                            type="text"
                            value={item.displayName}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) => updateItem(item.id, { displayName: e.target.value })}
                            placeholder="Tên hiển thị (sửa tự do)"
                            className="bg-studio-bg border border-studio-border focus:border-indigo-400 rounded-lg px-2 py-0.5 text-xs font-bold text-white w-36 sm:w-44 outline-none"
                          />
                          {settings.hideThreadId ? (
                            <span className="text-[10px] text-emerald-300 bg-emerald-500/15 border border-emerald-500/30 px-2 py-0.5 rounded-full">
                              Đã ẩn @ID
                            </span>
                          ) : (
                            <span className="text-xs text-gray-400">@{item.username}</span>
                          )}
                          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${emoMeta.badge}`}>
                            {emoMeta.label}
                          </span>
                        </div>

                        {!isOp && (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveComment(commentIdx, -1);
                              }}
                              disabled={commentIdx === 0}
                              className="p-1.5 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveComment(commentIdx, 1);
                              }}
                              disabled={commentIdx === post.comments.length - 1}
                              className="p-1.5 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        )}
                      </div>

                      {/* Display vs TTS Text + 15 Tag Chips */}
                      <div className="space-y-2">
                        <div className="bg-studio-bg/65 border border-studio-border/80 rounded-xl px-3 py-2 text-xs text-gray-200">
                          <span className="text-[10px] uppercase font-semibold text-gray-500 block mb-0.5">
                            Card Threads nguyên bản:
                          </span>
                          {item.displayText}
                        </div>

                        <div>
                          <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                            <label className="text-[10px] uppercase font-semibold text-indigo-300 flex items-center gap-1">
                              <Volume2 className="w-3 h-3" /> Lời đọc TTS + Thẻ Cảm Xúc [tag] (bấm chip để chèn):
                            </label>
                            {activeTagsInText.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {activeTagsInText.map((tg, ti) => (
                                  <span
                                    key={`${tg}-${ti}`}
                                    className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-fuchsia-500/20 border border-fuchsia-400/40 text-fuchsia-200"
                                  >
                                    [{tg}]
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>

                          {/* 15 Quick Tag Chips */}
                          <div
                            className="flex flex-wrap gap-1 mb-2"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {Object.entries(emotionTagsMap).map(([tagKey, vnLabel]) => (
                              <button
                                key={tagKey}
                                type="button"
                                onClick={() => insertAudioTagAtCursor(item, tagKey)}
                                className="text-[10px] bg-studio-bg hover:bg-indigo-500/25 border border-studio-border hover:border-indigo-400/50 text-gray-300 hover:text-white px-2 py-0.5 rounded-full transition"
                                title={`Chèn [${tagKey}] (${vnLabel}) vào vị trí con trỏ`}
                              >
                                <span className="text-fuchsia-300 font-mono">[{tagKey}]</span> {vnLabel}
                              </button>
                            ))}
                          </div>

                          <textarea
                            ref={(el) => {
                              textareaRefs.current[item.id] = el;
                            }}
                            rows={2}
                            value={item.ttsText}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) => updateItem(item.id, { ttsText: e.target.value })}
                            className="w-full bg-studio-bg border border-studio-border focus:border-indigo-500 rounded-xl px-3 py-2 text-xs text-white outline-none font-medium"
                          />
                        </div>
                      </div>

                      {/* Voice + Preview TTS + Trim/Cut Row */}
                      <div
                        className="bg-studio-bg/65 border border-studio-border/80 rounded-xl p-3 space-y-2.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex flex-wrap items-center gap-2">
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
                              className="flex-1 min-w-[180px] bg-studio-surface border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-white"
                            >
                              {elevenVoices.map((v) => (
                                <option key={v.voiceId} value={v.voiceId}>
                                  🎙 {v.name} (v3)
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
                              className="flex-1 min-w-[200px] bg-studio-surface border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-white"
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

                          <button
                            type="button"
                            onClick={() => handlePreviewItemTts(item)}
                            disabled={previewLoadingId === item.id}
                            className="inline-flex items-center gap-1.5 bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/40 text-indigo-200 text-[11px] font-bold px-3 py-1.5 rounded-lg transition disabled:opacity-50"
                          >
                            {previewLoadingId === item.id ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Scissors className="w-3.5 h-3.5" />
                            )}
                            Nghe thử &amp; Cắt lỗi
                          </button>

                          {item.audioDurationMs ? (
                            <span className="text-[11px] font-mono text-emerald-300">
                              {(item.audioDurationMs / 1000).toFixed(2)}s
                            </span>
                          ) : null}
                        </div>

                        {item.previewAudioUrl && (
                          <div className="space-y-2 pt-1 border-t border-white/10">
                            <audio key={item.previewAudioUrl} src={item.previewAudioUrl} controls className="w-full h-8" />
                            {item.waveformPeaks && item.waveformPeaks.length > 0 && (
                              <div className="h-8 flex items-end gap-[2px] bg-black/40 rounded-lg px-2 py-1">
                                {item.waveformPeaks.map((pk, pi) => (
                                  <div
                                    key={pi}
                                    className="flex-1 bg-indigo-400/80 rounded-t-sm"
                                    style={{ height: `${Math.max(12, Math.round(pk * 100))}%` }}
                                  />
                                ))}
                              </div>
                            )}

                            {/* Trim Head/Tail + Manual Cut Range */}
                            <div className="flex flex-wrap items-center gap-2 text-[11px]">
                              <label className="flex items-center gap-1 text-gray-300">
                                Trim đầu (ms):
                                <input
                                  type="number"
                                  min={0}
                                  step={50}
                                  value={item.trimStartMs || 0}
                                  onChange={(e) => updateItem(item.id, { trimStartMs: Math.max(0, Number(e.target.value)) })}
                                  className="w-16 bg-studio-surface border border-studio-border rounded px-1.5 py-0.5 text-white"
                                />
                              </label>
                              <label className="flex items-center gap-1 text-gray-300">
                                Trim cuối (ms):
                                <input
                                  type="number"
                                  min={0}
                                  step={50}
                                  value={item.trimEndMs || 0}
                                  onChange={(e) => updateItem(item.id, { trimEndMs: Math.max(0, Number(e.target.value)) })}
                                  className="w-16 bg-studio-surface border border-studio-border rounded px-1.5 py-0.5 text-white"
                                />
                              </label>
                              <div className="flex items-center gap-1 text-gray-300">
                                <span>Cắt khoảng:</span>
                                <input
                                  type="number"
                                  min={0}
                                  step={50}
                                  value={draft.startMs}
                                  onChange={(e) =>
                                    setCutDraft({ ...cutDraft, [item.id]: { ...draft, startMs: Number(e.target.value) } })
                                  }
                                  className="w-14 bg-studio-surface border border-studio-border rounded px-1 py-0.5 text-white"
                                />
                                <span>→</span>
                                <input
                                  type="number"
                                  min={0}
                                  step={50}
                                  value={draft.endMs}
                                  onChange={(e) =>
                                    setCutDraft({ ...cutDraft, [item.id]: { ...draft, endMs: Number(e.target.value) } })
                                  }
                                  className="w-14 bg-studio-surface border border-studio-border rounded px-1 py-0.5 text-white"
                                />
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (draft.endMs > draft.startMs) {
                                      updateItem(item.id, {
                                        cutRanges: [...(item.cutRanges || []), [draft.startMs, draft.endMs]],
                                      });
                                    }
                                  }}
                                  className="bg-rose-500/20 hover:bg-rose-500/35 border border-rose-400/40 text-rose-200 px-2 py-0.5 rounded font-bold"
                                >
                                  + Cắt đoạn
                                </button>
                              </div>
                            </div>

                            {item.cutRanges && item.cutRanges.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {item.cutRanges.map((rng, ri) => (
                                  <span
                                    key={ri}
                                    className="inline-flex items-center gap-1 text-[10px] bg-rose-500/15 border border-rose-400/35 text-rose-200 px-2 py-0.5 rounded-full"
                                  >
                                    Bỏ {rng[0]}–{rng[1]}ms
                                    <button
                                      type="button"
                                      onClick={() =>
                                        updateItem(item.id, {
                                          cutRanges: (item.cutRanges || []).filter((_, k) => k !== ri),
                                        })
                                      }
                                      className="hover:text-white font-bold"
                                    >
                                      ×
                                    </button>
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Multi-Sticker V2 Slots (Zone Preset, Scale, Flip, Free Placement) */}
                      <div className="space-y-2" onClick={(e) => e.stopPropagation()}>
                        <div className="flex items-center justify-between">
                          <span className="text-[11px] uppercase tracking-wider text-fuchsia-300 font-bold flex items-center gap-1">
                            <Sticker className="w-3.5 h-3.5" /> Sticker trên thẻ ({itemStickers.length}/2)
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
                              className="text-[11px] font-bold text-fuchsia-300 hover:text-fuchsia-200"
                            >
                              + Thêm Sticker #2
                            </button>
                          )}
                        </div>

                        {itemStickers.map((pl, sIdx) => (
                          <div
                            key={sIdx}
                            className="bg-studio-bg/80 border border-studio-border rounded-xl p-2.5 flex flex-wrap items-center gap-3"
                          >
                            <div className="w-14 h-14 rounded-xl bg-slate-900/90 border border-studio-border/60 flex items-center justify-center p-1 shrink-0">
                              {pl.stickerUrl ? (
                                <img
                                  src={pl.stickerUrl}
                                  alt="sticker"
                                  className={`w-full h-full object-contain ${WIGGLE_CLASS_MAP[pl.wiggleStyle]}`}
                                  style={{ transform: pl.flipX ? 'scaleX(-1)' : undefined }}
                                />
                              ) : (
                                <Sticker className="w-6 h-6 text-gray-500" />
                              )}
                            </div>

                            <div className="flex-1 grid grid-cols-1 sm:grid-cols-3 gap-2 min-w-[220px]">
                              <select
                                value={pl.zone}
                                onChange={(e) =>
                                  updateItemStickerSlot(item, sIdx, { zone: e.target.value as StickerZone })
                                }
                                className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-white"
                              >
                                {STICKER_ZONE_OPTIONS.map((z) => (
                                  <option key={z.id} value={z.id}>{z.label}</option>
                                ))}
                              </select>

                              <select
                                value={pl.wiggleStyle}
                                onChange={(e) =>
                                  updateItemStickerSlot(item, sIdx, { wiggleStyle: e.target.value as WiggleStyle })
                                }
                                className="bg-studio-surface border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-white"
                              >
                                {WIGGLE_LABELS.map((w) => (
                                  <option key={w.id} value={w.id}>✨ {w.label}</option>
                                ))}
                              </select>

                              <div className="flex items-center gap-2">
                                <span className="text-[10px] text-gray-400">Size {pl.scale.toFixed(1)}x</span>
                                <input
                                  type="range"
                                  min={0.6}
                                  max={1.8}
                                  step={0.1}
                                  value={pl.scale}
                                  onChange={(e) =>
                                    updateItemStickerSlot(item, sIdx, { scale: Number(e.target.value) })
                                  }
                                  className="w-16 accent-fuchsia-500"
                                />
                                <button
                                  type="button"
                                  onClick={() => updateItemStickerSlot(item, sIdx, { flipX: !pl.flipX })}
                                  className={`p-1 rounded border text-[10px] ${
                                    pl.flipX
                                      ? 'bg-fuchsia-500/25 border-fuchsia-400 text-fuchsia-200'
                                      : 'bg-studio-surface border-studio-border text-gray-300'
                                  }`}
                                  title="Lật ngang sticker"
                                >
                                  <FlipHorizontal className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>

                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setPickerContext({ itemId: item.id, slotIdx: sIdx });
                                  setPickerEmotionFilter(item.emotion);
                                  setUploadEmotion(item.emotion);
                                }}
                                className="bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/40 text-indigo-200 text-[11px] font-bold py-1.5 px-2.5 rounded-lg"
                              >
                                Đổi Sticker
                              </button>
                              {sIdx > 0 && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    updateItem(item.id, {
                                      stickers: itemStickers.filter((_, k) => k !== sIdx),
                                    })
                                  }
                                  className="p-1.5 rounded-lg bg-rose-500/15 border border-rose-400/30 text-rose-300 hover:text-white"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Interactive 9:16 Drag-and-Drop Mini Canvas Preview & Rendered MP4 */}
          <div className="lg:col-span-5 lg:sticky lg:top-20 space-y-4">
            <div className="bg-studio-surface border border-studio-border rounded-2xl p-4 sm:p-5 shadow-xl space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <Film className="w-4 h-4 text-fuchsia-400" />
                  Khung 9:16 &amp; Kéo thả vị trí Sticker
                </h3>
                {job?.status === 'done' ? (
                  <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-300 bg-emerald-500/15 border border-emerald-500/35 px-2.5 py-0.5 rounded-full">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {job.durationSec}s • 1080×1920
                  </span>
                ) : activePreviewItem && settings.showSticker ? (
                  <span className="text-[10px] text-fuchsia-300 flex items-center gap-1">
                    <Move className="w-3 h-3" /> Kéo sticker để đặt tự do
                  </span>
                ) : null}
              </div>

              {isRenderingNow && job && (
                <div className="bg-indigo-500/10 border border-indigo-500/35 rounded-xl p-3.5 space-y-2">
                  <div className="flex items-center justify-between text-xs font-semibold text-indigo-200">
                    <span className="flex items-center gap-2">
                      <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                      {job.message || 'Đang dựng video...'}
                    </span>
                    <span>{job.progress}%</span>
                  </div>
                  <div className="w-full h-2 bg-studio-bg rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 transition-all duration-300"
                      style={{ width: `${job.progress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* 9:16 Video Player or Interactive Drag/Drop Mini Canvas */}
              <div
                ref={miniCanvasRef}
                onPointerMove={handleMiniCanvasPointerMove}
                className="mx-auto w-full max-w-[360px] aspect-[9/16] rounded-2xl overflow-hidden border border-studio-border bg-studio-bg relative shadow-2xl select-none flex items-center justify-center"
              >
                {job?.status === 'done' && job.videoUrl ? (
                  <video
                    key={job.videoUrl}
                    src={job.videoUrl}
                    controls
                    autoPlay
                    loop
                    playsInline
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div
                    className={`w-full h-full p-4 flex flex-col justify-between relative ${
                      settings.theme === 'dark'
                        ? 'bg-gradient-to-br from-slate-900 via-indigo-950 to-purple-950'
                        : 'bg-gradient-to-br from-slate-200 via-indigo-100 to-purple-100'
                    }`}
                  >
                    {/* Preview Background Video Thumbnail hint */}
                    {settings.backgroundType === 'video' && selectedBgObj?.thumbnailUrl && (
                      <img
                        src={selectedBgObj.thumbnailUrl}
                        alt={selectedBgObj.name}
                        className="absolute inset-0 w-full h-full object-cover opacity-55 pointer-events-none"
                      />
                    )}
                    <div className="relative z-10 text-[10px] text-center opacity-70 font-medium pt-3">
                      Vùng an toàn Shorts/TikTok (1080×1920)
                    </div>

                    {activePreviewItem ? (
                      <div className="relative z-10 my-auto pr-2">
                        {activePreviewItem.role !== 'op' && post && settings.opCardSize !== 'hidden' && (
                          <div
                            className={`mb-2.5 rounded-2xl px-3.5 py-2.5 text-[11px] border backdrop-blur-md shadow-lg ${
                              settings.theme === 'dark'
                                ? 'bg-slate-900/90 border-amber-400/45 text-gray-200'
                                : 'bg-white/95 border-amber-500/50 text-slate-800'
                            }`}
                          >
                            <div className="flex items-center gap-1.5 mb-1">
                              <span className="text-[9px] font-extrabold px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300">
                                CHỦ THỚT
                              </span>
                              <span className="font-bold text-amber-300">@{post.op.username}</span>
                            </div>
                            <p className={settings.opCardSize === 'large' ? 'line-clamp-4 leading-snug' : 'truncate'}>
                              {post.op.displayText}
                            </p>
                          </div>
                        )}

                        <div
                          className={`rounded-2xl p-4 shadow-2xl border ${
                            settings.theme === 'dark'
                              ? 'bg-zinc-900/95 border-zinc-700 text-zinc-100'
                              : 'bg-white border-slate-200 text-slate-900'
                          }`}
                        >
                          <div className="flex items-center gap-2.5 mb-2">
                            <div className="w-8 h-8 rounded-full bg-gradient-to-br from-indigo-500 to-pink-500 text-white text-xs font-extrabold flex items-center justify-center shrink-0">
                              {(activePreviewItem.displayName || activePreviewItem.username).charAt(0).toUpperCase()}
                            </div>
                            <div className="min-w-0">
                              <p className="text-xs font-bold truncate">{activePreviewItem.displayName}</p>
                              <p className="text-[10px] opacity-60 truncate">
                                @{activePreviewItem.username} • {activePreviewItem.timeAgo}
                              </p>
                            </div>
                          </div>
                          <p className="text-xs leading-relaxed font-medium">{activePreviewItem.displayText}</p>
                          <div className="flex items-center gap-4 mt-3 text-[10px] opacity-65">
                            <span>♥ {activePreviewItem.likeCount}</span>
                            <span>💬 {activePreviewItem.replyCount}</span>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="relative z-10 text-center space-y-2 opacity-65 my-auto">
                        <Sticker className="w-12 h-12 mx-auto" />
                        <p className="text-xs font-medium px-6">
                          Xem trước thẻ Chủ thớt lớn, nền Minecraft &amp; kéo thả Sticker tự do tại đây
                        </p>
                      </div>
                    )}

                    {/* Interactive Draggable Wiggling Stickers Overlay */}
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
                            title="Kéo để di chuyển sticker"
                          >
                            <img
                              src={pl.stickerUrl}
                              alt="draggable sticker"
                              draggable={false}
                              className={`w-16 h-16 object-contain drop-shadow-xl ${WIGGLE_CLASS_MAP[pl.wiggleStyle]}`}
                            />
                          </div>
                        );
                      })}

                    {settings.showSubtitles && (
                      <div className="relative z-10 pb-5 flex justify-center">
                        <div className="bg-black/85 text-white text-xs font-extrabold px-3 py-1.5 rounded-xl border border-white/15">
                          Phụ đề <span className="text-yellow-300">Karaoke</span> đồng bộ
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {job?.status === 'done' && job.videoUrl && (
                <div className="flex gap-2.5 pt-1">
                  <a
                    href={job.videoUrl}
                    download={`threads_short_${job.jobId}.mp4`}
                    className="flex-1 inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-extrabold py-2.5 px-4 rounded-xl shadow-lg transition"
                  >
                    <Download className="w-4 h-4" />
                    Tải Video MP4 (1080×1920)
                  </a>
                </div>
              )}
            </div>
          </div>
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

            <div className="p-5 overflow-y-auto space-y-6 flex-1">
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
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
