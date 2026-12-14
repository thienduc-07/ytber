"""Pydantic schemas for Threads Reader Studio V4 (9:16 Shorts default & 16:9, Strict Scraper Pool, Kinetic Meme Cutaways, Adam Voice)."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

ADAM_ELEVEN_VOICE_ID = "pNInz6obpgDQGcFmaJgB"

EmotionType = Literal[
    "laugh",
    "shock",
    "angry",
    "sad",
    "love",
    "thinking",
    "sarcastic",
    "neutral",
]

ReactionEmotionType = Literal[
    "laugh",
    "shock",
    "disgust",
    "cry",
    "angry",
    "slap",
    "plot_twist",
]

WiggleStyle = Literal[
    "wiggle_pendulum",
    "bounce_hop",
    "shake_intense",
    "float_wobble",
]

AnchorCorner = Literal["top_right", "bottom_right", "bottom_left"]
ThemeMode = Literal["light", "dark"]
AspectRatio = Literal["16:9", "9:16"]
BackgroundType = Literal["youtube_minecraft", "video", "gradient", "post_media"]
OpCardSize = Literal["large", "compact", "hidden"]
BackgroundBlurLevel = Literal["none", "light", "medium"]
TransitionStyle = Literal["clean_pop", "cut", "tv_glitch_flash"]
OutroStyle = Literal["punch_out", "tv_static", "none"]
MemePlacement = Literal["below_card", "top_right_corner", "fullscreen_cutaway"]
MemePairMode = Literal["none", "single", "setup_payoff", "dual_corner"]
MemeZone = Literal["bottom_free", "top_right_free", "fullscreen_cutaway"]
AttachedMediaRevealMode = Literal["after_text", "with_text", "off"]
WatermarkPosition = Literal["top_left", "top_right", "bottom_left", "bottom_right"]
WatermarkStyle = Literal["clean_shadow", "glass_pill"]

StickerZone = Literal[
    "auto_free_space",
    "top_left_free",
    "top_right_free",
    "mid_left_free",
    "mid_right_free",
    "bottom_left_free",
    "bottom_right_free",
    "above_subtitles",
    "card_top_right",
    "card_bottom_right",
    "custom",
]

TTSProviderType = Literal["edge_tts_expressive", "elevenlabs_v3"]
ElevenStabilityMode = Literal["creative", "natural", "robust"]

MemeStyle = Literal["auto", "kinetic_slam", "zoom_shake", "comic_burst", "vhs_glitch"]

PersonaId = Literal[
    "adam_viral_free",
    "adam_eleven_viral",
    "female_storyteller",
    "female_energetic",
    "female_sarcastic",
    "female_high_drama",
    "female_viral_narrator",
    "male_chill",
    "male_hyper",
    "male_deep_uncle",
    "male_sarcastic",
    "male_drama_host",
]


class VoiceProfile(BaseModel):
    voiceId: str = "vi-VN-HoaiMyNeural"
    rate: str = "+5%"
    pitch: str = "+0Hz"
    label: str = "Hoài Mỹ · Kể chuyện (Nữ)"
    personaId: Optional[str] = "female_storyteller"
    eqPreset: str = "warm_story"
    pitchFactor: float = 1.0


class WordTiming(BaseModel):
    word: str
    startMs: int
    endMs: int


class StickerPlacement(BaseModel):
    stickerId: Optional[str] = None
    stickerPath: Optional[str] = None
    stickerUrl: Optional[str] = None
    wiggleStyle: WiggleStyle = "wiggle_pendulum"
    zone: StickerZone = "auto_free_space"
    xNorm: float = Field(default=0.78, ge=0.04, le=0.96)
    yNorm: float = Field(default=0.76, ge=0.08, le=0.92)
    scale: float = Field(default=1.0, ge=0.4, le=2.2)
    rotationBaseDeg: float = 0.0
    flipX: bool = False


class WatermarkConfig(BaseModel):
    enabled: bool = True
    text: str = "@tenkenhcuaban"
    position: WatermarkPosition = "bottom_right"
    opacity: float = Field(default=0.72, ge=0.15, le=1.0)
    fontSize: int = Field(default=30, ge=18, le=56)
    style: WatermarkStyle = "clean_shadow"


class AttachedMediaSpec(BaseModel):
    enabled: bool = False
    revealMode: AttachedMediaRevealMode = "after_text"
    displayDurationSec: float = Field(default=2.2, ge=0.8, le=5.0)
    sfxId: str = "pop_bright.wav"


class MemePairSpec(BaseModel):
    mode: MemePairMode = "none"
    presetId: Optional[str] = None
    primaryReactionId: Optional[str] = None
    secondaryReactionId: Optional[str] = None
    primaryZone: MemeZone = "bottom_free"
    secondaryZone: MemeZone = "top_right_free"
    sfxId: str = "auto"
    chromaKeyGreen: bool = False
    primaryAssetPath: Optional[str] = None
    secondaryAssetPath: Optional[str] = None
    primaryAssetUrl: Optional[str] = None
    secondaryAssetUrl: Optional[str] = None


class MemePairPresetInfo(BaseModel):
    id: str
    name: str
    mode: MemePairMode
    emotions: List[str] = Field(default_factory=list)
    description: str
    primaryHint: str
    secondaryHint: str
    primaryEmotion: ReactionEmotionType = "laugh"
    secondaryEmotion: ReactionEmotionType = "laugh"
    primaryZone: MemeZone = "bottom_free"
    secondaryZone: MemeZone = "top_right_free"
    defaultSfxId: str = "laugh_burst.wav"


class MemeCatalogItem(BaseModel):
    id: str
    title: str
    emotion: ReactionEmotionType
    source: Literal["curated", "tenor", "giphy", "youtube_greenscreen"] = "curated"
    previewUrl: Optional[str] = None
    downloadUrl: Optional[str] = None
    youtubeQuery: Optional[str] = None
    chromaKeyGreen: bool = False
    kind: Literal["video", "gif", "image"] = "gif"
    tags: List[str] = Field(default_factory=list)


class MemeImportOnlineRequest(BaseModel):
    url: Optional[str] = None
    youtubeQuery: Optional[str] = None
    catalogId: Optional[str] = None
    emotion: ReactionEmotionType = "laugh"
    name: Optional[str] = None
    chromaKeyGreen: bool = False
    clipDurationSec: float = Field(default=2.6, ge=1.0, le=4.0)


class AiDirectRequest(BaseModel):
    post: "ThreadsPostData"
    angle: Literal["auto", "dramatic", "comedy", "fast_punch"] = "auto"
    variationSeed: int = 0
    enableLlm: bool = False


class AiDirectPlanBeat(BaseModel):
    itemId: str
    role: str
    displayName: str
    emotion: EmotionType
    personaId: str
    punchlineReveal: bool = False
    stackedWithPrev: bool = False
    memePairMode: MemePairMode = "none"
    memePairPresetId: Optional[str] = None
    note: str = ""


class AiDirectPlanResponse(BaseModel):
    post: "ThreadsPostData"
    pacingProfile: Literal["micro_short", "viral_escalation"]
    pacingLabel: str
    summary: str
    estimatedDurationSec: float
    hookHeadline: str
    useHookHeadline: bool = False
    recommendedTransition: TransitionStyle = "clean_pop"
    recommendedOutro: OutroStyle = "punch_out"
    recommendedBgmId: str = "playful_arcade_bossa"
    recommendedPostSpeed: float = 1.18
    memeComboCount: int = 0
    beats: List[AiDirectPlanBeat] = Field(default_factory=list)


class ReactionPunchlineSpec(BaseModel):
    model_config = {"extra": "allow"}
    type: Optional[str] = None
    enabled: bool = False
    reactionId: str = "auto"
    durationSec: float = Field(default=1.6, ge=0.6, le=4.0)
    sfxId: str = "auto"
    memeStyle: MemeStyle = "auto"
    placement: MemePlacement = "below_card"
    chromaKeyGreen: bool = False
    assetPath: Optional[str] = None
    assetUrl: Optional[str] = None
    emotion: Optional[str] = None
    assetType: Optional[str] = None
    useAssetAudio: bool = True

    @property
    def assetId(self):
        return self.reactionId

    @assetId.setter
    def assetId(self, value):
        self.reactionId = value

class TTSEngineConfig(BaseModel):
    provider: TTSProviderType = "edge_tts_expressive"
    elevenApiKey: Optional[str] = None
    elevenBaseUrl: str = "https://api.elevenlabs.io"
    elevenModelId: str = "eleven_v3"
    stabilityMode: ElevenStabilityMode = "creative"
    maleVoiceId: Optional[str] = None
    femaleVoiceId: Optional[str] = None
    maleVoiceIds: List[str] = Field(default_factory=list)
    femaleVoiceIds: List[str] = Field(default_factory=list)
    postSpeed: float = Field(default=1.18, ge=0.80, le=1.40)
    smartTrimSilence: bool = True
    autoProsodyTags: bool = True
    autoElongateEmphasis: bool = False
    dramaticPacing: bool = True
    customPronunciationDict: Dict[str, str] = Field(default_factory=dict)


class ThreadsItem(BaseModel):
    id: str
    role: Literal["op", "comment", "reply"] = "comment"
    username: str
    displayName: str
    avatarUrl: Optional[str] = None
    avatarLocalPath: Optional[str] = None
    isVerified: bool = False
    timeAgo: str = "2h"
    displayText: str
    ttsText: str = ""
    likeCount: int = 0
    replyCount: int = 0
    mediaUrls: List[str] = Field(default_factory=list)
    localMediaPaths: List[str] = Field(default_factory=list)
    mediaPreviewUrls: List[str] = Field(default_factory=list)
    attachedMedia: AttachedMediaSpec = Field(default_factory=AttachedMediaSpec)
    isAuthorReply: bool = False
    parentCommentId: Optional[str] = None
    gender: Literal["male", "female", "neutral"] = "neutral"
    emotion: EmotionType = "neutral"
    wiggleStyle: WiggleStyle = "wiggle_pendulum"
    anchorCorner: AnchorCorner = "bottom_right"
    stickerId: Optional[str] = None
    stickerPath: Optional[str] = None
    stickerUrl: Optional[str] = None
    stickers: List[StickerPlacement] = Field(default_factory=list)
    reactionPunchline: Optional[ReactionPunchlineSpec] = Field(default_factory=ReactionPunchlineSpec)
    memePair: Optional[MemePairSpec] = None
    sfxTransitionId: Optional[str] = None
    topicTitle: Optional[str] = None
    punchlineReveal: bool = False
    stackedWithPrev: bool = False
    voiceProfile: VoiceProfile = Field(default_factory=VoiceProfile)
    enabled: bool = True
    audioDurationMs: Optional[int] = None
    wordTimings: List[WordTiming] = Field(default_factory=list)
    trimStartMs: int = Field(default=0, ge=0)
    trimEndMs: int = Field(default=0, ge=0)
    cutRanges: List[List[int]] = Field(default_factory=list)
    waveformPeaks: List[float] = Field(default_factory=list)
    previewAudioUrl: Optional[str] = None


class ThreadsPostData(BaseModel):
    url: str = ""
    resolvedUrl: Optional[str] = None
    topicTitle: Optional[str] = None
    source: Literal["playwright", "http", "manual", "mock"] = "mock"
    op: ThreadsItem
    comments: List[ThreadsItem] = Field(default_factory=list)
    commentPool: List[ThreadsItem] = Field(default_factory=list)
    strictCountNote: Optional[str] = None
    verifiedCommentCount: int = 0
    warnings: List[str] = Field(default_factory=list)


class RenderSettings(BaseModel):
    aspectRatio: AspectRatio = "9:16"
    theme: ThemeMode = "light"
    backgroundType: BackgroundType = "youtube_minecraft"
    backgroundAsset: Optional[str] = None
    backgroundBlur: BackgroundBlurLevel = "none"
    randomStartOffset: bool = True
    opCardSize: OpCardSize = "large"
    hideThreadId: bool = True
    showTopicHookIntro: bool = False
    enableTopicHook: bool = False
    outroStyle: OutroStyle = "punch_out"
    enableTvStaticOutro: bool = False
    transitionStyle: TransitionStyle = "clean_pop"
    enableReactionPunchlines: bool = True
    showSubtitles: bool = False
    showSticker: bool = True
    defaultWiggleStyle: Optional[WiggleStyle] = None
    bgmId: Optional[str] = "playful_arcade_bossa"
    bgmVolumeDb: float = -22.0
    sfxEnabled: bool = True
    maxComments: int = Field(default=6, ge=1, le=12)
    targetDurationSec: int = Field(default=55, ge=15, le=120)
    enableLlmEmotion: bool = False
    preferAdamOp: bool = False
    watermark: Optional[WatermarkConfig] = None
    ttsConfig: TTSEngineConfig = Field(default_factory=TTSEngineConfig)


class FetchThreadsRequest(BaseModel):
    url: Optional[str] = None
    rawJsonOrText: Optional[str] = None
    useMock: bool = False
    maxComments: int = Field(default=7, ge=1, le=15)
    enableLlmEmotion: bool = False
    defaultWiggleStyle: Optional[WiggleStyle] = None
    autoProsodyTags: bool = True
    autoElongateEmphasis: bool = False
    preferAdamOp: bool = False
    customPronunciationDict: Dict[str, str] = Field(default_factory=dict)


class FetchMoreCommentsRequest(BaseModel):
    url: str
    existingIds: List[str] = Field(default_factory=list)
    excludedIds: List[str] = Field(default_factory=list)
    existingFingerprints: List[str] = Field(default_factory=list)
    excludedFingerprints: List[str] = Field(default_factory=list)
    limit: int = Field(default=8, ge=1, le=30)
    autoProsodyTags: bool = True
    autoElongateEmphasis: bool = False
    customPronunciationDict: Dict[str, str] = Field(default_factory=dict)


class FetchMoreCommentsResponse(BaseModel):
    newComments: List[ThreadsItem] = Field(default_factory=list)
    totalScraped: int = 0
    resolvedUrl: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)


class NormalizeTextRequest(BaseModel):
    text: str
    customPronunciationDict: Dict[str, str] = Field(default_factory=dict)
    autoProsodyTags: bool = False
    emotion: Optional[EmotionType] = None


class NormalizeTextResponse(BaseModel):
    ttsText: str


class OneClickRequest(BaseModel):
    url: Optional[str] = None
    rawJsonOrText: Optional[str] = None
    useMock: bool = False
    settings: RenderSettings = Field(default_factory=RenderSettings)


class RenderThreadsRequest(BaseModel):
    post: ThreadsPostData
    settings: RenderSettings = Field(default_factory=RenderSettings)


class FetchThreadsResponse(BaseModel):
    post: ThreadsPostData
    estimatedDurationSec: float


class StickerAssetInfo(BaseModel):
    id: str
    emotion: EmotionType
    filename: str
    url: str
    isAnimated: bool = False
    hasOutline: bool = True


class ReactionAssetInfo(BaseModel):
    id: str
    emotion: ReactionEmotionType
    name: str
    filename: str
    url: str
    thumbnailUrl: Optional[str] = None
    kind: Literal["video", "gif", "image"] = "image"
    durationSec: float = 1.6
    hasAudio: bool = False
    isCustom: bool = False
    chromaKeyGreen: bool = False
    defaultSfxId: str = "vine_boom.wav"

    @property
    def filePath(self) -> str:
        from .paths import REACTIONS_DIR
        return str(REACTIONS_DIR / self.emotion / self.filename)

    @property
    def type(self) -> str:
        return "video" if self.kind == "video" else "image"


class SfxAssetInfo(BaseModel):
    id: str
    name: str
    filename: str
    url: str
    category: str = "comedy"
    durationSec: float = 0.0
    isCustom: bool = False


class BgmAssetInfo(BaseModel):
    id: str
    name: str
    filename: str
    url: str
    durationSec: float = 0.0


class BackgroundAssetInfo(BaseModel):
    id: str
    name: str
    filename: str
    url: str
    videoUrl: str = ""
    thumbnailUrl: Optional[str] = None
    category: str = "custom"
    durationSec: float = 0.0
    isCustom: bool = False
    kind: Literal["video", "image"] = "video"


class YouTubeBgSearchResult(BaseModel):
    videoId: str
    title: str
    channel: str = ""
    durationSec: float = 0.0
    thumbnailUrl: Optional[str] = None
    url: str
    alreadyDownloaded: bool = False


class YouTubeDownloadRequest(BaseModel):
    url: str
    name: Optional[str] = None
    customName: Optional[str] = None
    maxDurationSec: int = Field(default=180, ge=30, le=300)


class AssetsInventoryResponse(BaseModel):
    stickersByEmotion: Dict[str, List[StickerAssetInfo]]
    bgmList: List[BgmAssetInfo]
    backgrounds: List[BackgroundAssetInfo]
    reactions: List[ReactionAssetInfo] = Field(default_factory=list)
    memePairPresets: List[MemePairPresetInfo] = Field(default_factory=list)
    sfxList: List[SfxAssetInfo] = Field(default_factory=list)
    voiceProfiles: List[VoiceProfile]
    emotionTags: Dict[str, str] = Field(default_factory=dict)


class EnvironmentHealthResponse(BaseModel):
    playwrightInstalled: bool
    chromiumReady: bool
    ytDlpInstalled: bool = True
    ytDlpReady: bool = True
    ffmpegReady: bool
    missing: List[str] = Field(default_factory=list)
    installCommand: str = (
        "backend/.venv/bin/pip install -r backend/requirements.txt && "
        "backend/.venv/bin/playwright install chromium"
    )


class ElevenVoicesRequest(BaseModel):
    apiKey: str = Field(..., min_length=6)
    baseUrl: str = "https://api.elevenlabs.io"


class ElevenVoiceInfo(BaseModel):
    voiceId: str
    name: str
    category: str = "custom"
    labels: Dict[str, str] = Field(default_factory=dict)
    previewUrl: Optional[str] = None


class PreviewTtsRequest(BaseModel):
    item: ThreadsItem
    ttsConfig: TTSEngineConfig = Field(default_factory=TTSEngineConfig)


class PreviewTtsResponse(BaseModel):
    audioUrl: str
    durationMs: int
    wordTimings: List[WordTiming]
    waveformPeaks: List[float]
    engineUsed: str
    effectiveText: str


class JobStatusResponse(BaseModel):
    jobId: str
    status: Literal["queued", "fetching", "planning", "tts", "rendering", "muxing", "done", "error"]
    progress: int = Field(ge=0, le=100)
    message: str = ""
    videoUrl: Optional[str] = None
    durationSec: Optional[float] = None
    itemCount: int = 0
    error: Optional[str] = None
    post: Optional[ThreadsPostData] = None
    audioQa: Optional[Dict[str, Any]] = None
    meta: Dict[str, Any] = Field(default_factory=dict)


AiDirectRequest.model_rebuild()
AiDirectPlanResponse.model_rebuild()
