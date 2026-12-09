# Phase A Look-Dev Report — YTBER 2.5D Hybrid Engine (`@RicksClips3000` Proof-of-Look)

**Branch:** `feat/ricks-clips-25d-engine`  
**Scene:** Golden-Hour Canyon Railroad Construction Site (`10.0s`, `1080×1920`, `30 FPS`, `300` deterministic frames)  
**Interactive Preview Route:** `/preview-25d`  
**Deliverables:**
- Rendered MP4: [`ricks_demo_10s.mp4`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/ricks_demo_10s.mp4)
- 10-Frame Contact Sheet: [`contact_sheet_10s.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/contact_sheet_10s.png)
- Full-Res Stills: [`still_02s.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/still_02s.png), [`still_05s.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/still_05s.png), [`still_08s.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/still_08s.png)
- Stream Inspection: [`ffprobe.json`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseA_ricks_demo/ffprobe.json)

---

## 1. Empirical Pipeline & M3 8GB RAM Telemetry

| Metric | Measured Result |
|---|---|
| Rendering Engine | Real Three.js WebGL (`frontend/src/engine25d/`) — zero OpenCV/Python visual rendering |
| Export Pipeline | WebCodecs `VideoEncoder` (`avc1.64002a` High Profile) + `AudioEncoder` (`mp4a.40.2`) + `mp4-muxer` Fast-Start |
| Resolution / Frame Rate | `1080×1920` (`9:16`), `30.00 fps`, `300` frames (`10.00s`) |
| Render + Encode Wall Time | **2.05 seconds** on Apple M3 (8GB Unified RAM) |
| Output File Size / Bitrate | `10.87 MB` (`8.52 Mbps` H.264 video + `147 kbps` 48kHz stereo AAC audio) |
| Vietnamese Audio Mastering | Real Edge-TTS (`vi-VN-NamMinhNeural`), silences trimmed `<= 0.16s`, 4-bus mix (VO + canyon wind + ducked tension BGM + 2 SFX hits at `3.52s` & `6.52s`), `-14.09 LUFS` |
| GPU Resource Discipline | Bounded `512×512` procedural maps & `512×1024` 2D cutouts; every `VideoFrame` & `AudioData` closed immediately per frame; full `.dispose()` on unmount |

---

## 2. Visual Critique vs `@RicksClips3000` Aesthetic

### A. Lighting, Atmosphere & Colored Shadows — **Strong (8.5 / 10)**
- **What works well:** Zero `#000000` pure black shadows anywhere in the 3 stills. The golden-hour directional sun key (`#FFD08A`), twilight indigo-violet hemisphere fill (`#2C2F54`), cool canyon wall bounce (`#52589C`), and glowing practical railway lantern (`#FFAE4A`) create clear warm-vs-cool contrast. In `still_02s.png`, the lantern visibly casts a warm light pool over the Engineer's face and left canyon cliff while the right-side canyon ridge and trestle underside fall into rich plum-indigo shadow. The `THREE.FogExp2` plum dusk haze separates foreground, midground, and distant sunset horizon naturally.
- **Honest gap:** In `still_02s.png` and `still_08s.png`, the warm lantern glow sprite is strong on the canyon cliff behind Character A, and adding a subtle directional light-rim wrap on the Engineer's right shoulder/hat edge in WebGL would integrate the 2D plane into the sunset rim light even more tightly.

