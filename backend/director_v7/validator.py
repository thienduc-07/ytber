"""
Engine V7 Shot Variety Validator & 11-Rule Zero-Regression Gate (`backend/director_v7/validator.py`).

Enforces at architecture level BEFORE rendering:
  1. **Shot Variety Validator (Anti-"Zoom on Person" Rule):**
       - Flags & optionally auto-diversifies scripts where >40% of beats are pure character shots
         (`character_reaction`) instead of >=60% 3D spatial / macro / diegetic / diagram / scale / two-hand.
       - Prevents repeating the exact same `shotType` >2 consecutive beats.
  2. **Active Zone Isolation & Clean Atmosphere:**
       - `enclosed_box` / `windowed_interior` and daytime scenes cap `particleOpacity <= 0.25`
         and NEVER expose night stars indoors.
  3. **Strict Single-Instance Character Lock:**
       - Deduplicates `beat.staging[]` strictly per `characterId` so ZERO ghost clones can ever exist.
  4. **Sticky vs. Non-Sticky State Timeline (`resolve_v7_character_timeline`):**
       - Sticky: `hairStyle`, `outfitStyle`, `headgear`, and `heldPropSvg` transferred via `pass_to_character`.
       - Non-Sticky (STRICTLY resets to `none`/`normal` on beat i+1!): `faceEffect` (`sweat_drop`,
         `tear_drop`, `dizzy_stars`, `angry_vein`) and `faceTint` (`sick_green`, `pale_blue`, `blush_red`).
  5. **Headcount Auto-Sync & No-Occlusion Crowd Column (`|dx| >= 0.58m`) across all depth rows.**
  6. **SVG Sanitization, Prop Rotation Clamp (`[-12°, +12°]`), Auto-Hide (`exit_offscreen`),
       Cap Color Sync (`primaryColor` + `accentColor` emblem), Callout Title Auto-Fit & Dedupe,
       and Final Beat `iris_wipe` Default.**
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from backend.providers.director_v2 import (
    _auto_sync_beat_headcount,
    resolve_non_overlapping_crowd_positions,
)
from backend.providers.svg_prop_renderer import (
    clamp_prop_animation_rotation_deg,
    resolve_cap_colors_v6,
    sanitize_svg_markup,
)
from backend.director_v7.schemas import (
    PURE_CHARACTER_SHOT_TYPES,
    SPATIAL_MECHANISM_SHOT_TYPES,
    StoryboardV7,
    convert_v6_to_v7_storyboard,
)

_DIVERSIFY_CYCLE = (
    "crane_wide_3d",
    "macro_detail_3d",
    "diegetic_screen_push",
    "explainer_diagram_3d",
    "scale_compare_3d",
    "metaphor_aerial_3d",
    "character_two_hand_demo",
)

_FLEEING_RE = re.compile(
    r"chạy mất|chạy thoát|biến mất|rút lui|bỏ chạy|vụt mất|chạy vụt|tẩu thoát",
    flags=re.IGNORECASE,
)


def evaluate_shot_variety(beats: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Audits the Anti-"Zoom on Person" Rule:
      - `pureCharacterRatio <= 0.40` (spatial/mechanism/2-hand ratio `>= 0.60`)
      - Zero streaks of `> 2` identical consecutive `shotType`s.
    """
    total = len(beats)
    if total == 0:
        return {
            "totalBeats": 0,
            "pureCharacterBeats": 0,
            "spatialMechanismBeats": 0,
            "pureCharacterRatio": 0.0,
            "spatialRatio": 1.0,
            "spatialMechanismRatio": 1.0,
            "maxConsecutiveSameShot": 0,
            "passed": True,
            "passesVarietyRule": True,
            "warnings": [],
        }

    pure_char = 0
    spatial_mech = 0
    max_streak = 0
    cur_streak = 0
    prev_st = None
    streak_violations: List[Tuple[int, str]] = []

    for i, b in enumerate(beats):
        st = str((b.get("camera") or {}).get("shotType") or "crane_wide_3d")
        if st in PURE_CHARACTER_SHOT_TYPES:
            pure_char += 1
        elif st in SPATIAL_MECHANISM_SHOT_TYPES:
            spatial_mech += 1
        else:
            spatial_mech += 1

        if st == prev_st:
            cur_streak += 1
        else:
            cur_streak = 1
            prev_st = st
        if cur_streak > max_streak:
            max_streak = cur_streak
        if cur_streak == 3:
            streak_violations.append((i, st))

    pure_ratio = pure_char / float(total)
    spatial_ratio = spatial_mech / float(total)
    warns: List[str] = []
    if pure_ratio > 0.40 + 1e-6:
        warns.append(
            f"Shot Variety Warning: {pure_char}/{total} ({pure_ratio * 100:.0f}%) beat là góc nhân vật thuần túy (> 40% giới hạn) — "
            "cần tối thiểu 60% cảnh 3D không gian, cận cơ chế, màn hình diegetic, mũi tên lực hoặc đạo cụ 2 tay!"
        )
    for b_idx, st_name in streak_violations:
        warns.append(
            f"Shot Variety Warning: Beat #{b_idx + 1} lặp quá 2 beat liên tiếp cùng shotType '{st_name}'."
        )

    return {
        "totalBeats": total,
        "pureCharacterBeats": pure_char,
        "spatialMechanismBeats": spatial_mech,
        "pureCharacterRatio": round(pure_ratio, 3),
        "spatialRatio": round(spatial_ratio, 3),
        "spatialMechanismRatio": round(spatial_ratio, 3),
        "maxConsecutiveSameShot": max_streak,
        "passed": len(warns) == 0,
        "passesVarietyRule": len(warns) == 0,
        "warnings": warns,
    }


