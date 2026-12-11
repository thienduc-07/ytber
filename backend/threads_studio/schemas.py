"""Pydantic schemas for Threads Reader Studio V3 (16:9 & 9:16, YouTube Minecraft, Reactions, TV Outro, Privacy Override)."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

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
TransitionStyle = Literal["cut", "tv_glitch_flash"]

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

PersonaId = Literal[
    "female_storyteller",
    "female_energetic",
    "female_sarcastic",
    "female_high_drama",
    "male_chill",
    "male_hyper",
    "male_deep_uncle",
    "male_sarcastic",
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


class ReactionPunchlineSpec(BaseModel):
    model_config = {"extra": "allow"}
    type: Optional[str] = None
    enabled: bool = True
    reactionId: str = "auto"
    durationSec: float = Field(default=1.6, ge=0.6, le=4.0)
    sfxId: str = "auto"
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
    postSpeed: float = Field(default=1.08, ge=0.80, le=1.40)
    smartTrimSilence: bool = True
    autoProsodyTags: bool = True
    autoElongateEmphasis: bool = False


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
    sfxTransitionId: Optional[str] = None
    topicTitle: Optional[str] = None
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
    source: Literal["playwright", "http", "manual", "mock"] = "mock"
    op: ThreadsItem
    comments: List[ThreadsItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class RenderSettings(BaseModel):
    aspectRatio: AspectRatio = "16:9"
    theme: ThemeMode = "dark"
    backgroundType: BackgroundType = "youtube_minecraft"
    backgroundAsset: Optional[str] = None
    backgroundBlur: BackgroundBlurLevel = "none"
    randomStartOffset: bool = True
    opCardSize: OpCardSize = "large"
    hideThreadId: bool = True
    enableTopicHook: bool = True
    enableTvStaticOutro: bool = True
    transitionStyle: TransitionStyle = "tv_glitch_flash"
    enableReactionPunchlines: bool = True
    showSubtitles: bool = True
    showSticker: bool = True
    defaultWiggleStyle: Optional[WiggleStyle] = None
    bgmId: Optional[str] = "warm_lofi"
    bgmVolumeDb: float = -22.0
    sfxEnabled: bool = True
    maxComments: int = Field(default=6, ge=1, le=12)
    targetDurationSec: int = Field(default=55, ge=15, le=120)
    enableLlmEmotion: bool = False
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
    maxDurationSec: int = Field(default=180, ge=30, le=300)


class AssetsInventoryResponse(BaseModel):
    stickersByEmotion: Dict[str, List[StickerAssetInfo]]
    bgmList: List[BgmAssetInfo]
    backgrounds: List[BackgroundAssetInfo]
    reactions: List[ReactionAssetInfo] = Field(default_factory=list)
    sfxList: List[SfxAssetInfo] = Field(default_factory=list)
    voiceProfiles: List[VoiceProfile]
    emotionTags: Dict[str, str] = Field(default_factory=dict)


class EnvironmentHealthResponse(BaseModel):
    playwrightInstalled: bool
    chromiumReady: bool
    ytDlpInstalled: bool
    ffmpegReady: bool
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
    meta: Dict[str, Any] = Field(default_factory=dict)
