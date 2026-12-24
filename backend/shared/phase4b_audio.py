"""Phase 4B audio primitives: beat timing, pluggable cached TTS, and soundscape planning.

All providers are opt-in. Importing this module never performs network or FFmpeg work.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Protocol, Sequence

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TTSRequest:
    text: str
    voice: str = "vi-VN-NamMinhNeural"
    rate: str = "+0%"
    pitch: str = "+0Hz"
    provider: str = "edge_tts"
    license_note: str = "Provider terms apply; verify commercial usage rights before distribution."
    beat_id: Optional[str] = None


@dataclass(frozen=True)
class TTSResult:
    audio_path: str
    duration_sec: float
    provider: str
    voice: str
    license_note: str
    checksum: str
    cache_hit: bool = False
    warnings: tuple[Mapping[str, Any], ...] = ()


class TTSProvider(Protocol):
    """Minimal adapter contract; implementations write audio to the requested path."""

    name: str

    async def synthesize(self, request: TTSRequest, output_path: Path) -> None: ...


class EdgeTTSProvider:
    """Lazy Edge-TTS adapter with bounded requests and serialized request pacing."""

    name = "edge_tts"

    def __init__(
        self, *, timeout_sec: Optional[float] = None, pacing_delay_sec: Optional[float] = None,
        fallback_voices: Optional[Sequence[str]] = None,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.timeout_sec = max(0.1, float(timeout_sec if timeout_sec is not None else os.getenv("EDGE_TTS_TIMEOUT_SEC", "20")))
        self.pacing_delay_sec = max(0.0, float(pacing_delay_sec if pacing_delay_sec is not None else os.getenv("EDGE_TTS_PACING_DELAY_SEC", "2.0")))
        configured_fallbacks = fallback_voices
        if configured_fallbacks is None:
            configured_fallbacks = [voice.strip() for voice in os.getenv("EDGE_TTS_FALLBACK_VOICES", "").split(",") if voice.strip()]
        self.fallback_voices = tuple(dict.fromkeys(voice for voice in configured_fallbacks if voice))
        self.sleep = sleep
        self._last_request_at: Optional[float] = None
        self._request_lock = asyncio.Lock()

    async def _synthesize_voice(self, request: TTSRequest, output_path: Path, voice: str) -> None:
        try:
            import edge_tts  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("edge-tts is unavailable; install the existing optional TTS runtime") from exc
        async with self._request_lock:
            if self._last_request_at is not None and self.pacing_delay_sec:
                remaining = self.pacing_delay_sec - (time.monotonic() - self._last_request_at)
                if remaining > 0:
                    await self.sleep(remaining)
            communicate = edge_tts.Communicate(
                text=request.text, voice=voice, rate=request.rate, pitch=request.pitch
            )
            try:
                await asyncio.wait_for(communicate.save(str(output_path)), timeout=self.timeout_sec)
            finally:
                self._last_request_at = time.monotonic()

    async def synthesize(self, request: TTSRequest, output_path: Path) -> str:
        # Pass original Unicode text verbatim: no normalization/token rewrite is performed here.
        await self._synthesize_voice(request, output_path, request.voice)
        return request.voice

    async def synthesize_fallback(self, request: TTSRequest, output_path: Path) -> tuple[str, Mapping[str, Any]]:
        failures: list[str] = []
        for voice in self.fallback_voices:
            output_path.unlink(missing_ok=True)
            try:
                await self._synthesize_voice(request, output_path, voice)
                warning = {
                    "code": "TTS_FALLBACK_VOICE_USED", "severity": "warning",
                    "source": self.name, "stage": "voice_audio", "beatId": request.beat_id,
                    "requestedVoice": request.voice, "actualVoice": voice,
                    "message": f"Primary voice {request.voice} failed; fallback voice {voice} was used.",
                }
                logger.warning("TTS provider warning: %s", warning)
                return voice, warning
            except Exception as exc:
                output_path.unlink(missing_ok=True)
                failures.append(f"{voice}: {type(exc).__name__}: {exc}")
        raise RuntimeError("All configured Edge-TTS fallback voices failed: " + "; ".join(failures))


class PerBeatTTSCache:
    """Content-addressed, atomic audio cache keyed by text/voice/rate/pitch/provider."""

    def __init__(
        self,
        cache_dir: str | Path,
        provider: Optional[TTSProvider] = None,
        *,
        retries: int = 3,
        backoff_base_sec: float = 1.0,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.provider = provider or EdgeTTSProvider()
        self.retries = max(0, int(retries))
        self.backoff_base_sec = max(0.0, float(backoff_base_sec))
        self.sleep = sleep

    @staticmethod
    def cache_key(request: TTSRequest) -> str:
        # JSON preserves exact accents, punctuation, numeric/currency tokens and separators.
        payload = json.dumps(
            [request.text, request.voice, request.rate, request.pitch, request.provider],
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    async def synthesize(self, request: TTSRequest) -> TTSResult:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        key = self.cache_key(request)
        target = self.cache_dir / f"{key}.audio"
        metadata_path = self.cache_dir / f"{key}.meta.json"
        if target.is_file() and target.stat().st_size:
            digest = _sha256_file(target)
            actual_voice = request.voice
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                actual_voice = str(metadata.get("voice") or request.voice)
            except (OSError, ValueError, AttributeError):
                pass
            return TTSResult(str(target), _probe_duration(target), request.provider, actual_voice,
                             request.license_note, digest, cache_hit=True)

        warnings: List[Mapping[str, Any]] = []
        last_error: Optional[BaseException] = None
        actual_voice = request.voice
        for attempt in range(self.retries + 1):
            fd, temp_name = tempfile.mkstemp(prefix=f".{key}.", suffix=".tmp", dir=self.cache_dir)
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                provider_result = await self.provider.synthesize(request, temp_path)
                if not temp_path.is_file() or temp_path.stat().st_size == 0:
                    raise RuntimeError("TTS provider returned an empty audio artifact")
                if isinstance(provider_result, str) and provider_result:
                    actual_voice = provider_result
                os.replace(temp_path, target)
                digest = _sha256_file(target)
                metadata_path.write_text(json.dumps({"voice": actual_voice}, ensure_ascii=False), encoding="utf-8")
                return TTSResult(str(target), _probe_duration(target), request.provider, actual_voice,
                                 request.license_note, digest, cache_hit=False, warnings=tuple(warnings))
            except Exception as exc:
                last_error = exc
                temp_path.unlink(missing_ok=True)
                transient = _is_transient_tts_error(exc)
                warning = {
                    "code": "TTS_PROVIDER_RETRY" if transient and attempt < self.retries else "TTS_PROVIDER_FAILED",
                    "severity": "warning",
                    "source": request.provider,
                    "stage": "voice_audio",
                    "beatId": request.beat_id,
                    "attempt": attempt + 1,
                    "message": f"{type(exc).__name__}: {exc}",
                }
                warnings.append(warning)
                logger.warning("TTS provider warning: %s", warning)
                if not transient or attempt >= self.retries:
                    break
                await self.sleep(self.backoff_base_sec * (2 ** attempt))

        fallback = getattr(self.provider, "synthesize_fallback", None)
        if callable(fallback) and getattr(self.provider, "fallback_voices", ()):
            fd, temp_name = tempfile.mkstemp(prefix=f".{key}.fallback.", suffix=".tmp", dir=self.cache_dir)
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                actual_voice, fallback_warning = await fallback(request, temp_path)
                if not temp_path.is_file() or temp_path.stat().st_size == 0:
                    raise RuntimeError("TTS fallback returned an empty audio artifact")
                warnings.append(fallback_warning)
                os.replace(temp_path, target)
                digest = _sha256_file(target)
                metadata_path.write_text(json.dumps({"voice": actual_voice}, ensure_ascii=False), encoding="utf-8")
                return TTSResult(str(target), _probe_duration(target), request.provider, actual_voice,
                                 request.license_note, digest, cache_hit=False, warnings=tuple(warnings))
            except Exception as exc:
                last_error = exc
                temp_path.unlink(missing_ok=True)
                warning = {"code": "TTS_FALLBACK_VOICE_FAILED", "severity": "warning",
                           "source": request.provider, "stage": "voice_audio", "beatId": request.beat_id,
                           "message": f"{type(exc).__name__}: {exc}"}
                warnings.append(warning)
                logger.warning("TTS provider warning: %s", warning)
        raise TTSProviderError("TTS synthesis failed", warnings=warnings, cause=last_error) from last_error


class TTSProviderError(RuntimeError):
    def __init__(self, message: str, *, warnings: Sequence[Mapping[str, Any]], cause: Optional[BaseException] = None):
        super().__init__(message)
        self.warnings = list(warnings)
        self.cause = cause


def _is_transient_tts_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return isinstance(exc, (ConnectionError, TimeoutError, OSError, asyncio.TimeoutError)) or any(
        token in message for token in ("close=1006", "close code 1006", "websocket", "connection reset", "temporarily unavailable", "timed out")
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            result = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, timeout=8,
            )
            if result.returncode == 0:
                return max(0.0, float(result.stdout.strip()))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return 0.0


@dataclass(frozen=True)
class DramaticPauseConfig:
    base_sec: float = 0.12
    comma_sec: float = 0.12
    clause_sec: float = 0.22
    sentence_sec: float = 0.34
    question_sec: float = 0.38
    exclamation_sec: float = 0.32
    speaker_change_sec: float = 0.16
    dramatic_multiplier: float = 1.45
    sad_multiplier: float = 1.30
    twist_sec: float = 0.35
    pacing_multiplier: float = 1.0
    max_pause_sec: float = 1.5

    @classmethod
    def from_mapping(cls, config: Optional[Mapping[str, Any]]) -> "DramaticPauseConfig":
        allowed = cls.__dataclass_fields__
        values = {k: v for k, v in (config or {}).items() if k in allowed}
        return cls(**values)


class DramaticPauseController:
    def __init__(self, config: Optional[DramaticPauseConfig | Mapping[str, Any]] = None):
        self.config = config if isinstance(config, DramaticPauseConfig) else DramaticPauseConfig.from_mapping(config)

    def build_timeline(self, beats: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        """Build sequential, reusable timing metadata from actual/estimated speech durations."""
        cursor = 0.0
        timeline: List[Dict[str, Any]] = []
        for index, beat in enumerate(beats):
            text = str(beat.get("text", beat.get("speech", "")) or "")
            duration = beat.get("speech_duration_sec", beat.get("speechDurationSec", beat.get("duration_sec")))
            if duration is None:
                # Conservative timing estimate for planning only; actual TTS duration should override it.
                duration = max(0.25, len(text.split()) / 2.8)
            speech_start = cursor
            speech_end = speech_start + max(0.0, float(duration))
            pause_after = self._pause_after(beat, beats[index + 1] if index + 1 < len(beats) else None, text)
            timeline.append({
                "beat_id": beat.get("id", beat.get("beatId", index)),
                "speech_start": round(speech_start, 3),
                "speech_end": round(speech_end, 3),
                "pause_after": round(pause_after, 3),
                "total_duration": round(speech_end - speech_start + pause_after, 3),
            })
            cursor = speech_end + pause_after
        return timeline

    def _pause_after(self, beat: Mapping[str, Any], following: Optional[Mapping[str, Any]], text: str) -> float:
        cfg = self.config
        stripped = text.rstrip()
        ending = stripped[-1:] if stripped else ""
        if ending in ("?", "？"):
            pause = cfg.question_sec
        elif ending in ("!", "！"):
            pause = cfg.exclamation_sec
        elif ending in (".", "…", "。"):
            pause = cfg.sentence_sec
        elif ending in (";", ":", "—", "–"):
            pause = cfg.clause_sec
        elif ending in (",", "，"):
            pause = cfg.comma_sec
        else:
            pause = cfg.base_sec
        mood = str(beat.get("mood", beat.get("emotion", ""))).lower()
        tags = {str(value).lower() for value in (beat.get("tags") or [])} if isinstance(beat.get("tags"), (list, tuple, set)) else set()
        if any(word in mood for word in ("dramatic", "tension", "suspense", "kịch tính")) or "dramatic" in tags:
            pause *= cfg.dramatic_multiplier
        if any(word in mood for word in ("sad", "sorrow", "buồn", "grief")) or "sad" in tags:
            pause *= cfg.sad_multiplier
        if any(word in mood for word in ("twist", "reveal", "plot_twist")) or "twist" in tags or beat.get("twist"):
            pause += cfg.twist_sec
        if following is not None and beat.get("speaker") != following.get("speaker"):
            pause += cfg.speaker_change_sec
        pause *= max(0.1, min(3.0, cfg.pacing_multiplier))
        return max(0.0, min(cfg.max_pause_sec, pause))


def timeline_total_duration(timeline: Sequence[Mapping[str, Any]]) -> float:
    if not timeline:
        return 0.0
    last = timeline[-1]
    return round(float(last["speech_end"]) + float(last["pause_after"]), 3)


@dataclass
class SoundscapePlan:
    duration_sec: float
    ambience: Optional[str]
    sfx: List[Dict[str, Any]] = field(default_factory=list)
    bgm: Optional[str] = None
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    filtergraph: str = ""
    ffmpeg_args: List[str] = field(default_factory=list)


def build_soundscape_plan(
    *, duration_sec: float, voice_path: str, speech_intervals: Sequence[Mapping[str, float]],
    ambience_path: Optional[str] = None, ambience_required: bool = False,
    sfx_events: Sequence[Mapping[str, Any]] = (), bgm_path: Optional[str] = None,
    bgm_required: bool = False, ambience_mood: str = "neutral", procedural_ambience: bool = True,
) -> SoundscapePlan:
    """Resolve three independent beds, produce speech-ducked BGM graph and structured asset warnings."""
    duration = max(0.0, float(duration_sec))
    warnings: List[Dict[str, Any]] = []
    ambience = _existing_asset(ambience_path)
    if ambience_path and ambience is None:
        warnings.append(_missing_asset_warning("ambience", ambience_path))
    elif ambience is None and ambience_required and not procedural_ambience:
        warnings.append(_missing_asset_warning("ambience", ambience_mood))
    sfx: List[Dict[str, Any]] = []
    for event in sfx_events:
        path = _existing_asset(str(event.get("path") or ""))
        at = max(0.0, min(duration, float(event.get("time_sec", event.get("timeSec", 0.0)))))
        if path is None:
            warnings.append(_missing_asset_warning("sfx", str(event.get("path") or event.get("type") or "unknown"), event.get("time_sec", event.get("timeSec"))))
            sfx.append({**dict(event), "path": None, "procedural": True, "time_sec": round(at, 3)})
            continue
        sfx.append({**dict(event), "path": path, "procedural": False, "time_sec": round(at, 3)})
    bgm = _existing_asset(bgm_path)
    if bgm is None and (bgm_path or bgm_required):
        warnings.append(_missing_asset_warning("bgm", bgm_path or "requested BGM"))

    # Input 0 is voice. Procedural ambience is an FFmpeg pink-noise bed at very low level.
    args: List[str] = ["-i", voice_path]
    labels: List[str] = []
    filters: List[str] = [f"[0:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume=0.92[voice]"]
    next_input = 1
    if ambience:
        args += ["-stream_loop", "-1", "-i", ambience]
        filters.append(f"[{next_input}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume=0.035[amb]")
        labels.append("[amb]")
        next_input += 1
    elif procedural_ambience and duration > 0:
        color = "pink" if ambience_mood.lower() in ("sad", "dramatic", "night", "city") else "white"
        args += ["-f", "lavfi", "-i", f"anoisesrc=color={color}:duration={duration:.3f}:amplitude=0.015"]
        filters.append(f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.65[amb]")
        labels.append("[amb]")
        next_input += 1
    for idx, event in enumerate(sfx):
        label = f"sfx{idx}"
        delay_ms = int(round(event["time_sec"] * 1000))
        volume = max(0.0, min(1.0, float(event.get("volume", 0.45))))
        if event.get("procedural"):
            cue = str(event.get("type", "")).lower()
            frequency = 150 if any(word in cue for word in ("impact", "hit", "thud", "stamp")) else (880 if "chime" in cue else 620)
            args += ["-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration=0.22"]
            filters.append(f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={volume:.3f},afade=t=out:st=0.035:d=0.185,adelay={delay_ms}|{delay_ms}[{label}]")
        else:
            args += ["-i", event["path"]]
            filters.append(f"[{next_input}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume={volume:.3f},adelay={delay_ms}|{delay_ms}[{label}]")
        labels.append(f"[{label}]")
        next_input += 1
    bgm_fallback = bgm is None and bool(bgm_path) and not bgm_required
    if bgm or bgm_fallback:
        if bgm:
            args += ["-stream_loop", "-1", "-i", bgm]
            filters.append(f"[{next_input}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,volume=0.18[bgm_src]")
        else:
            args += ["-f", "lavfi", "-i", f"sine=frequency=110:sample_rate=48000:duration={duration:.3f}"]
            filters.append(f"[{next_input}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.025[bgm_src]")
        # Voice is an explicit sidechain key; target is reduced during speech, with smooth attack/release.
        if speech_intervals:
            # Keep an explicit timing-envelope fallback in addition to the voice sidechain.
            duck_expr = "1"
            for interval in reversed(speech_intervals):
                start = max(0.0, float(interval.get("speech_start", 0.0)))
                end = max(start, min(duration, float(interval.get("speech_end", start))))
                if end > start:
                    duck_expr = f"if(between(t,{start:.3f},{end:.3f}),0.35,{duck_expr})"
            filters.append("[bgm_src][voice]sidechaincompress=threshold=0.025:ratio=8:attack=25:release=350[bgm_compressed]")
            filters.append(f"[bgm_compressed]volume='{duck_expr}':eval=frame[bgm_ducked]")
        else:
            filters.append("[bgm_src][voice]sidechaincompress=threshold=0.025:ratio=8:attack=25:release=350[bgm_ducked]")
        labels.append("[bgm_ducked]")
        next_input += 1
    mix_inputs = ["[voice]", *labels]
    filters.append(
        "".join(mix_inputs)
        + f"amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0,"
        + f"loudnorm=I=-14:TP=-1:LRA=11,alimiter=limit=0.891:level=disabled,"
        + f"apad=whole_dur={duration:.3f},asetpts=N/SR/TB,atrim=duration={duration:.3f}[out]"
    )
    graph = ";".join(filters)
    return SoundscapePlan(duration, ambience, sfx, bgm, warnings, graph, args)


def _existing_asset(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    candidate = Path(path).expanduser()
    return str(candidate.resolve()) if candidate.is_file() else None


def _missing_asset_warning(layer: str, asset: str, at: Any = None) -> Dict[str, Any]:
    warning: Dict[str, Any] = {
        "code": f"SOUNDSCAPE_{layer.upper()}_MISSING", "severity": "warning",
        "source": "soundscape", "stage": "voice_audio", "layer": layer,
        "asset": asset, "message": f"Không tìm thấy tài nguyên {layer}: {asset}",
    }
    if at is not None:
        warning["timeSec"] = at
    return warning


def assemble_speech_timeline_ffmpeg(
    clips: Sequence[Mapping[str, Any]], *, total_duration_sec: float,
    output_path: str | Path, ffmpeg: str = "ffmpeg",
) -> Path:
    """Place per-beat TTS clips on the canonical timeline and preserve pauses as silence."""
    if not clips:
        raise ValueError("Không có beat thoại để ráp timeline.")
    duration = max(0.0, float(total_duration_sec))
    args: List[str] = []
    filters: List[str] = []
    for index, clip in enumerate(clips):
        path = str(clip["audio_path"])
        speech_start = max(0.0, float(clip["speech_start"]))
        speech_duration = max(0.0, float(clip["speech_duration_sec"]))
        delay_ms = int(round(speech_start * 1000))
        args.extend(["-i", path])
        filters.append(
            f"[{index}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=duration={speech_duration:.3f},asetpts=PTS-STARTPTS,"
            f"adelay={delay_ms}|{delay_ms}[speech{index}]"
        )
    silence_idx = len(clips)
    args.extend(["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration:.3f}"])
    inputs = ["[silence]", *[f"[speech{index}]" for index in range(len(clips))]]
    filters.append(f"[{silence_idx}:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS[silence]")
    filters.append(
        "".join(inputs)
        + f"amix=inputs={len(inputs)}:duration=first:normalize=0,alimiter=limit=0.891:level=disabled[out]"
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-y", "-hide_banner", *args, "-filter_complex", ";".join(filters),
               "-map", "[out]", "-t", f"{duration:.3f}", "-c:a", "pcm_s16le", str(target)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=max(30, int(duration * 3)))
    if result.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        detail = (result.stderr or "FFmpeg tạo voice timeline thất bại")[-1200:]
        raise RuntimeError(f"VOICE_TIMELINE_FFMPEG_FAILED: {detail}")
    return target


def probe_audio_duration_sec(path: str | Path) -> float:
    """Probe a real audio artifact; never treat an unmeasurable/empty file as successful audio."""
    candidate = Path(path)
    duration = _probe_duration(candidate)
    if not candidate.is_file() or candidate.stat().st_size == 0 or duration <= 0.0:
        raise RuntimeError(f"Không đo được duration audio hợp lệ: {candidate}")
    return duration


def mix_soundscape_ffmpeg(
    plan: SoundscapePlan, *, voice_path: str, output_path: str, ffmpeg: str = "ffmpeg",
) -> SoundscapePlan:
    """Execute a planned mix; caller controls invocation, and asset misses remain non-fatal warnings."""
    ffmpeg_args = list(plan.ffmpeg_args)
    try:
        ffmpeg_args[ffmpeg_args.index("-i") + 1] = voice_path
    except (ValueError, IndexError):
        plan.warnings.append({"code": "SOUNDSCAPE_VOICE_INPUT_MISSING", "severity": "warning",
                              "source": "soundscape", "stage": "voice_audio",
                              "message": "Không tìm thấy input voice trong soundscape plan."})
        return plan
    Path(output_path).unlink(missing_ok=True)
    output_codec = ["-c:a", "pcm_s16le"] if Path(output_path).suffix.lower() == ".wav" else ["-c:a", "aac", "-b:a", "192k"]
    command = [ffmpeg, "-y", "-hide_banner", *ffmpeg_args, "-filter_complex", plan.filtergraph,
               "-map", "[out]", "-t", f"{plan.duration_sec:.3f}", *output_codec, output_path]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=max(30, int(plan.duration_sec * 3)))
        if result.returncode:
            Path(output_path).unlink(missing_ok=True)
            plan.warnings.append({"code": "SOUNDSCAPE_MIX_FAILED", "severity": "warning", "source": "ffmpeg",
                                  "stage": "voice_audio", "message": (result.stderr or "FFmpeg mix failed")[-1000:]})
    except (OSError, subprocess.SubprocessError) as exc:
        Path(output_path).unlink(missing_ok=True)
        plan.warnings.append({"code": "SOUNDSCAPE_MIX_FAILED", "severity": "warning", "source": "ffmpeg",
                              "stage": "voice_audio", "message": f"{type(exc).__name__}: {exc}"})
    return plan
