# YTBER 2.5D Hybrid Architecture Constitution (`@RicksClips3000` Style)

> **MANDATORY RULE FOR ALL FUTURE ENGINEERING SESSIONS:** Read this document before modifying any visual rendering, scene planning, character, camera, or export code in YTBER.

---

## 1. Visual Identity & Core Rules (`@RicksClips3000` 2.5D Hybrid Style)

YTBER produces short-form (`9:16`, `1080×1920`, `30 FPS`) and long-form (`16:9`, `1920×1080`, `30 FPS`) animated storytelling videos using a **2.5D Hybrid Architecture**:

1. **Real 3D Layered Worlds (Three.js / WebGL in `frontend/`):**
   - Environments are genuine 3D staged sets built with Three.js geometry, architectural depth planes, foreground occlusion framing, and spatial props.
   - **Painterly Procedural Canvas Textures:** All floors, walls, skies, foliage, and surfaces use painterly procedural HTML5 Canvas textures (`CanvasTexture`) with brushwork, grain, warm/cool color variation, and subtle edge wear—never untextured plastic flat colors or stock photographs.
   - **Motivated Colored Lighting & Colored Shadows:** Every scene uses purposeful key, fill, rim, and practical lights (e.g., moonlight cyan-indigo, tungsten amber, altar fire orange). Shadows MUST be colored (deep violet, Prussian blue, warm umber)—**pure black `#000000` shadows are prohibited**.
   - **Continuous 3D Camera Motion:** Smooth, motivated 3D camera moves (dolly-in/out, orbit, crane, tracking, rack/pull framing, low-angle/over-the-shoulder staging) that naturally create true perspective parallax across 3D depth planes.

2. **Flat 2D Ink-Outlined Cutout Characters inside 3D Space:**
   - Characters are crisp 2D hand-inked/vector-illustrated cutout planes standing physically in the 3D world as camera-facing billboard meshes (`alphaTest`, `castShadow = true`, grounded contact shadows on 3D floors).
   - **Snappy Pose & Expression Swaps (Zero AI Wobble):** Storytelling clarity comes from deliberate, snappy pose cuts, expression swaps, and clean viseme mouth swaps synchronized to spoken Vietnamese audio—**never continuous rubbery idle AI-wobble or robotic bone oscillation**.
   - Persistent character identity (fixed silhouette, ink weight, palette, costume, and facial design) is preserved across every shot.

3. **Broadcast-Tight Vietnamese Audio & Pacing:**
   - Genuine Vietnamese narration via `tts_engine.py` (VoiceStudio / Edge-TTS) with **trimmed inter-sentence silence `<= 0.18s`** so pacing stays tight and high-retention.
   - 4-bus mastered audio (`audio_mastering.py`): Voiceover priority + ducked BGM + contextual ambience + motivated SFX, normalized to `-14 LUFS` / `-1.0 dBTP`.
   - Clean, box-free kinetic subtitles anchored in the lower-third safe zone and locked to frame-exact word timestamps (`master_timeline.py`).

---

## 2. Explicit Prohibitions

- **BANNED:** Using Python, OpenCV (`cv2`), Pillow, or Matplotlib geometric drawing primitives (`cv2.circle`, `cv2.rectangle`, `cv2.line`, `cv2.fillPoly`) to render final video visuals, characters, or environments.
- **BANNED:** Static image slideshows, raw live-action footage, or photographic stock substitutes presented as animated scenes.
- **BANNED:** Pure black (`#000000`) shadow fills or unmotivated flat 2D zooms pretending to be 3D camera movement.
- **BANNED:** Fake/silent/sine-wave voiceovers or mock MP4 exports.

---

## 3. Target Hardware & Cost Budget

- **Primary Local Target:** Apple **MacBook Air M3, 8GB Unified RAM** (Chromium WebGL + WebCodecs).
- **Zero Paid APIs Required for Local Rendering:** All Three.js scene rendering, procedural painterly textures, 2D cutout rasterization, and WebCodecs MP4 muxing run locally at `$0.00` per render.
- **Strict WebGL & Memory Hygiene:**
  - Dispose every `THREE.BufferGeometry`, `THREE.Material`, `THREE.Texture`, and `WebGLRenderTarget` on scene teardown (`renderer.renderLists.dispose()`).
  - Reuse a single offscreen WebGL canvas and a single `VideoEncoder` / `AudioEncoder` pipeline with bounded backpressure queues (`webcodecsRenderer.ts`).
  - Keep texture resolutions bounded (`512×512`–`1024×1024` for procedural painterly maps, `512×1024` for 2D cutout sprites) to stay comfortably within an 8GB unified memory envelope.

---

## 4. Retained Production Infrastructure (Reuse, Do Not Rewrite)

The 2.5D visual engine plugs directly into YTBER's already-verified production backbone:
- **Vietnamese TTS:** `backend/providers/tts_engine.py`
- **4-Bus Audio Mastering & Visemes:** `backend/providers/audio_mastering.py`, `frontend/src/services/soundDesignEngine.ts`
- **Frame-Exact Master Timeline (v2.0):** `backend/providers/master_timeline.py`
- **WebCodecs Fast-Start MP4 Exporter:** `frontend/src/services/webcodecsRenderer.ts`
- **AI Director & Semantic Assets:** `backend/providers/director_engine.py`, `backend/providers/asset_discovery.py`
- **Automated 7-Category QC Gate:** `backend/services/quality_control.py`
- **Commercial Multi-User SaaS & Persistence:** `backend/services/saas_service.py`, `backend/routers/saas.py`, `backend/models/db_models.py`

---

## 5. Four-Phase 2.5D Execution Roadmap

| Phase | Objective | Concrete Exit Deliverable |
|---|---|---|
| **Phase A** | **10-Second Proof-of-Look** | Stand up Three.js 2.5D renderer in `frontend/` with one richly lit painterly 3D set, 2D ink-outlined cutout character billboards (snappy pose/expression/viseme swaps), colored shadows, continuous 3D camera motion, and WebCodecs MP4 export. Render and visually inspect a real 10s `1080×1920@30fps` MP4. |
| **Phase B** | **Modular 3D Sets & 2D Cutout Cast** | Build reusable modular 3D environment kits (horror village/corridor/room, historical mountain/bunker, science/anatomy stage, urban/office) and a composable 2D ink-outlined character cutout library supporting multi-character staging and consistent identities. |
| **Phase C** | **Paste-Script Auto-Direct & Audio Trim** | Connect raw Vietnamese screenplay pasting to AI Director 3D shot staging, automatic silence trimming (`<= 0.18s`), 4-bus `-14 LUFS` audio mastering, and frame-exact `MasterTimeline` synchronization through one-click MP4 export. |
| **Phase D** | **Storyboard Preview & Per-Scene Edit UI** | Wire live interactive Three.js 2.5D preview into the DaVinci-style timeline editor with per-scene camera, lighting, 3D set, character pose/expression, and subtitle inspection & editing. |
