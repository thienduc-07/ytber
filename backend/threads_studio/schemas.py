"""Pydantic schemas for Threads Reader Studio."""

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

WiggleStyle = Literal[
    "wiggle_pendulum",
    "bounce_hop",
    "shake_intense",
    "float_wobble",
]

AnchorCorner = Literal["top_right", "bottom_right", "bottom_left"]
ThemeMode = Literal["light", "dark"]
BackgroundType = Literal["video", "gradient", "post_media"]


class VoiceProfile(BaseModel):
    voiceId: str = "vi-VN-HoaiMyNeural"
    rate: str = "+5%"
    pitch: str = "+0Hz"
    label: str = "Hoài Mỹ (Nữ)"


class WordTiming(BaseModel):
    word: str
    startMs: int
    endMs: int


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
    emotion: EmotionType = "neutral"
    wiggleStyle: WiggleStyle = "wiggle_pendulum"
    anchorCorner: AnchorCorner = "bottom_right"
    stickerId: Optional[str] = None
    stickerPath: Optional[str] = None
    stickerUrl: Optional[str] = None
    voiceProfile: VoiceProfile = Field(default_factory=VoiceProfile)
    enabled: bool = True
    audioDurationMs: Optional[int] = None
    wordTimings: List[WordTiming] = Field(default_factory=list)


class ThreadsPostData(BaseModel):
    url: str = ""
    source: Literal["playwright", "http", "manual", "mock"] = "mock"
    op: ThreadsItem
    comments: List[ThreadsItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class RenderSettings(BaseModel):
    theme: ThemeMode = "dark"
    backgroundType: BackgroundType = "gradient"
    backgroundAsset: Optional[str] = None
    showSubtitles: bool = True
    showSticker: bool = True
    defaultWiggleStyle: Optional[WiggleStyle] = None
    bgmId: Optional[str] = "warm_lofi"
    bgmVolumeDb: float = -22.0
    sfxEnabled: bool = True
    maxComments: int = Field(default=6, ge=1, le=12)
    targetDurationSec: int = Field(default=50, ge=15, le=90)
    enableLlmEmotion: bool = False


class FetchThreadsRequest(BaseModel):
    url: Optional[str] = None
    rawJsonOrText: Optional[str] = None
    useMock: bool = False
    maxComments: int = Field(default=7, ge=1, le=15)
    enableLlmEmotion: bool = False
    defaultWiggleStyle: Optional[WiggleStyle] = None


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
    kind: Literal["video", "image"] = "video"


class AssetsInventoryResponse(BaseModel):
    stickersByEmotion: Dict[str, List[StickerAssetInfo]]
    bgmList: List[BgmAssetInfo]
    backgrounds: List[BackgroundAssetInfo]
    voiceProfiles: List[VoiceProfile]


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