### B. 2D Ink Line Weight & Character Legibility at Mobile Size — **Strong (8 / 10)**
- **What works well:** Bold `#1A1614` ink outlines read unmistakably even at thumbnail size on the 10-frame contact sheet. Silhouettes are immediately distinct: surveyor cap + rolled blueprint / iron bolt + vest on the Engineer vs. bowler hat + broad burgundy overcoat + bushy mustache on the Boss.
- `still_05s.png` nails the `@RicksClips3000` comic exaggeration beat: deep crimson-to-purple face flush, popped bowler hat, angry forehead vein, unified puffy ink-outlined comic steam clouds, and clenched raised fists synced directly with the `3.52s` slam/steam SFX.
- `still_08s.png` reads cleanly at phone size: smug half-lidded eyes, cocked eyebrow, gleaming removed iron bolt (`chốt sắt`) held clearly in frame, and decisive pointing finger toward the rail.
- Zero rubbery idle AI wobble — characters stay rock-solid between crisp pose swaps and Vietnamese viseme mouth changes.
- **Honest gap:** Character bodies are currently front-facing 2D orthographic illustrations with uniform-width strokes. To match top-tier `@RicksClips3000` character polish in Phase B, we should add:
  1. Slight **3/4-angle body & head variants** (left-facing / right-facing 3/4 poses) so characters visually look toward each other across the 3D space rather than facing dead-center toward the camera lens.
  2. **Tapered, variable-width brush ink lines** and slightly softer organic cloth folds on sleeves/jackets instead of geometric straight-edge vest/coat sides.

### C. 3D Depth, World Craft & Continuous Camera Motion — **Strong (8 / 10)**
- **What works well:** Real multi-piece 3D geometry holds up smoothly under continuous camera motion: curved beveled steel I-rails catching sunset highlights, dozens of individually seated wooden sleepers with iron tie-plates, battened wooden supply crates with stenciled text (`still_05s.png` bottom-right), hooped wooden barrels, semaphore pole, wooden trestle handrails, and layered red-rock canyon cliffs.
- The 10-frame contact sheet confirms continuous 3D parallax across all 3 beats with zero static slides and zero empty transition frames.
- **Honest gaps:**
  1. **Foreground lens-edge framing in Beat 1:** After shifting the Beat 1 camera slightly left to center Character A cleanly on the gravel shoulder, the foreground stacked crates/barrel moved just outside the left/right edges of `still_02s.png`. In Phase B, foreground framing props should be anchored directly relative to the Beat 1 entry frustum edge so a weathered beam/crate silhouette clearly wipes across the lens edge during `t=0.0s–2.2s`.
  2. **Faceted canyon rock polygons:** The sculpted icosahedron cliffs show visible flat polygon facets on close-up walls (`still_02s.png` upper-left). Higher-subdivision terraced mesa geometry or smooth-shaded normals with stronger painterly normal/bump maps will remove the low-poly faceted look while staying well under M3 8GB RAM limits.
  3. **Final frame bolt margin:** On tile #10 (`t=9.5s` of the contact sheet), the Engineer's held iron bolt touches the left frame border during the tightest part of the Beat 3 dolly-in; keeping the final dolly `z` ~0.25m further back (or shifting `lookAt.x` by `-0.08`) will preserve generous safe margins through frame 299.

### D. Visual Bug Audit (Caught & Fixed During Look-Dev)
- **Z-fighting / Background bleed-through:** **NONE.** Using `transparent: false`, `alphaTest: 0.5`, `depthWrite: true`, and `customDepthMaterial` eliminated any transparency sorting artifacts or background rails bleeding through 2D cutouts. Contact shadows use `polygonOffset` with `depthWrite: false` and show zero Z-fighting.
- **Fixed during Phase A iteration:**
  1. Replaced raw square `THREE.Points` dust pixels with a soft radial golden bokeh `CanvasTexture`.
  2. Moved Character A onto the flat gravel shoulder (`x = -1.04`) so boots sit solidly beside—not intersecting—the 3D steel rail.
  3. Replaced overlapping ring outlines on Boss steam puffs with a two-pass unified outer-ink silhouette puff, and curved the Boss's raised coat sleeves to remove sharp elbow triangles.
  4. Tightened Beat 2→3 camera arc so `t=6.5s` no longer shows an empty frame between characters.
  5. Adjusted Vietnamese caption chunking and vertical anchor (`y = 80.5%`) so phrases (`PHÁT HIỆN`, `GÀO THÉT!`, `VÀO CHỐT SẮT`) stay semantically intact and clear of torso props.
