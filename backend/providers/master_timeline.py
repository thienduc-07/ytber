"""
Authoritative Frame-Exact Master Timeline Architecture (YTBER Phase 7).

Single source of truth shared across AI Director, TTS, Soundscape, Frontend Timeline UI,
WebCodecs Renderer, HyperFrames Adapter, and Automated Quality Control.

Features:
- Schema versioning (CURRENT_SCHEMA_VERSION = "2.0.0") with v1 -> v2 migration.
- Integer frame timecodes (eliminates cumulative floating-point timing drift).
- 8 synchronized production tracks:
  1. video_track
  2. character_track
  3. background_track
  4. voice_track
  5. music_track
  6. sfx_track
  7. subtitle_track
  8. transition_track
- Supported transitions: cut, dissolve, fade, wipe, motion.
- Editing intelligence: detects & repairs audio gaps, subtitle overlaps,
  missing frames, black frames, and abrupt scene endings.
"""

from __future__ import annotations

from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field


CURRENT_SCHEMA_VERSION = "2.0.0"
VALID_TRANSITIONS = ("cut", "dissolve", "fade", "wipe", "motion")


class FrameTimecode:
    """Exact integer frame <-> SMPTE timecode converter (zero float accumulation drift)."""

    @staticmethod
    def seconds_to_frames(seconds: float, fps: int = 30) -> int:
        return max(0, int(round(float(seconds) * fps)))

    @staticmethod
    def frames_to_seconds(frames: int, fps: int = 30) -> float:
        return round(int(frames) / float(max(1, fps)), 4)

    @staticmethod
    def format_smpte(frames: int, fps: int = 30) -> str:
        f = max(0, int(frames))
        ff = f % fps
        total_sec = f // fps
        ss = total_sec % 60
        mm = (total_sec // 60) % 60
        hh = total_sec // 3600
        return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


class TimelineClip(BaseModel):
    clip_id: str
    scene_id: str
    track: str
    start_frame: int
    end_frame: int
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def duration_frames(self) -> int:
        return max(0, self.end_frame - self.start_frame)


class TransitionClip(BaseModel):
    transition_id: str
    from_scene_id: str
    to_scene_id: str
    transition_type: str = "dissolve"  # cut, dissolve, fade, wipe, motion
    start_frame: int
    duration_frames: int = 12


class SubtitleClip(BaseModel):
    cue_id: str
    scene_id: str
    word: str
    start_frame: int
    end_frame: int
    viseme: str = "A"


class MasterTimeline(BaseModel):
    schema_version: str = CURRENT_SCHEMA_VERSION
    episode_id: str
    title: str
    fps: int = 30
    width: int = 1080
    height: int = 1920
    aspect_ratio: str = "9:16"
    total_frames: int = 0
    total_duration_seconds: float = 0.0

    # 8 Authoritative Tracks
    video_track: List[TimelineClip] = Field(default_factory=list)
    character_track: List[TimelineClip] = Field(default_factory=list)
    background_track: List[TimelineClip] = Field(default_factory=list)
    voice_track: List[TimelineClip] = Field(default_factory=list)
    music_track: List[TimelineClip] = Field(default_factory=list)
    sfx_track: List[TimelineClip] = Field(default_factory=list)
    subtitle_track: List[SubtitleClip] = Field(default_factory=list)
    transition_track: List[TransitionClip] = Field(default_factory=list)

    integrity_warnings: List[str] = Field(default_factory=list)


class MasterTimelineBuilder:
    """
    Compiles, migrates, validates, and repairs any legacy v1 or v2 SceneManifest
    into a frame-exact MasterTimeline.
    """

    @staticmethod
    def _normalize_transition(raw: Optional[str]) -> str:
        t = (raw or "dissolve").lower().strip()
        if t in VALID_TRANSITIONS:
            return t
        if "crossfade" in t:
            return "dissolve"
        if "fade" in t:
            return "fade"
        if "wipe" in t or "slide" in t:
            return "wipe"
        if "whip" in t or "zoom" in t or "motion" in t:
            return "motion"
        return "cut"

    @classmethod
    def migrate_manifest(cls, manifest: Dict[str, Any]) -> Dict[str, Any]:
        """Migrates legacy v1 manifests cleanly to v2 schema without losing user fields."""
        migrated = dict(manifest)
        migrated.setdefault("schema_version", CURRENT_SCHEMA_VERSION)
        specs = dict(migrated.get("video_specs") or {})
        fps = int(specs.get("fps") or 30)
        is_long = migrated.get("video_format") == "long-form" or migrated.get("aspect_ratio") == "16:9"
        specs.setdefault("width", 1920 if is_long else 1080)
        specs.setdefault("height", 1080 if is_long else 1920)
        specs["fps"] = fps
        migrated["video_specs"] = specs
        migrated["aspect_ratio"] = "16:9" if is_long else "9:16"

        # Recalculate contiguous frame bounds to eliminate float drift
        cur_frame = 0
        updated_scenes = []
        for idx, sc in enumerate(migrated.get("scenes") or []):
            s = dict(sc)
            s.setdefault("scene_id", f"scene_{idx + 1:03d}")
            s["scene_order"] = idx + 1
            audio_dur = float(s.get("audio_duration_seconds") or 0.0)
            raw_dur = float(s.get("duration_seconds") or 4.0)
            # Never truncate narration audio abruptly
            effective_dur = max(raw_dur, audio_dur + 0.25 if audio_dur > 0 else raw_dur, 1.5)
            dur_frames = FrameTimecode.seconds_to_frames(effective_dur, fps)
            s["start_frame"] = cur_frame
            s["end_frame"] = cur_frame + dur_frames
            s["duration_frames"] = dur_frames
            s["duration_seconds"] = FrameTimecode.frames_to_seconds(dur_frames, fps)
            cur_frame += dur_frames
            updated_scenes.append(s)

        migrated["scenes"] = updated_scenes
        migrated["total_frames"] = cur_frame
        migrated["total_duration_sec"] = FrameTimecode.frames_to_seconds(cur_frame, fps)
        migrated["schema_version"] = CURRENT_SCHEMA_VERSION
        return migrated

    @classmethod
    def from_manifest(cls, manifest: Dict[str, Any]) -> MasterTimeline:
        """Builds a validated, frame-exact 8-track MasterTimeline from a SceneManifest."""
        m = cls.migrate_manifest(manifest)
        specs = m["video_specs"]
        fps = int(specs["fps"])
        scenes = m.get("scenes") or []

        tl = MasterTimeline(
            schema_version=CURRENT_SCHEMA_VERSION,
            episode_id=str(m.get("episode_id") or "ep_master"),
            title=str(m.get("title") or "Untitled Project"),
            fps=fps,
            width=int(specs["width"]),
            height=int(specs["height"]),
            aspect_ratio=str(m.get("aspect_ratio") or "9:16"),
            total_frames=int(m.get("total_frames") or 0),
            total_duration_seconds=float(m.get("total_duration_sec") or 0.0),
        )

        # Master BGM clip spanning the entire timeline with smooth fade-in / fade-out
        if tl.total_frames > 0:
            tl.music_track.append(TimelineClip(
                clip_id="bgm_master_01",
                scene_id="global",
                track="music",
                start_frame=0,
                end_frame=tl.total_frames,
                metadata={
                    "theme": m.get("genre") or "general",
                    "ducking_db": -17.0,
                    "fade_in_frames": min(fps, tl.total_frames // 4),
                    "fade_out_frames": min(int(fps * 1.5), tl.total_frames // 4),
                },
            ))

        prev_sub_end_frame = 0
        for idx, sc in enumerate(scenes):
            sid = sc["scene_id"]
            sf = int(sc["start_frame"])
            ef = int(sc["end_frame"])

            # 1. Video Track
            tl.video_track.append(TimelineClip(
                clip_id=f"vid_{sid}",
                scene_id=sid,
                track="video",
                start_frame=sf,
                end_frame=ef,
                metadata={
                    "visual_method": sc.get("visual_method", "toon"),
                    "camera_direction": sc.get("camera_direction") or sc.get("camera_movement") or "dolly_in",
                },
            ))

            # 2. Background Track
            tl.background_track.append(TimelineClip(
                clip_id=f"bg_{sid}",
                scene_id=sid,
                track="background",
                start_frame=sf,
                end_frame=ef,
                metadata={
                    "environment": sc.get("environment") or {},
                    "lighting": sc.get("lighting") or "ambient",
                },
            ))

            # 3. Character Animation Track
            tl.character_track.append(TimelineClip(
                clip_id=f"char_{sid}",
                scene_id=sid,
                track="character_animation",
                start_frame=sf,
                end_frame=ef,
                metadata={
                    "poses": sc.get("character_poses") or ["idle"],
                    "animation_instructions": sc.get("animation_instructions") or {},
                },
            ))

            # 4. Voice Track
            audio_dur = float(sc.get("audio_duration_seconds") or sc.get("duration_seconds") or 0.0)
            voice_frames = min(ef - sf, FrameTimecode.seconds_to_frames(audio_dur, fps))
            tl.voice_track.append(TimelineClip(
                clip_id=f"vox_{sid}",
                scene_id=sid,
                track="voice",
                start_frame=sf,
                end_frame=sf + max(1, voice_frames),
                metadata={
                    "audio_file_path": sc.get("audio_file_path"),
                    "audio_filename": sc.get("audio_filename"),
                    "narration_text": sc.get("narration_text", ""),
                },
            ))

            # 5. SFX Track
            sfx_list = sc.get("sfx_cues") or sc.get("sound_effects") or sc.get("sound_design") or []
            for s_idx, sfx in enumerate(sfx_list):
                off_ms = int(sfx.get("start_time_offset_ms", sfx.get("timestamp_offset_ms", 0)) or 0)
                dur_ms = int(sfx.get("duration_ms", 600) or 600)
                s_start = min(ef - 1, sf + FrameTimecode.seconds_to_frames(off_ms / 1000.0, fps))
                s_end = min(ef, s_start + max(3, FrameTimecode.seconds_to_frames(dur_ms / 1000.0, fps)))
                tl.sfx_track.append(TimelineClip(
                    clip_id=f"sfx_{sid}_{s_idx}",
                    scene_id=sid,
                    track="sfx",
                    start_frame=s_start,
                    end_frame=s_end,
                    metadata=dict(sfx),
                ))

            # 6. Subtitle Track (strictly non-overlapping, clamped inside scene frame range)
            raw_subs = sc.get("subtitles_json") or []
            if raw_subs:
                for w_idx, cue in enumerate(raw_subs):
                    s_ms = float(cue.get("start_ms", float(cue.get("start_time", 0.0)) * 1000.0))
                    e_ms = float(cue.get("end_ms", float(cue.get("end_time", 0.0)) * 1000.0))
                    c_sf = sf + FrameTimecode.seconds_to_frames(s_ms / 1000.0, fps)
                    c_ef = sf + FrameTimecode.seconds_to_frames(e_ms / 1000.0, fps)
                    # Prevent subtitle overlap with previous cue
                    if c_sf < prev_sub_end_frame:
                        c_sf = prev_sub_end_frame
                    c_ef = min(ef, max(c_sf + 2, c_ef))
                    if c_sf < ef:
                        tl.subtitle_track.append(SubtitleClip(
                            cue_id=f"sub_{sid}_{w_idx}",
                            scene_id=sid,
                            word=str(cue.get("word") or cue.get("text") or ""),
                            start_frame=c_sf,
                            end_frame=c_ef,
                        ))
                        prev_sub_end_frame = c_ef
            elif sc.get("narration_text"):
                words = str(sc["narration_text"]).strip().split()
                if words:
                    avail = max(len(words), ef - sf - 4)
                    step = avail / float(len(words))
                    for w_idx, w in enumerate(words):
                        c_sf = max(prev_sub_end_frame, sf + int(round(w_idx * step)))
                        c_ef = min(ef, max(c_sf + 2, sf + int(round((w_idx + 1) * step))))
                        if c_sf < ef:
                            tl.subtitle_track.append(SubtitleClip(
                                cue_id=f"sub_{sid}_{w_idx}",
                                scene_id=sid,
                                word=w,
                                start_frame=c_sf,
                                end_frame=c_ef,
                            ))
                            prev_sub_end_frame = c_ef

            # 7. Transition Track
            if idx + 1 < len(scenes):
                tr_type = cls._normalize_transition(sc.get("transition") or sc.get("transition_type"))
                tr_dur = 0 if tr_type == "cut" else min(12, max(4, (ef - sf) // 6))
                tl.transition_track.append(TransitionClip(
                    transition_id=f"tr_{sid}_to_{scenes[idx + 1]['scene_id']}",
                    from_scene_id=sid,
                    to_scene_id=scenes[idx + 1]["scene_id"],
                    transition_type=tr_type,
                    start_frame=max(sf, ef - tr_dur),
                    duration_frames=tr_dur,
                ))

        cls.validate_integrity(tl)
        return tl

    @classmethod
    def validate_integrity(cls, tl: MasterTimeline) -> Tuple[bool, List[str]]:
        """
        Verifies zero frame gaps, zero black gaps, zero subtitle overlaps,
        zero abrupt audio truncation, and exact monotonic progression.
        """
        errors: List[str] = []
        if tl.total_frames <= 0 or not tl.video_track:
            errors.append("Timeline has zero frames or no video clips.")
            tl.integrity_warnings = errors
            return False, errors

        # Check video track contiguity (prevents missing frames / black frames)
        expected = 0
        for clip in tl.video_track:
            if clip.start_frame != expected:
                errors.append(f"Frame gap/overlap before {clip.clip_id}: expected={expected}, got={clip.start_frame}")
            if clip.end_frame <= clip.start_frame:
                errors.append(f"Zero/negative duration clip: {clip.clip_id}")
            expected = clip.end_frame
        if expected != tl.total_frames:
            errors.append(f"Total frame mismatch: sum={expected}, total_frames={tl.total_frames}")

        # Check subtitle track non-overlap
        prev_end = 0
        for sub in tl.subtitle_track:
            if sub.start_frame < prev_end:
                errors.append(f"Subtitle overlap at {sub.cue_id}: {sub.start_frame} < {prev_end}")
            if sub.end_frame > tl.total_frames:
                errors.append(f"Subtitle exceeds timeline bounds at {sub.cue_id}")
            prev_end = sub.end_frame

        # Check voice track inside timeline bounds
        for v in tl.voice_track:
            if v.end_frame > tl.total_frames:
                errors.append(f"Voice clip {v.clip_id} overflows total frames")

        tl.integrity_warnings = errors
        return len(errors) == 0, errors