def resolve_v7_character_timeline(
    cast: List[Dict[str, Any]],
    beats: List[Dict[str, Any]],
) -> List[Dict[str, Dict[str, Any]]]:
    """
    Computes V7 sticky vs. non-sticky per-beat character state (Zero-Regression Rule 7.4):
      - STICKY (persists into beat i+1): `hairStyle`, `outfitStyle`, `headgear`, `customHeadgearSvg`,
        and `heldPropSvg` when transferred via `twoHandAction.kind == "pass_to_character"`.
      - NON-STICKY (STRICTLY resets to `none` / `normal` on beat i+1 unless explicitly set again!):
        `faceEffect` (`sweat_drop`, `tear_drop`, `dizzy_stars`, `angry_vein`), `faceTint` (`sick_green`, `pale_blue`, `blush_red`).
    """
    sticky: Dict[str, Dict[str, Any]] = {}
    for c in cast:
        cid = str(c.get("id") or "")
        sticky[cid] = {
            "hairStyle": c.get("hairStyle") or "short",
            "outfitStyle": c.get("outfitStyle") or "worker_vest",
            "headgear": c.get("headgear") or "none",
            "customHeadgearSvg": c.get("customHeadgearSvg"),
            "primaryColor": c.get("primaryColor") or "#1E3A5F",
            "accentColor": c.get("accentColor") or "#FACC15",
            "heldPropSvg": c.get("heldPropSvg"),
            "heldPropLabel": c.get("heldPropLabel"),
        }

    timeline: List[Dict[str, Dict[str, Any]]] = []
    for beat in beats:
        # Step 1: Start beat with ONLY sticky physical traits; reset ALL transient faceEffect/faceTint cleanly!
        snap: Dict[str, Dict[str, Any]] = {}
        for cid, st_phys in sticky.items():
            snap[cid] = {
                **st_phys,
                "faceEffect": "none",
                "faceTint": "normal",
            }

        pending_passes: List[Tuple[str, str, Optional[str], Optional[str]]] = []
        for st in beat.get("staging") or []:
            cid = str(st.get("characterId") or "")
            if cid not in sticky:
                continue
            cur = snap[cid]
            phys = sticky[cid]

            # Apply transient per-beat faceEffect & faceTint (DO NOT copy into `sticky`!)
            if st.get("faceEffect") and st.get("faceEffect") != "none":
                cur["faceEffect"] = str(st["faceEffect"])
            if st.get("faceTint") and st.get("faceTint") != "normal":
                cur["faceTint"] = str(st["faceTint"])

            ov = st.get("appearanceOverride")
            if isinstance(ov, dict):
                for k in ("hairStyle", "outfitStyle", "headgear", "customHeadgearSvg", "primaryColor"):
                    if ov.get(k) is not None:
                        phys[k] = ov[k]
                        cur[k] = ov[k]
                if ov.get("faceEffect"):
                    cur["faceEffect"] = str(ov["faceEffect"])
                if ov.get("faceTint"):
                    cur["faceTint"] = str(ov["faceTint"])

            # Check `pass_to_character` -> receiver inherits `heldPropSvg` starting next beat!
            tha = st.get("twoHandAction")
            if isinstance(tha, dict) and tha.get("kind") == "pass_to_character":
                tgt_id = str(tha.get("targetCharacterId") or "")
                if tgt_id in sticky:
                    passed_svg = tha.get("propSvg") or phys.get("heldPropSvg")
                    passed_lbl = tha.get("propLabel") or phys.get("heldPropLabel")
                    pending_passes.append((cid, tgt_id, passed_svg, passed_lbl))

        timeline.append(snap)

        # Propagate `pass_to_character` continuity forward into subsequent beats!
        for src_id, dst_id, p_svg, p_lbl in pending_passes:
            sticky[src_id]["heldPropSvg"] = None
            sticky[src_id]["heldPropLabel"] = None
            sticky[dst_id]["heldPropSvg"] = p_svg
            sticky[dst_id]["heldPropLabel"] = p_lbl

    return timeline