- **Minor audio mastering note:** Final AAC true peak measured `-0.90 dBTP` (vs `-1.0 dBTP` target) due to AAC codec inter-sample overshoot after `-14 LUFS` loudnorm; setting FFmpeg loudnorm `TP=-1.5` in Phase B/C will guarantee strict `<= -1.0 dBTP` post-encoding.

---

## 3. Readiness Decision

Phase A proves that YTBER can render a **real Three.js painterly 3D world + flat 2D ink-outlined billboard characters + motivated colored lighting + mastered Vietnamese audio + WebCodecs 1080×1920@30fps H.264/AAC MP4** locally on an M3 8GB Mac in **2.05 seconds** at `$0.00` API cost.

**Status:** Phase A.5 Look-Dev Polish Pass completed and verified visually across all 3 full-resolution stills + 10-frame contact sheet.

---

## 4. Phase A.5 Look-Dev Polish Pass Verification

All 4 targeted visual refinements were implemented, rebuilt, re-rendered in **2.01 seconds** (`10.85 MB`, `300` frames `1080×1920@30fps` H.264 High + 48kHz stereo AAC), and verified visually in the updated stills:

1. **Organic Character Silhouettes & Zero Seam Artifacts (`cutoutCharacter.ts`):**
   - Replaced the Engineer's rigid rectangular torso and 90° shoulders with gently sloped curved shoulders, a tapered waistcoat contour, rounded sleeves extending solidly behind the torso, and pelvis/hip overlap under the vest hem — **zero white/alpha armpit or hem seam gaps** in `still_02s.png` and `still_08s.png`.
   - Upgraded the Engineer's neutral eyes (`still_02s.png`) to warm stylized oval eyes with espresso iris, relaxed upper eyelid lash arch, and dual specular catchlights.
   - Replaced the blocky T-bolt and stiff pointing hand (`still_08s.png`) with a curved forged-iron threaded hex-head rail bolt gripped by curled fingers + an expressive curved pointing hand with raised thumb and curled lower fingers.
   - Eliminated the hard vertical 50/50 shading split on the Boss's suit (`still_05s.png`), replacing it with soft curved radial painterly form-shading wrapping organically across his barrel chest and lapels.
2. **Warm Rim-Light Integration & Lantern Glow (`cutoutCharacter.ts`, `worldBuilder.ts`):**
   - Painted warm amber rim-light highlights (`#FFD08A`) along the light-facing edges of both 2D cutouts (hat crown & brim, cheek, ear, shoulders, sleeves, coat/vest, trousers) so characters sit organically inside the 3D golden-hour lighting.
   - Upgraded the practical railway lantern with an incandescent radial-gradient glowing glass texture plus dual layered additive golden bloom sprites (`still_02s.png` upper-left).
3. **Smooth Painterly Canyon Cliffs (`worldBuilder.ts`, `painterlyTextures.ts`):**
   - Replaced non-indexed `IcosahedronGeometry` (which caused hard per-triangle normal creases even with `flatShading: false`) with indexed smooth-normal sculpted `SphereGeometry` mesas + enriched multi-layered oil/gouache rock strata textures — removing sharp low-poly faceting across all 3 stills while keeping render time at `2.01s`.
4. **Distinct 58° 3D Orbit Angle in Beat 3 (`cameraRig.ts`):**
   - Orbited Beat 3 (`t = 6.5s–10.0s`) smoothly around the Engineer from `+21°` azimuth (`still_02s.png`) to `-37°` azimuth (`still_08s.png`), dramatically rotating the 3D background so the curving steel rails cross diagonally behind him, right-side sunlit cliffs fill the vista, and the Boss is visible in midground depth behind the Engineer's shoulder.

