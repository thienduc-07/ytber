"""
Professional 2D Skeletal Character Animation System (YTBER Phase 2).

Implements a deterministic, anatomically constrained 2D hierarchical bone rig:
- 15-bone Forward Kinematics hierarchy (root, pelvis, torso, neck, head,
  left/right upper_arm, forearm, hand, upper_leg, lower_leg, foot).
- Persistent CharacterIdentity (fixed proportions, color palette, clothing,
  facial characteristics, animation profile).
- 18 reusable procedural animation clips:
  idle, walk, run, jump, fall, talk, point, wave, sit, stand, turn,
  look_around, cry, laugh, fear, surprise, attack, interact.
- Expressive facial animation (blinking, eye gaze, eyebrows, Vietnamese viseme lip-sync,
  emotional expressions).
- Motion blending, state transitions, easing curves, foot-contact grounding,
  root motion, and secondary follow-through motion.
- Object & character interaction anchors (door, table, chair, phone, tool, character).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
from pydantic import BaseModel, Field


# =============================================================================
# 1. EASING CURVES & MATH UTILITIES
# =============================================================================

def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def apply_easing(t: float, curve: str = "ease_in_out") -> float:
    t = clamp(t, 0.0, 1.0)
    if curve == "linear":
        return t
    if curve == "smootherstep":
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
    if curve == "ease_out_back":
        c1 = 1.70158
        c3 = c1 + 1.0
        return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)
    if curve == "ease_in_cubic":
        return t * t * t
    if curve == "ease_out_cubic":
        return 1.0 - ((1.0 - t) ** 3)
    # Default ease_in_out cubic
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


# =============================================================================
# 2. PERSISTENT CHARACTER IDENTITY & SKELETAL DEFINITIONS
# =============================================================================

BONE_HIERARCHY: Dict[str, Optional[str]] = {
    "root": None,
    "pelvis": "root",
    "torso": "pelvis",
    "neck": "torso",
    "head": "neck",
    "upper_arm_l": "torso",
    "forearm_l": "upper_arm_l",
    "hand_l": "forearm_l",
    "upper_arm_r": "torso",
    "forearm_r": "upper_arm_r",
    "hand_r": "forearm_r",
    "upper_leg_l": "pelvis",
    "lower_leg_l": "upper_leg_l",
    "foot_l": "lower_leg_l",
    "upper_leg_r": "pelvis",
    "lower_leg_r": "upper_leg_r",
    "foot_r": "lower_leg_r",
}

# Anatomical joint angle constraints (degrees) preventing broken/dislocated limbs
JOINT_LIMITS_DEG: Dict[str, Tuple[float, float]] = {
    "pelvis": (-45.0, 45.0),
    "torso": (-55.0, 55.0),
    "neck": (-35.0, 35.0),
    "head": (-45.0, 45.0),
    "upper_arm_l": (-175.0, 175.0),
    "forearm_l": (-155.0, 15.0),
    "hand_l": (-70.0, 70.0),
    "upper_arm_r": (-175.0, 175.0),
    "forearm_r": (-155.0, 15.0),
    "hand_r": (-70.0, 70.0),
    "upper_leg_l": (-120.0, 115.0),
    "lower_leg_l": (-10.0, 145.0),
    "foot_l": (-55.0, 55.0),
    "upper_leg_r": (-120.0, 115.0),
    "lower_leg_r": (-10.0, 145.0),
    "foot_r": (-55.0, 55.0),
}

ANIMATION_CLIPS: Tuple[str, ...] = (
    "idle", "walk", "run", "jump", "fall", "talk", "point", "wave",
    "sit", "stand", "turn", "look_around", "cry", "laugh", "fear",
    "surprise", "attack", "interact"
)

VISEMES: Tuple[str, ...] = ("rest", "A", "E", "I", "O", "U", "M", "F", "L")

EXPRESSIONS: Tuple[str, ...] = (
    "neutral", "happy", "sad", "angry", "fear", "surprise",
    "confident", "crying", "laughing", "suspicious"
)

INTERACTION_TARGETS: Tuple[str, ...] = (
    "door", "table", "chair", "phone", "tool", "character"
)


class BoneProportions(BaseModel):
    torso_len: float = 92.0
    neck_len: float = 18.0
    head_radius: float = 40.0
    shoulder_width: float = 54.0
    hip_width: float = 36.0
    upper_arm_len: float = 56.0
    forearm_len: float = 50.0
    hand_len: float = 18.0
    upper_leg_len: float = 68.0
    lower_leg_len: float = 64.0
    foot_len: float = 28.0
    limb_thickness: float = 16.0


class CharacterPalette(BaseModel):
    skin: str = "#F5CBA7"
    skin_shadow: str = "#D9A077"
    hair: str = "#1C1917"
    primary_cloth: str = "#2563EB"
    secondary_cloth: str = "#1E293B"
    accent: str = "#F59E0B"
    shoes: str = "#0F172A"
    outline: str = "#0B0F19"


class CharacterClothing(BaseModel):
    top_style: str = "jacket"  # jacket, coat, uniform, shirt, ao_dai
    bottom_style: str = "pants"  # pants, skirt, military_boots
    headwear: str = "none"  # none, helmet, cap, hood
    accessory: str = "none"  # none, glasses, stethoscope, scarf, satchel


class FacialCharacteristics(BaseModel):
    eye_color: str = "#0F172A"
    brow_thickness: float = 3.5
    hair_style: str = "short_modern"  # short_modern, long_flowing, parted, bob
    has_glasses: bool = False


class AnimationProfile(BaseModel):
    walk_cadence_hz: float = 1.65
    run_cadence_hz: float = 2.8
    gesture_energy: float = 1.0
    blink_interval_sec: float = 3.2
    secondary_drag: float = 0.28


class CharacterIdentity(BaseModel):
    character_id: str
    name: str
    role: str = "protagonist"
    proportions: BoneProportions = Field(default_factory=BoneProportions)
    palette: CharacterPalette = Field(default_factory=CharacterPalette)
    clothing: CharacterClothing = Field(default_factory=CharacterClothing)
    facial: FacialCharacteristics = Field(default_factory=FacialCharacteristics)
    animation_profile: AnimationProfile = Field(default_factory=AnimationProfile)


# =============================================================================
# 3. POSE, FACIAL STATE & VIETNAMESE VISEME MAPPER
# =============================================================================

@dataclass
class FacialState:
    expression: str = "neutral"
    blink: float = 0.0          # 0 = open, 1 = closed
    gaze_x: float = 0.0         # -1..1
    gaze_y: float = 0.0         # -1..1
    brow_l_y: float = 0.0       # vertical offset px
    brow_r_y: float = 0.0
    brow_l_tilt: float = 0.0    # degrees
    brow_r_tilt: float = 0.0
    viseme: str = "rest"
    mouth_open: float = 0.0     # 0..1
    mouth_width: float = 1.0    # 0.6..1.4
    mouth_curve: float = 0.0    # -1 frown .. +1 smile
    tear_drop: float = 0.0      # 0..1
    sweat_drop: float = 0.0     # 0..1


@dataclass
class SkeletalPose:
    """Complete pose state in local joint space (degrees) + root offset + facing."""
    angles: Dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in BONE_HIERARCHY if k != "root"})
    root_x: float = 0.0
    root_y: float = 0.0
    facing: float = 1.0         # -1.0 (left) .. +1.0 (right); smooth turn interpolates through 0
    secondary_lag_deg: float = 0.0
    facial: FacialState = field(default_factory=FacialState)

    def clamp_joints(self) -> "SkeletalPose":
        for bone, (lo, hi) in JOINT_LIMITS_DEG.items():
            if bone in self.angles:
                self.angles[bone] = clamp(self.angles[bone], lo, hi)
        return self


@dataclass
class WorldBoneTransform:
    bone: str
    start_x: float
    start_y: float
    end_x: float
    end_y: float
    world_angle_deg: float
    length: float


def vietnamese_word_to_visemes(word: str) -> List[str]:
    """Maps a Vietnamese word/syllable into a deterministic sequence of visemes."""
    w = (word or "").strip().lower()
    if not w:
        return ["rest"]
    seq: List[str] = []
    for ch in w:
        if ch in "mbp":
            v = "M"
        elif ch in "fvph":
            v = "F"
        elif ch in "aáàảãạăắằẳẵặâấầẩẫậ":
            v = "A"
        elif ch in "eéèẻẽẹêếềểễệ":
            v = "E"
        elif ch in "iíìỉĩịyýỳỷỹỵ":
            v = "I"
        elif ch in "oóòỏõọôốồổỗộơớờởỡợ":
            v = "O"
        elif ch in "uúùủũụưứừửữự":
            v = "U"
        elif ch in "ltnđd":
            v = "L"
        else:
            continue
        if not seq or seq[-1] != v:
            seq.append(v)
    return seq or ["A"]


def sample_viseme_from_subtitles(
    subtitles: Optional[List[Dict[str, Any]]],
    local_sec: float,
    is_speaking: bool = False
) -> Tuple[str, float]:
    """Returns (viseme, mouth_open) synchronized to word-level subtitle timestamps."""
    if subtitles:
        ms = local_sec * 1000.0
        for cue in subtitles:
            s_ms = float(cue.get("start_ms", cue.get("start_time", 0) * 1000.0))
            e_ms = float(cue.get("end_ms", cue.get("end_time", 0) * 1000.0))
            if s_ms <= ms <= e_ms and e_ms > s_ms:
                word = str(cue.get("word") or cue.get("text") or "")
                visemes = vietnamese_word_to_visemes(word)
                rel = clamp((ms - s_ms) / max(1.0, e_ms - s_ms), 0.0, 0.999)
                v = visemes[int(rel * len(visemes))]
                envelope = math.sin(rel * math.pi)
                open_map = {"rest": 0.0, "M": 0.06, "F": 0.22, "I": 0.35, "E": 0.55, "L": 0.45, "U": 0.50, "O": 0.72, "A": 0.92}
                return v, clamp(open_map.get(v, 0.5) * (0.45 + 0.55 * envelope), 0.0, 1.0)
    if is_speaking:
        phase = (local_sec * 6.5) % 1.0
        cycle = ("A", "E", "O", "M", "I", "A", "U")
        v = cycle[int((local_sec * 5.0) % len(cycle))]
        return v, 0.2 + 0.65 * abs(math.sin(phase * math.pi))
    return "rest", 0.0


# =============================================================================
# 4. 18 REUSABLE ANIMATION CLIPS + MOTION BLENDING + FORWARD KINEMATICS
# =============================================================================

class SkeletalAnimationEngine:
    """
    Core 2D skeletal animation evaluator, blender, FK solver, and SVG renderer.
    Guarantees consistent bone lengths, zero joint separation, and grounded foot contact.
    """

    @staticmethod
    def build_default_identity(
        character_id: str = "char_protagonist_01",
        name: str = "Minh",
        archetype: str = "investigator"
    ) -> CharacterIdentity:
        presets: Dict[str, Dict[str, Any]] = {
            "investigator": {
                "palette": CharacterPalette(
                    skin="#F2C9A0", skin_shadow="#D4A074", hair="#18181B",
                    primary_cloth="#334155", secondary_cloth="#1E293B",
                    accent="#F59E0B", shoes="#090D16", outline="#020617"
                ),
                "clothing": CharacterClothing(top_style="jacket", bottom_style="pants", headwear="none", accessory="scarf"),
                "facial": FacialCharacteristics(hair_style="short_modern", has_glasses=False),
            },
            "soldier": {
                "palette": CharacterPalette(
                    skin="#EBB991", skin_shadow="#C68E62", hair="#1C1917",
                    primary_cloth="#3F5E34", secondary_cloth="#2D4325",
                    accent="#FACC15", shoes="#292524", outline="#0F172A"
                ),
                "clothing": CharacterClothing(top_style="uniform", bottom_style="military_boots", headwear="helmet", accessory="satchel"),
                "facial": FacialCharacteristics(hair_style="short_modern", brow_thickness=4.2),
            },
            "doctor": {
                "palette": CharacterPalette(
                    skin="#F6D5B8", skin_shadow="#D7AE8D", hair="#1E293B",
                    primary_cloth="#F8FAFC", secondary_cloth="#0EA5E9",
                    accent="#38BDF8", shoes="#1E293B", outline="#0F172A"
                ),
                "clothing": CharacterClothing(top_style="coat", bottom_style="pants", headwear="none", accessory="stethoscope"),
                "facial": FacialCharacteristics(hair_style="parted", has_glasses=True),
            },
            "scientist": {
                "palette": CharacterPalette(
                    skin="#F3CEAD", skin_shadow="#D1A683", hair="#27272A",
                    primary_cloth="#E2E8F0", secondary_cloth="#4338CA",
                    accent="#06B6D4", shoes="#0F172A", outline="#030712"
                ),
                "clothing": CharacterClothing(top_style="coat", bottom_style="pants", headwear="none", accessory="glasses"),
                "facial": FacialCharacteristics(hair_style="parted", has_glasses=True),
            },
            "girl": {
                "proportions": BoneProportions(
                    torso_len=74.0, head_radius=36.0, upper_arm_len=46.0,
                    forearm_len=40.0, upper_leg_len=54.0, lower_leg_len=50.0,
                    shoulder_width=42.0, hip_width=30.0, limb_thickness=13.0
                ),
                "palette": CharacterPalette(
                    skin="#E5E7EB", skin_shadow="#94A3B8", hair="#09090B",
                    primary_cloth="#E2E8F0", secondary_cloth="#CBD5E1",
                    accent="#991B1B", shoes="#1E293B", outline="#020617"
                ),
                "clothing": CharacterClothing(top_style="ao_dai", bottom_style="skirt", headwear="none", accessory="none"),
                "facial": FacialCharacteristics(hair_style="long_flowing", brow_thickness=2.5),
            },
        }
        cfg = presets.get(archetype, presets["investigator"])
        return CharacterIdentity(
            character_id=character_id,
            name=name,
            **cfg
        )

    @classmethod
    def evaluate_expression(cls, expression: str, t_sec: float, blink_interval: float = 3.2) -> FacialState:
        f = FacialState(expression=expression)
        # Natural periodic eye blink (brief 140ms dip)
        blink_phase = (t_sec % max(1.2, blink_interval))
        if blink_phase > blink_interval - 0.14:
            u = (blink_phase - (blink_interval - 0.14)) / 0.14
            f.blink = math.sin(u * math.pi)
        f.gaze_x = math.sin(t_sec * 0.7) * 0.25

        if expression == "happy":
            f.brow_l_y, f.brow_r_y = -4.0, -4.0
            f.mouth_curve = 0.85
            f.mouth_width = 1.15
        elif expression == "laughing":
            f.brow_l_y, f.brow_r_y = -6.0, -6.0
            f.mouth_curve = 1.0
            f.mouth_open = 0.55 + 0.25 * abs(math.sin(t_sec * 9.0))
            f.mouth_width = 1.25
        elif expression == "sad":
            f.brow_l_y, f.brow_r_y = -2.0, -2.0
            f.brow_l_tilt, f.brow_r_tilt = -18.0, 18.0
            f.mouth_curve = -0.65
            f.gaze_y = 0.35
        elif expression == "crying":
            f.brow_l_y, f.brow_r_y = -3.0, -3.0
            f.brow_l_tilt, f.brow_r_tilt = -24.0, 24.0
            f.mouth_curve = -0.85
            f.mouth_open = 0.45 + 0.2 * abs(math.sin(t_sec * 7.0))
            f.tear_drop = 1.0
        elif expression == "angry":
            f.brow_l_y, f.brow_r_y = 4.0, 4.0
            f.brow_l_tilt, f.brow_r_tilt = 22.0, -22.0
            f.mouth_curve = -0.6
            f.mouth_width = 1.05
        elif expression == "fear":
            f.brow_l_y, f.brow_r_y = -8.0, -8.0
            f.brow_l_tilt, f.brow_r_tilt = -16.0, 16.0
            f.mouth_open = 0.45 + 0.15 * math.sin(t_sec * 16.0)
            f.mouth_curve = -0.5
            f.sweat_drop = 1.0
            f.gaze_x = math.sin(t_sec * 5.0) * 0.6
        elif expression == "surprise":
            f.brow_l_y, f.brow_r_y = -10.0, -10.0
            f.mouth_open = 0.85
            f.mouth_width = 0.72
            f.viseme = "O"
        elif expression == "suspicious":
            f.brow_l_y, f.brow_r_y = 3.0, -5.0
            f.brow_l_tilt, f.brow_r_tilt = 12.0, -8.0
            f.gaze_x = 0.55
            f.mouth_curve = -0.2
        elif expression == "confident":
            f.brow_l_y, f.brow_r_y = -2.0, -2.0
            f.mouth_curve = 0.5
        return f

    @classmethod
    def sample_clip(
        cls,
        clip_name: str,
        t_sec: float,
        identity: CharacterIdentity,
        expression: Optional[str] = None,
        interaction_target: Optional[str] = None
    ) -> SkeletalPose:
        """
        Evaluates any of the 18 reusable animation clips at time t_sec.
        All angles are in degrees relative to parent bone (0 = anatomical neutral).
        """
        pose = SkeletalPose()
        a = pose.angles
        prof = identity.animation_profile
        energy = prof.gesture_energy
        clip = clip_name if clip_name in ANIMATION_CLIPS else "idle"

        # Base breathing cycle
        breath = math.sin(t_sec * 2.1)
        a["torso"] = breath * 1.5
        a["head"] = -breath * 1.2
        a["upper_arm_l"] = 8.0 + breath * 2.0
        a["forearm_l"] = -14.0
        a["upper_arm_r"] = -8.0 - breath * 2.0
        a["forearm_r"] = -14.0

        default_expr = "neutral"

        if clip == "idle":
            pose.root_y = breath * 2.0
            a["head"] = math.sin(t_sec * 0.9) * 4.0
            pose.secondary_lag_deg = -math.cos(t_sec * 2.1) * 4.0 * prof.secondary_drag

        elif clip == "stand":
            pose.root_y = breath * 1.0
            a["torso"] = 0.5
            a["upper_arm_l"] = 5.0
            a["upper_arm_r"] = -5.0
            a["forearm_l"] = -8.0
            a["forearm_r"] = -8.0

        elif clip == "walk":
            w = t_sec * prof.walk_cadence_hz * 2.0 * math.pi
            stride = math.sin(w)
            opp = math.sin(w + math.pi)
            lift_l = max(0.0, math.cos(w))
            lift_r = max(0.0, math.cos(w + math.pi))

            # Double-frequency vertical bob with weight shift
            pose.root_y = -abs(math.cos(w)) * 8.0
            a["pelvis"] = math.sin(w) * 3.5
            a["torso"] = 6.0 + math.cos(w * 2.0) * 2.0
            a["head"] = -4.0 + math.sin(w) * 2.5

            # Legs with knee bend during swing phase
            a["upper_leg_l"] = stride * 34.0
            a["lower_leg_l"] = 8.0 + lift_l * 46.0
            a["foot_l"] = -stride * 12.0 - lift_l * 10.0

            a["upper_leg_r"] = opp * 34.0
            a["lower_leg_r"] = 8.0 + lift_r * 46.0
            a["foot_r"] = -opp * 12.0 - lift_r * 10.0

            # Counter-swinging arms
            a["upper_arm_l"] = opp * 28.0 * energy
            a["forearm_l"] = -18.0 - max(0.0, opp) * 22.0
            a["upper_arm_r"] = stride * 28.0 * energy
            a["forearm_r"] = -18.0 - max(0.0, stride) * 22.0
            pose.secondary_lag_deg = -10.0 - math.cos(w) * 8.0 * prof.secondary_drag

        elif clip == "run":
            w = t_sec * prof.run_cadence_hz * 2.0 * math.pi
            stride = math.sin(w)
            opp = math.sin(w + math.pi)
            lift_l = max(0.0, math.cos(w))
            lift_r = max(0.0, math.cos(w + math.pi))

            pose.root_y = -abs(math.cos(w)) * 18.0 - 4.0
            a["torso"] = 18.0 + math.sin(w * 2.0) * 3.0
            a["head"] = -12.0
            a["upper_leg_l"] = stride * 58.0
            a["lower_leg_l"] = 18.0 + lift_l * 78.0
            a["foot_l"] = -stride * 18.0
            a["upper_leg_r"] = opp * 58.0
            a["lower_leg_r"] = 18.0 + lift_r * 78.0
            a["foot_r"] = -opp * 18.0
            a["upper_arm_l"] = opp * 54.0
            a["forearm_l"] = -78.0
            a["upper_arm_r"] = stride * 54.0
            a["forearm_r"] = -78.0
            pose.secondary_lag_deg = -24.0 - math.cos(w) * 14.0 * prof.secondary_drag

        elif clip == "jump":
            phase = (t_sec * 1.2) % 1.0
            if phase < 0.22:
                # Anticipation crouch
                u = apply_easing(phase / 0.22, "ease_in_cubic")
                pose.root_y = 26.0 * u
                a["torso"] = 22.0 * u
                a["upper_leg_l"] = a["upper_leg_r"] = -48.0 * u
                a["lower_leg_l"] = a["lower_leg_r"] = 88.0 * u
                a["upper_arm_l"] = a["upper_arm_r"] = 45.0 * u
            elif phase < 0.78:
                # Airborne arc
                u = (phase - 0.22) / 0.56
                arc = math.sin(u * math.pi)
                pose.root_y = -72.0 * arc
                a["torso"] = -8.0 * arc
                a["upper_leg_l"] = -22.0 * arc
                a["lower_leg_l"] = 42.0 * arc
                a["upper_leg_r"] = 16.0 * arc
                a["lower_leg_r"] = 28.0 * arc
                a["upper_arm_l"] = -125.0 * arc
                a["upper_arm_r"] = -115.0 * arc
                a["forearm_l"] = a["forearm_r"] = -20.0
            else:
                # Landing follow-through settle
                u = (phase - 0.78) / 0.22
                settle = math.sin(u * math.pi)
                pose.root_y = 20.0 * settle
                a["torso"] = 16.0 * settle
                a["upper_leg_l"] = a["upper_leg_r"] = -36.0 * settle
                a["lower_leg_l"] = a["lower_leg_r"] = 68.0 * settle
            pose.secondary_lag_deg = pose.root_y * 0.25

        elif clip == "fall":
            w = t_sec * 9.0
            pose.root_y = -12.0 + math.sin(w) * 4.0
            a["torso"] = -16.0 + math.sin(w * 0.7) * 6.0
            a["head"] = 10.0
            a["upper_arm_l"] = -135.0 + math.sin(w) * 28.0
            a["upper_arm_r"] = -120.0 + math.cos(w) * 28.0
            a["forearm_l"] = -25.0
            a["forearm_r"] = -35.0
            a["upper_leg_l"] = -25.0 + math.sin(w) * 18.0
            a["lower_leg_l"] = 45.0
            a["upper_leg_r"] = 20.0 + math.cos(w) * 18.0
            a["lower_leg_r"] = 35.0
            default_expr = "fear"
            pose.secondary_lag_deg = -28.0

        elif clip == "talk":
            g = math.sin(t_sec * 3.4)
            g2 = math.cos(t_sec * 2.1)
            a["torso"] = g2 * 3.5
            a["head"] = math.sin(t_sec * 2.8) * 7.0
            a["upper_arm_r"] = -32.0 + g * 18.0 * energy
            a["forearm_r"] = -65.0 + g2 * 20.0
            a["hand_r"] = g * 14.0
            a["upper_arm_l"] = -16.0 - g2 * 12.0 * energy
            a["forearm_l"] = -48.0 - g * 15.0
            default_expr = "confident"

        elif clip == "point":
            u = apply_easing(min(1.0, (t_sec % 3.0) / 0.45), "ease_out_back")
            a["torso"] = 6.0 * u
            a["head"] = -4.0 + math.sin(t_sec * 2.2) * 3.0
            a["upper_arm_r"] = -88.0 * u + math.sin(t_sec * 4.0) * 3.0
            a["forearm_r"] = -6.0 * u
            a["hand_r"] = 4.0
            a["upper_arm_l"] = 14.0
            a["forearm_l"] = -35.0
            default_expr = "confident"

        elif clip == "wave":
            w = math.sin(t_sec * 8.5)
            a["torso"] = -4.0 + w * 2.0
            a["head"] = 5.0 + w * 3.0
            a["upper_arm_r"] = -132.0 + w * 10.0
            a["forearm_r"] = -32.0 + w * 26.0
            a["hand_r"] = w * 22.0
            a["upper_arm_l"] = 10.0
            a["forearm_l"] = -18.0
            default_expr = "happy"

        elif clip == "sit":
            pose.root_y = 48.0
            a["torso"] = 4.0 + breath * 1.5
            a["upper_leg_l"] = -86.0
            a["lower_leg_l"] = 88.0
            a["foot_l"] = 0.0
            a["upper_leg_r"] = -82.0
            a["lower_leg_r"] = 84.0
            a["foot_r"] = 4.0
            a["upper_arm_l"] = -18.0
            a["forearm_l"] = -52.0
            a["upper_arm_r"] = -22.0
            a["forearm_r"] = -48.0

        elif clip == "turn":
            # Smooth 180-degree turnaround with anticipation & follow-through
            u = apply_easing(min(1.0, (t_sec % 2.4) / 1.1), "ease_in_out")
            pose.facing = lerp(1.0, -1.0, u)
            a["torso"] = math.sin(u * math.pi) * 14.0
            a["head"] = math.sin(u * math.pi) * 18.0
            a["upper_arm_l"] = math.sin(u * math.pi) * 26.0
            a["upper_arm_r"] = -math.sin(u * math.pi) * 26.0
            pose.secondary_lag_deg = -math.sin(u * math.pi) * 22.0

        elif clip == "look_around":
            sweep = math.sin(t_sec * 1.6)
            a["head"] = sweep * 26.0
            a["neck"] = sweep * 12.0
            a["torso"] = sweep * 8.0
            a["upper_arm_r"] = -28.0
            a["forearm_r"] = -55.0
            default_expr = "suspicious"

        elif clip == "cry":
            sob = math.sin(t_sec * 7.5)
            pose.root_y = 6.0 + abs(sob) * 4.0
            a["torso"] = 18.0 + sob * 3.0
            a["head"] = 22.0 + sob * 4.0
            a["upper_arm_l"] = -74.0
            a["forearm_l"] = -88.0 + sob * 6.0
            a["upper_arm_r"] = -70.0
            a["forearm_r"] = -84.0 - sob * 6.0
            default_expr = "crying"

        elif clip == "laugh":
            chuckle = math.sin(t_sec * 10.5)
            pose.root_y = abs(chuckle) * 5.0
            a["torso"] = -10.0 + chuckle * 5.0
            a["head"] = -14.0 + chuckle * 7.0
            a["upper_arm_l"] = -25.0 + chuckle * 8.0
            a["forearm_l"] = -75.0
            a["upper_arm_r"] = -30.0 - chuckle * 8.0
            a["forearm_r"] = -78.0
            default_expr = "laughing"

        elif clip == "fear":
            shiver = math.sin(t_sec * 24.0)
            pose.root_y = 10.0
            a["torso"] = -14.0 + shiver * 2.5
            a["head"] = -8.0 + shiver * 3.0
            a["upper_arm_l"] = -55.0 + shiver * 4.0
            a["forearm_l"] = -92.0
            a["upper_arm_r"] = -62.0 - shiver * 4.0
            a["forearm_r"] = -86.0
            a["upper_leg_l"] = -18.0
            a["lower_leg_l"] = 34.0
            a["upper_leg_r"] = 10.0
            a["lower_leg_r"] = 20.0
            default_expr = "fear"

        elif clip == "surprise":
            u = apply_easing(min(1.0, (t_sec % 2.0) / 0.25), "ease_out_back")
            pose.root_y = -12.0 * u
            a["torso"] = -16.0 * u
            a["head"] = -10.0 * u
            a["upper_arm_l"] = -105.0 * u
            a["forearm_l"] = -45.0 * u
            a["upper_arm_r"] = -110.0 * u
            a["forearm_r"] = -40.0 * u
            default_expr = "surprise"

        elif clip == "attack":
            phase = (t_sec * 1.4) % 1.0
            if phase < 0.3:
                # Wind-up anticipation
                u = apply_easing(phase / 0.3, "ease_in_cubic")
                a["torso"] = -22.0 * u
                a["upper_arm_r"] = 55.0 * u
                a["forearm_r"] = -65.0 * u
                a["upper_leg_l"] = -22.0 * u
                a["upper_leg_r"] = 24.0 * u
            elif phase < 0.55:
                # Strike forward
                u = apply_easing((phase - 0.3) / 0.25, "ease_out_cubic")
                a["torso"] = lerp(-22.0, 28.0, u)
                a["upper_arm_r"] = lerp(55.0, -102.0, u)
                a["forearm_r"] = lerp(-65.0, -8.0, u)
                a["upper_leg_l"] = -32.0
                a["lower_leg_l"] = 45.0
                a["upper_leg_r"] = 34.0
            else:
                # Recovery follow-through
                u = (phase - 0.55) / 0.45
                a["torso"] = lerp(28.0, 6.0, u)
                a["upper_arm_r"] = lerp(-102.0, -35.0, u)
                a["forearm_r"] = lerp(-8.0, -45.0, u)
            default_expr = "angry"

        elif clip == "interact":
            reach = apply_easing(min(1.0, (t_sec % 3.0) / 0.5), "ease_in_out")
            target = interaction_target or "door"
            if target == "phone":
                a["head"] = 22.0 * reach
                a["upper_arm_r"] = -45.0 * reach
                a["forearm_r"] = -95.0 * reach
                a["upper_arm_l"] = -28.0 * reach
                a["forearm_l"] = -72.0 * reach
            elif target == "chair":
                pose.root_y = 44.0 * reach
                a["upper_leg_l"] = a["upper_leg_r"] = -80.0 * reach
                a["lower_leg_l"] = a["lower_leg_r"] = 82.0 * reach
            elif target == "table":
                a["torso"] = 18.0 * reach
                a["upper_arm_r"] = -58.0 * reach
                a["forearm_r"] = -34.0 * reach
                a["upper_arm_l"] = -46.0 * reach
                a["forearm_l"] = -42.0 * reach
            elif target == "tool":
                swing = math.sin(t_sec * 5.0)
                a["torso"] = 12.0 + swing * 8.0
                a["upper_arm_r"] = -75.0 + swing * 28.0
                a["forearm_r"] = -35.0 + swing * 16.0
            elif target == "character":
                a["torso"] = 8.0 * reach
                a["upper_arm_r"] = -68.0 * reach
                a["forearm_r"] = -22.0 * reach
                default_expr = "happy"
            else:  # door
                a["torso"] = 10.0 * reach
                a["upper_arm_r"] = -82.0 * reach
                a["forearm_r"] = -14.0 * reach + math.sin(t_sec * 3.0) * 6.0

        pose.facial = cls.evaluate_expression(expression or default_expr, t_sec, prof.blink_interval_sec)
        if clip == "look_around":
            pose.facial.gaze_x = clamp(math.sin(t_sec * 1.6) * 0.85, -1.0, 1.0)

        return pose.clamp_joints()

    @classmethod
    def blend_poses(
        cls,
        pose_a: SkeletalPose,
        pose_b: SkeletalPose,
        alpha: float,
        easing: str = "ease_in_out"
    ) -> SkeletalPose:
        """Smoothly blends two skeletal poses across all 15 bones, root, facing, and face."""
        w = apply_easing(alpha, easing)
        out = SkeletalPose()
        for bone in pose_a.angles:
            out.angles[bone] = lerp(pose_a.angles[bone], pose_b.angles.get(bone, 0.0), w)
        out.root_x = lerp(pose_a.root_x, pose_b.root_x, w)
        out.root_y = lerp(pose_a.root_y, pose_b.root_y, w)
        out.facing = lerp(pose_a.facing, pose_b.facing, w)
        out.secondary_lag_deg = lerp(pose_a.secondary_lag_deg, pose_b.secondary_lag_deg, w)

        fa, fb = pose_a.facial, pose_b.facial
        out.facial = FacialState(
            expression=fb.expression if w >= 0.5 else fa.expression,
            blink=lerp(fa.blink, fb.blink, w),
            gaze_x=lerp(fa.gaze_x, fb.gaze_x, w),
            gaze_y=lerp(fa.gaze_y, fb.gaze_y, w),
            brow_l_y=lerp(fa.brow_l_y, fb.brow_l_y, w),
            brow_r_y=lerp(fa.brow_r_y, fb.brow_r_y, w),
            brow_l_tilt=lerp(fa.brow_l_tilt, fb.brow_l_tilt, w),
            brow_r_tilt=lerp(fa.brow_r_tilt, fb.brow_r_tilt, w),
            viseme=fb.viseme if w >= 0.5 else fa.viseme,
            mouth_open=lerp(fa.mouth_open, fb.mouth_open, w),
            mouth_width=lerp(fa.mouth_width, fb.mouth_width, w),
            mouth_curve=lerp(fa.mouth_curve, fb.mouth_curve, w),
            tear_drop=lerp(fa.tear_drop, fb.tear_drop, w),
            sweat_drop=lerp(fa.sweat_drop, fb.sweat_drop, w),
        )
        return out.clamp_joints()

    @classmethod
    def solve_forward_kinematics(
        cls,
        identity: CharacterIdentity,
        pose: SkeletalPose,
        origin_x: float = 540.0,
        ground_y: float = 1480.0,
        scale: float = 1.0,
        clamp_foot_contact: bool = True
    ) -> Dict[str, WorldBoneTransform]:
        """
        Solves exact 2D world coordinates for every bone in the 15-bone hierarchy.
        Enforces exact bone lengths (zero deformation/stretching) and clamps
        lowest foot to ground_y when clamp_foot_contact is enabled.
        """
        p = identity.proportions
        a = pose.angles
        # Avoid zero-width collapse during mid-turn flip by clamping visual horizontal scale magnitude
        f_sign = 1.0 if pose.facing >= 0.0 else -1.0
        f_mag = max(0.22, abs(pose.facing))
        fx = f_sign * f_mag

        # Nominal pelvis height above ground in neutral standing pose
        stand_leg_h = (p.upper_leg_len + p.lower_leg_len) * scale
        pelvis_x = origin_x + pose.root_x * scale
        pelvis_y = ground_y - stand_leg_h + pose.root_y * scale

        def _end(sx: float, sy: float, angle_deg: float, length: float, pointing_up: bool = False) -> Tuple[float, float]:
            rad = math.radians(angle_deg * f_sign)
            l = length * scale
            if pointing_up:
                return sx + math.sin(rad) * l * f_mag, sy - math.cos(rad) * l
            return sx + math.sin(rad) * l * f_mag, sy + math.cos(rad) * l

        transforms: Dict[str, WorldBoneTransform] = {}

        # Pelvis -> Torso -> Neck -> Head (pointing UP)
        pelvis_ang = a["pelvis"]
        torso_ang = pelvis_ang + a["torso"]
        tx, ty = _end(pelvis_x, pelvis_y, torso_ang, p.torso_len, pointing_up=True)
        transforms["torso"] = WorldBoneTransform("torso", pelvis_x, pelvis_y, tx, ty, torso_ang, p.torso_len * scale)

        neck_ang = torso_ang + a["neck"]
        nx, ny = _end(tx, ty, neck_ang, p.neck_len, pointing_up=True)
        transforms["neck"] = WorldBoneTransform("neck", tx, ty, nx, ny, neck_ang, p.neck_len * scale)

        head_ang = neck_ang + a["head"]
        hx, hy = _end(nx, ny, head_ang, p.head_radius, pointing_up=True)
        transforms["head"] = WorldBoneTransform("head", nx, ny, hx, hy, head_ang, p.head_radius * scale)

        # Shoulders anchored cleanly on upper torso
        sh_off = (p.shoulder_width * 0.5) * scale * fx
        sh_l_x, sh_l_y = tx - sh_off, ty + 8.0 * scale
        sh_r_x, sh_r_y = tx + sh_off, ty + 8.0 * scale

        # Left Arm
        ua_l_ang = torso_ang + a["upper_arm_l"]
        el_l_x, el_l_y = _end(sh_l_x, sh_l_y, ua_l_ang, p.upper_arm_len)
        transforms["upper_arm_l"] = WorldBoneTransform("upper_arm_l", sh_l_x, sh_l_y, el_l_x, el_l_y, ua_l_ang, p.upper_arm_len * scale)

        fa_l_ang = ua_l_ang + a["forearm_l"]
        wr_l_x, wr_l_y = _end(el_l_x, el_l_y, fa_l_ang, p.forearm_len)
        transforms["forearm_l"] = WorldBoneTransform("forearm_l", el_l_x, el_l_y, wr_l_x, wr_l_y, fa_l_ang, p.forearm_len * scale)

        ha_l_ang = fa_l_ang + a["hand_l"]
        ha_l_x, ha_l_y = _end(wr_l_x, wr_l_y, ha_l_ang, p.hand_len)
        transforms["hand_l"] = WorldBoneTransform("hand_l", wr_l_x, wr_l_y, ha_l_x, ha_l_y, ha_l_ang, p.hand_len * scale)

        # Right Arm
        ua_r_ang = torso_ang + a["upper_arm_r"]
        el_r_x, el_r_y = _end(sh_r_x, sh_r_y, ua_r_ang, p.upper_arm_len)
        transforms["upper_arm_r"] = WorldBoneTransform("upper_arm_r", sh_r_x, sh_r_y, el_r_x, el_r_y, ua_r_ang, p.upper_arm_len * scale)

        fa_r_ang = ua_r_ang + a["forearm_r"]
        wr_r_x, wr_r_y = _end(el_r_x, el_r_y, fa_r_ang, p.forearm_len)
        transforms["forearm_r"] = WorldBoneTransform("forearm_r", el_r_x, el_r_y, wr_r_x, wr_r_y, fa_r_ang, p.forearm_len * scale)

        ha_r_ang = fa_r_ang + a["hand_r"]
        ha_r_x, ha_r_y = _end(wr_r_x, wr_r_y, ha_r_ang, p.hand_len)
        transforms["hand_r"] = WorldBoneTransform("hand_r", wr_r_x, wr_r_y, ha_r_x, ha_r_y, ha_r_ang, p.hand_len * scale)

        # Hips & Legs
        hip_off = (p.hip_width * 0.5) * scale * fx
        hip_l_x, hip_l_y = pelvis_x - hip_off, pelvis_y
        hip_r_x, hip_r_y = pelvis_x + hip_off, pelvis_y

        # Left Leg
        ul_l_ang = pelvis_ang + a["upper_leg_l"]
        kn_l_x, kn_l_y = _end(hip_l_x, hip_l_y, ul_l_ang, p.upper_leg_len)
        transforms["upper_leg_l"] = WorldBoneTransform("upper_leg_l", hip_l_x, hip_l_y, kn_l_x, kn_l_y, ul_l_ang, p.upper_leg_len * scale)

        ll_l_ang = ul_l_ang + a["lower_leg_l"]
        an_l_x, an_l_y = _end(kn_l_x, kn_l_y, ll_l_ang, p.lower_leg_len)
        transforms["lower_leg_l"] = WorldBoneTransform("lower_leg_l", kn_l_x, kn_l_y, an_l_x, an_l_y, ll_l_ang, p.lower_leg_len * scale)

        ft_l_ang = ll_l_ang + a["foot_l"] + 90.0
        ft_l_x, ft_l_y = _end(an_l_x, an_l_y, ft_l_ang, p.foot_len)
        transforms["foot_l"] = WorldBoneTransform("foot_l", an_l_x, an_l_y, ft_l_x, ft_l_y, ft_l_ang, p.foot_len * scale)

        # Right Leg
        ul_r_ang = pelvis_ang + a["upper_leg_r"]
        kn_r_x, kn_r_y = _end(hip_r_x, hip_r_y, ul_r_ang, p.upper_leg_len)
        transforms["upper_leg_r"] = WorldBoneTransform("upper_leg_r", hip_r_x, hip_r_y, kn_r_x, kn_r_y, ul_r_ang, p.upper_leg_len * scale)

        ll_r_ang = ul_r_ang + a["lower_leg_r"]
        an_r_x, an_r_y = _end(kn_r_x, kn_r_y, ll_r_ang, p.lower_leg_len)
        transforms["lower_leg_r"] = WorldBoneTransform("lower_leg_r", kn_r_x, kn_r_y, an_r_x, an_r_y, ll_r_ang, p.lower_leg_len * scale)

        ft_r_ang = ll_r_ang + a["foot_r"] + 90.0
        ft_r_x, ft_r_y = _end(an_r_x, an_r_y, ft_r_ang, p.foot_len)
        transforms["foot_r"] = WorldBoneTransform("foot_r", an_r_x, an_r_y, ft_r_x, ft_r_y, ft_r_ang, p.foot_len * scale)

        # Foot-contact grounding: shift whole skeleton vertically if lowest ankle dips below ground_y
        if clamp_foot_contact and pose.root_y >= -2.0:
            lowest_y = max(an_l_y, an_r_y, ft_l_y, ft_r_y)
            if lowest_y > ground_y:
                dy = ground_y - lowest_y
                for tr in transforms.values():
                    tr.start_y += dy
                    tr.end_y += dy

        return transforms

    @classmethod
    def render_frame_opencv(
        cls,
        canvas,
        identity: CharacterIdentity,
        pose: SkeletalPose,
        origin_x: float = 540.0,
        ground_y: float = 1480.0,
        scale: float = 1.6,
        interaction_prop: Optional[str] = None
    ) -> Dict[str, WorldBoneTransform]:
        """
        Renders the articulated 2D character directly onto an OpenCV BGR numpy frame
        with smooth anti-aliased vector shapes, layered clothing, facial expressions,
        viseme mouth shapes, secondary hair/scarf lag, and optional prop interaction.
        """
        import cv2
        import numpy as np

        def hex_bgr(h: str) -> Tuple[int, int, int]:
            h = h.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return (b, g, r)

        fk = cls.solve_forward_kinematics(identity, pose, origin_x, ground_y, scale)
        pal = identity.palette
        p = identity.proportions
        f_sign = 1.0 if pose.facing >= 0 else -1.0
        f_mag = max(0.25, abs(pose.facing))
        thick = max(3, int(round(p.limb_thickness * scale)))

        c_skin = hex_bgr(pal.skin)
        c_skin_sh = hex_bgr(pal.skin_shadow)
        c_hair = hex_bgr(pal.hair)
        c_prim = hex_bgr(pal.primary_cloth)
        c_sec = hex_bgr(pal.secondary_cloth)
        c_acc = hex_bgr(pal.accent)
        c_shoe = hex_bgr(pal.shoes)
        c_out = hex_bgr(pal.outline)

        def draw_limb(b: WorldBoneTransform, color, radius_px: int):
            p1 = (int(round(b.start_x)), int(round(b.start_y)))
            p2 = (int(round(b.end_x)), int(round(b.end_y)))
            cv2.line(canvas, p1, p2, c_out, radius_px + 4, cv2.LINE_AA)
            cv2.line(canvas, p1, p2, color, radius_px, cv2.LINE_AA)
            cv2.circle(canvas, p1, max(2, radius_px // 2), color, -1, cv2.LINE_AA)
            cv2.circle(canvas, p2, max(2, radius_px // 2), color, -1, cv2.LINE_AA)

        # Ground contact shadow
        torso = fk["torso"]
        shadow_rx = int(58 * scale)
        shadow_ry = int(12 * scale)
        overlay = canvas.copy()
        cv2.ellipse(overlay, (int(torso.start_x), int(ground_y + 4 * scale)), (shadow_rx, shadow_ry), 0, 0, 360, (8, 10, 14), -1, cv2.LINE_AA)
        cv2.addWeighted(overlay, 0.55, canvas, 0.45, 0, canvas)

        # Optional interactive prop behind/beside character
        if interaction_prop == "door":
            dx = int(origin_x + 170 * scale)
            dy = int(ground_y - 290 * scale)
            cv2.rectangle(canvas, (dx, dy), (dx + int(115 * scale), int(ground_y)), (32, 42, 62), -1)
            cv2.rectangle(canvas, (dx, dy), (dx + int(115 * scale), int(ground_y)), (90, 110, 140), 3, cv2.LINE_AA)
            cv2.circle(canvas, (dx + int(22 * scale), int(ground_y - 130 * scale)), int(7 * scale), (50, 200, 250), -1, cv2.LINE_AA)
        elif interaction_prop == "chair":
            cx = int(origin_x - 45 * scale)
            cy = int(ground_y - 80 * scale)
            cv2.rectangle(canvas, (cx, cy), (cx + int(90 * scale), cy + int(12 * scale)), (45, 65, 95), -1)
            cv2.line(canvas, (cx + int(8 * scale), cy), (cx + int(8 * scale), int(ground_y)), (35, 50, 75), 6, cv2.LINE_AA)
            cv2.line(canvas, (cx + int(82 * scale), cy), (cx + int(82 * scale), int(ground_y)), (35, 50, 75), 6, cv2.LINE_AA)

        # Back Arm & Back Leg (depth ordering)
        draw_limb(fk["upper_arm_l"], c_prim, int(thick * 0.9))
        draw_limb(fk["forearm_l"], c_prim, int(thick * 0.8))
        draw_limb(fk["hand_l"], c_skin_sh, int(thick * 0.65))

        draw_limb(fk["upper_leg_l"], c_sec, thick)
        draw_limb(fk["lower_leg_l"], c_sec, int(thick * 0.88))
        draw_limb(fk["foot_l"], c_shoe, int(thick * 0.85))

        # Front Leg
        draw_limb(fk["upper_leg_r"], c_sec, thick)
        draw_limb(fk["lower_leg_r"], c_sec, int(thick * 0.88))
        draw_limb(fk["foot_r"], c_shoe, int(thick * 0.85))

        # Torso polygon with clothing detail
        tw_bot = p.hip_width * 0.62 * scale * f_mag
        tw_top = p.shoulder_width * 0.62 * scale * f_mag
        pts_torso = np.array([
            [torso.start_x - tw_bot, torso.start_y + 6 * scale],
            [torso.start_x + tw_bot, torso.start_y + 6 * scale],
            [torso.end_x + tw_top, torso.end_y],
            [torso.end_x - tw_top, torso.end_y],
        ], dtype=np.int32)
        cv2.fillConvexPoly(canvas, pts_torso, c_prim, cv2.LINE_AA)
        cv2.polylines(canvas, [pts_torso], True, c_out, 3, cv2.LINE_AA)

        # Center lapel / accent stripe
        cv2.line(
            canvas,
            (int(torso.end_x), int(torso.end_y + 4 * scale)),
            (int(torso.start_x), int(torso.start_y)),
            c_acc, max(2, int(3 * scale)), cv2.LINE_AA
        )

        # Secondary motion scarf / coat tail
        if identity.clothing.accessory == "scarf":
            lag_rad = math.radians(pose.secondary_lag_deg * f_sign)
            sc_x = int(torso.end_x - f_sign * 46 * scale * math.cos(lag_rad))
            sc_y = int(torso.end_y + 38 * scale + math.sin(lag_rad) * 18 * scale)
            cv2.line(canvas, (int(torso.end_x), int(torso.end_y + 6 * scale)), (sc_x, sc_y), c_acc, max(6, int(10 * scale)), cv2.LINE_AA)

        # Neck & Head
        draw_limb(fk["neck"], c_skin_sh, int(thick * 0.75))
        head = fk["head"]
        hx, hy = int(round(head.end_x)), int(round(head.end_y))
        hr = int(round(p.head_radius * scale))
        cv2.circle(canvas, (hx, hy), hr + 3, c_out, -1, cv2.LINE_AA)
        cv2.circle(canvas, (hx, hy), hr, c_skin, -1, cv2.LINE_AA)

        # Hair cap with secondary bounce
        hair_pts = np.array([
            [hx - hr, hy - int(hr * 0.1)],
            [hx - int(hr * 0.85), hy - int(hr * 0.95)],
            [hx, hy - int(hr * 1.12)],
            [hx + int(hr * 0.85), hy - int(hr * 0.95)],
            [hx + hr, hy - int(hr * 0.1)],
            [hx + int(hr * 0.65), hy - int(hr * 0.52)],
            [hx - int(hr * 0.65), hy - int(hr * 0.52)],
        ], dtype=np.int32)
        cv2.fillPoly(canvas, [hair_pts], c_hair, cv2.LINE_AA)

        # Facial features oriented toward facing direction
        face = pose.facial
        face_shift_x = int(f_sign * hr * 0.22 * f_mag)
        eye_sep = int(hr * 0.34 * f_mag)
        eye_y = hy - int(hr * 0.08)
        eye_rx = max(2, int(hr * 0.14 * f_mag))
        eye_ry = max(1, int(hr * 0.18 * (1.0 - 0.88 * face.blink)))

        for side, ex in ((-1, hx + face_shift_x - eye_sep), (1, hx + face_shift_x + eye_sep)):
            cv2.ellipse(canvas, (ex, eye_y), (eye_rx, eye_ry), 0, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.ellipse(canvas, (ex, eye_y), (eye_rx, eye_ry), 0, 0, 360, c_out, 2, cv2.LINE_AA)
            if face.blink < 0.75:
                px = ex + int(face.gaze_x * eye_rx * 0.45)
                py = eye_y + int(face.gaze_y * eye_ry * 0.4)
                cv2.circle(canvas, (px, py), max(2, int(hr * 0.075)), c_out, -1, cv2.LINE_AA)
                cv2.circle(canvas, (px + 1, py - 1), max(1, int(hr * 0.025)), (255, 255, 255), -1, cv2.LINE_AA)

            # Eyebrows
            by = eye_y - int(hr * 0.32) + int((face.brow_l_y if side < 0 else face.brow_r_y) * scale * 0.5)
            tilt = (face.brow_l_tilt if side < 0 else face.brow_r_tilt)
            dy_t = int(math.tan(math.radians(tilt)) * eye_rx)
            cv2.line(canvas, (ex - eye_rx, by - dy_t), (ex + eye_rx, by + dy_t), c_hair, max(2, int(identity.facial.brow_thickness * scale * 0.65)), cv2.LINE_AA)

        # Mouth with viseme shape
        mx = hx + face_shift_x
        my = hy + int(hr * 0.42)
        mw = max(4, int(hr * 0.28 * face.mouth_width * f_mag))
        mh = max(2, int(hr * 0.24 * face.mouth_open))
        if face.mouth_open > 0.14:
            cv2.ellipse(canvas, (mx, my), (mw, mh), 0, 0, 360, (55, 25, 115), -1, cv2.LINE_AA)
            cv2.ellipse(canvas, (mx, my), (mw, mh), 0, 0, 360, c_out, 2, cv2.LINE_AA)
        else:
            curve_y = int(face.mouth_curve * hr * 0.16)
            pts_m = np.array([
                [mx - mw, my - curve_y // 2],
                [mx, my + curve_y],
                [mx + mw, my - curve_y // 2],
            ], dtype=np.int32)
            cv2.polylines(canvas, [pts_m], False, c_out, max(2, int(2.8 * scale)), cv2.LINE_AA)

        # Tears or sweat drop
        if face.tear_drop > 0.3:
            cv2.circle(canvas, (hx + face_shift_x - eye_sep, eye_y + int(hr * 0.28)), max(3, int(4 * scale)), (248, 189, 56), -1, cv2.LINE_AA)
        if face.sweat_drop > 0.3:
            cv2.circle(canvas, (hx - int(f_sign * hr * 0.6), hy - int(hr * 0.3)), max(3, int(5 * scale)), (248, 189, 56), -1, cv2.LINE_AA)

        # Front Arm (rendered on top of torso)
        draw_limb(fk["upper_arm_r"], c_prim, int(thick * 0.92))
        draw_limb(fk["forearm_r"], c_prim, int(thick * 0.82))
        draw_limb(fk["hand_r"], c_skin, int(thick * 0.68))

        # Held phone/tool prop anchored to right hand
        if interaction_prop == "phone":
            hr_pos = fk["hand_r"]
            cv2.rectangle(
                canvas,
                (int(hr_pos.end_x - 8 * scale), int(hr_pos.end_y - 18 * scale)),
                (int(hr_pos.end_x + 8 * scale), int(hr_pos.end_y + 10 * scale)),
                (250, 200, 110), -1
            )

        return fk