def resolve_active_zone_visibility_v7(
    zones: List[Dict[str, Any]],
    active_zone_id: str,
    prev_zone_id: Optional[str] = None,
    in_cross_zone_transition: bool = False,
) -> Dict[str, bool]:
    """
    Zero-Regression Rule 7.1 — Strict 100% Active Zone Isolation:
      Only `active_zone_id` is `True` (plus `prev_zone_id` strictly during cross-zone transition).
      Every other zone is strictly `False` so ZERO meshes ever bleed through gaps/windows!
    """
    vis: Dict[str, bool] = {}
    for z in zones:
        zid = str(z.get("id") or "") if isinstance(z, dict) else str(z or "")
        vis[zid] = (zid == active_zone_id) or (
            bool(in_cross_zone_transition) and bool(prev_zone_id) and zid == prev_zone_id
        )
    return vis


def validate_and_repair_v7_storyboard(
    raw_storyboard: Dict[str, Any],
    channel_brand: Optional[str] = None,
    auto_diversify_shots: bool = False,
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
    """
    Validates, sanitizes, and enforces ALL Engine V7 + 11 Zero-Regression rules.
    Accepts BOTH native V7 JSON AND legacy V2–V6 JSON (automatically adapted via `convert_v6_to_v7_storyboard`).
    Returns `(validated_dict, warnings, shot_variety_report)`.
    """
    data = copy.deepcopy(raw_storyboard)
    is_v7 = str(data.get("version") or "").startswith("7") or data.get("engine") == "v7_3d_hybrid" or any(
        isinstance(z, dict) and "topology" in z for z in ((data.get("world") or {}).get("zones") or [])
    )
    if not is_v7:
        data = convert_v6_to_v7_storyboard(data)

    if channel_brand and channel_brand.strip():
        data["channelBrand"] = channel_brand.strip()[:24]

    # Parse through Pydantic StoryboardV7 for schema normalization & defaults
    model = StoryboardV7.model_validate(data)
    sb = model.model_dump()
    warnings: List[str] = []

    zones = (sb.get("world") or {}).get("zones") or []
    if not zones:
        zones = [
            {
                "id": "zone_default",
                "name": "Không gian 3D mặc định",
                "topology": {"type": "enclosed_box"},
                "atmosphere": {},
                "objects3D": [],
                "modifiers": [],
                "ambienceBed": "warm_hearth",
            }
        ]
        sb["world"] = {"zones": zones}
        warnings.append("V7 Repair: Thiếu world.zones — đã tạo zone 3D mặc định.")

    zone_ids = set()
    zones_by_id: Dict[str, Dict[str, Any]] = {}
    for z in zones:
        zid = str(z.get("id") or "zone_1")
        zone_ids.add(zid)
        zones_by_id[zid] = z
        topo = z.get("topology") or {}
        atmo = z.get("atmosphere") or {}
        # Rule 7.1: Enclosed indoor rooms NEVER show starry night skies or harsh dust dots!
        if topo.get("type") in ("enclosed_box", "windowed_interior"):
            if atmo.get("ambientParticles") == "stars":
                atmo["ambientParticles"] = "dust"
                warnings.append(f"V7 Rule 7.1: Zone '{zid}' là phòng kín — đã đổi ambientParticles 'stars' -> 'dust'.")
            atmo["particleOpacity"] = min(0.25, float(atmo.get("particleOpacity") or 0.20))

        # Sanitize all inline SVGs inside surfaces & 3D objects
        for surf_key in ("floorSurface", "wallSurface", "ceilingSurface"):
            surf = topo.get(surf_key)
            if isinstance(surf, dict):
                if surf.get("svgMarkup"):
                    surf["svgMarkup"] = sanitize_svg_markup(surf["svgMarkup"])
                if surf.get("decalSvg"):
                    surf["decalSvg"] = sanitize_svg_markup(surf["decalSvg"])

        for obj in z.get("objects3D") or []:
            if obj.get("svgMarkup"):
                obj["svgMarkup"] = sanitize_svg_markup(obj["svgMarkup"])
            if isinstance(obj.get("svgStates"), dict):
                obj["svgStates"] = {
                    str(k): safe_v
                    for k, v in obj["svgStates"].items()
                    if (safe_v := sanitize_svg_markup(v))
                }
            for part in obj.get("parts") or []:
                if part.get("svgMarkup"):
                    part["svgMarkup"] = sanitize_svg_markup(part["svgMarkup"])
                if isinstance(part.get("surface"), dict):
                    if part["surface"].get("svgMarkup"):
                        part["surface"]["svgMarkup"] = sanitize_svg_markup(part["surface"]["svgMarkup"])
                    if part["surface"].get("decalSvg"):
                        part["surface"]["decalSvg"] = sanitize_svg_markup(part["surface"]["decalSvg"])

    cast = sb.get("cast") or []
    cast_ids = set()
    for c in cast:
        cid = str(c.get("id") or "char_1")
        cast_ids.add(cid)
        if c.get("customHeadgearSvg"):
            c["customHeadgearSvg"] = sanitize_svg_markup(c["customHeadgearSvg"])
        if c.get("customBadgeSvg"):
            c["customBadgeSvg"] = sanitize_svg_markup(c["customBadgeSvg"])
        if c.get("heldPropSvg"):
            c["heldPropSvg"] = sanitize_svg_markup(c["heldPropSvg"])
        # Rule 7.4: Cap uniform color synchronization metadata
        if c.get("headgear") == "cap":
            c["capColorsResolved"] = resolve_cap_colors_v6(c)

    default_zone_id = zones[0]["id"]
    default_char_id = cast[0]["id"] if cast else None
    beats = sb.get("beats") or []
    fps = int(sb.get("fps") or 30)
    cursor_frame = 0

    for idx, b in enumerate(beats):
        b["beatIndex"] = idx
        b["beatId"] = str(b.get("beatId") or f"beat_{idx + 1:02d}")
        if b.get("zoneId") not in zone_ids:
            b["zoneId"] = default_zone_id

        # Hard Narrator vs Dialogue Lip-Sync Lock
        sp = b.get("speech") or {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}
        mode = "dialogue" if str(sp.get("mode") or "narrator").lower() == "dialogue" else "narrator"
        if mode == "narrator":
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
        else:
            tgt = sp.get("lipSyncTargetId") or sp.get("speakerId")
            if tgt not in cast_ids:
                tgt = default_char_id
            sp["mode"] = "dialogue"
            sp["speakerId"] = tgt
            sp["lipSyncTargetId"] = tgt
        b["speech"] = sp

        # Rule 7.2: Strict Single-Instance Character Deduplication per `characterId`!
        dedup_staging: List[Dict[str, Any]] = []
        seen_cids: set[str] = set()
        for st in b.get("staging") or []:
            cid = str(st.get("characterId") or "")
            if cid not in cast_ids or cid in seen_cids:
                continue
            seen_cids.add(cid)
            tha = st.get("twoHandAction")
            if isinstance(tha, dict) and tha.get("propSvg"):
                tha["propSvg"] = sanitize_svg_markup(tha["propSvg"])
            dedup_staging.append(st)
        b["staging"] = dedup_staging

        # Rule 7.5: Headcount Auto-Sync & No-Occlusion Crowd Column (`|dx| >= 0.58m`)!
        compat_staging = [
            {"characterId": s["characterId"], "localPos": list(s.get("position") or [0.0, 0.0, 0.0])}
            for s in dedup_staging
        ]
        temp_beat_compat = {
            "speech": sp,
            "camera": {"framing": "medium_chest"},
            "staging": compat_staging,
            "crowdGroups": b.get("crowdGroups") or [],
        }
        hc_warn = _auto_sync_beat_headcount(temp_beat_compat, cast, sb.get("genre", "explainer_general"), idx)
        if hc_warn:
            warnings.append(hc_warn)
        b["crowdGroups"] = temp_beat_compat["crowdGroups"]
        resolve_non_overlapping_crowd_positions(compat_staging, b["crowdGroups"], min_dx=0.58, hero_clearance_x=0.58)
        for s_orig, s_comp in zip(dedup_staging, compat_staging):
            s_orig["position"] = s_comp["localPos"]

        # Rule 7.3: Clamp prop oscillation angles `[-12°, +12°]` & Auto-Hide fleeing entities
        for po in b.get("propOverrides") or []:
            if po.get("motion") in ("swing_use", "shake_vibrate") and po.get("rotationDeg") is not None:
                po["rotationDeg"] = clamp_prop_animation_rotation_deg(str(po["motion"]), float(po["rotationDeg"]))

        sp_txt = str(sp.get("text") or "")
        if _FLEEING_RE.search(sp_txt):
            cur_z = zones_by_id.get(b["zoneId"])
            focus_id = str((b.get("camera") or {}).get("focusTargetId") or "")
            existing_po_ids = {str(po.get("propId") or "") for po in (b.get("propOverrides") or [])}
            if cur_z:
                for obj in cur_z.get("objects3D") or []:
                    oid = str(obj.get("id") or "")
                    olow = f"{oid} {obj.get('label', '')}".lower()
                    if oid and oid != focus_id and oid not in existing_po_ids and re.search(
                        r"emu|đà điểu|bird|chim|car|xe|truck|ship|tàu|animal|dog|horse", olow
                    ):
                        b.setdefault("propOverrides", []).append({"propId": oid, "motion": "exit_offscreen"})
                        existing_po_ids.add(oid)

        # Rule 7.7: Final Beat default `iris_wipe` unless explicit `fade_black`
        is_last = idx == len(beats) - 1
        raw_tr = str(b.get("transitionType") or "").strip().lower()
        if is_last and raw_tr in ("", "none", "cut"):
            b["transitionType"] = "iris_wipe"

        # Frame cursor bookkeeping
        dur = max(0.8, min(10.0, float(b.get("durationSec") or 2.4)))
        fc = max(24, int(round(dur * fps)))
        b["startFrame"] = cursor_frame
        b["endFrame"] = cursor_frame + fc
        b["startSec"] = round(cursor_frame / float(fps), 3)
        b["endSec"] = round((cursor_frame + fc) / float(fps), 3)
        b["durationSec"] = round(fc / float(fps), 3)
        cursor_frame += fc

    # Evaluate Anti-"Zoom on Person" Shot Variety Rule!
    variety_report = evaluate_shot_variety(beats)
    warnings.extend(variety_report["warnings"])

    if auto_diversify_shots and not variety_report["passesVarietyRule"]:
        # Automatically diversify excess consecutive/pure character shots into varied 3D camera shots
        cyc_i = 0
        for i, b in enumerate(beats):
            cam = b.get("camera") or {}
            st = str(cam.get("shotType") or "crane_wide_3d")
            prev1 = str((beats[i - 1].get("camera") or {}).get("shotType") or "") if i >= 1 else ""
            prev2 = str((beats[i - 2].get("camera") or {}).get("shotType") or "") if i >= 2 else ""
            if (st in PURE_CHARACTER_SHOT_TYPES and i % 2 == 0) or (st == prev1 and st == prev2):
                cand = _DIVERSIFY_CYCLE[cyc_i % len(_DIVERSIFY_CYCLE)]
                if cand == prev1:
                    cyc_i += 1
                    cand = _DIVERSIFY_CYCLE[cyc_i % len(_DIVERSIFY_CYCLE)]
                cam["shotType"] = cand
                cyc_i += 1
        variety_report = evaluate_shot_variety(beats)

    sb["totalFrames"] = cursor_frame
    sb["totalDurationSec"] = round(cursor_frame / float(fps), 3)
    sb["characterTimeline"] = resolve_v7_character_timeline(cast, beats)
    return sb, warnings, variety_report
