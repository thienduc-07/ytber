# Engine V2 ("Rick Clips Standard") — Báo Cáo Nghiệm Thu Chặng 1 & Chặng 2

**Branch:** `feat/ricks-clips-25d-engine`  
**Live Route:** `/studio-25d` (Engine V2 mặc định, giữ tương thích ngược Import JSON V1)  
**Verification Script:** `scripts/verify_engine_v2_e2e.py` (chạy trực tiếp trên FastAPI + Vite + Chrome WebGL/WebCodecs)

---

## 1. Kiến Trúc Engine V2 Đã Triển Khai

### Chặng 1 — Schema, Two-Stage Director & Audio Lip-Sync Lock
- `frontend/src/schema/storyboardV2.ts`: Zod `StoryboardV2Schema` (có `stripNullOptionals` preprocess để chịu được `null` từ LLM/Python), `validateStoryboardSemantics()`, và bộ nâng cấp ngược `convertV1ToStoryboardV2()`.
- `backend/providers/director_v2.py` + `backend/routers/director.py`:
  - **Two-Stage Pipeline:** `/api/v1/director/v2/outline` (World Map + Cast + Beat Outline) → `/api/v1/director/v2/beats-batch` (sinh chi tiết theo lô 6–8 beats/request) → `/api/v1/director/v2/audio/stream` (SSE Streaming Neural Edge-TTS gom lô 4–5 beats/call chống rate-limit + tính RMS 30fps thật từ PCM).
  - **Xóa bỏ hoàn toàn giới hạn 13 scenes:** tự chia theo mệnh đề thành **20–35+ Visual Beats** (1.5–2.8s/beat).
  - **Semantic Validator:** chặn tự động fallback `modern_suit` / `office_balcony` / `furious_purple_steam` sai tông truyện, và đảm bảo mọi beat đối thoại luôn có nhân vật nói xuất hiện trong `staging[]`.
- `frontend/src/ai/directorPipeline.ts`: Điều phối Two-Stage Pipeline + SSE Stream Reader + `buildFreeAiDirectorPromptV2` + `importDirectorV2JsonPipeline` (hỗ trợ cả JSON V2 & V1 cũ).
- `frontend/src/engine/AudioSyncManager.ts`: **Khóa cứng Narrator Lip-Sync** (`mode === 'narrator'` ⇒ `activeLipSyncTargetId = null`, `mouthShape = 'closed'`, `rms = 0`), lái hoạt ảnh miệng 5-shape viseme bằng biên độ RMS thật cho riêng nhân vật nói, và vẽ Word-by-Word Kinetic Subtitles ở vùng an toàn 9:16.

### Chặng 2 — Persistent Multi-Zone 3D World, Articulated Rig & Continuous Camera
- `frontend/src/engine/WorldBuilder.ts`:
  - Dựng **1 Scene Graph 3D duy nhất** chứa toàn bộ `world.zones[]` tách đều 48 đơn vị dọc trục X (0 scene teardown giữa các beat, không bao giờ có công trình zone này lấn vào khung hình zone kia).
  - Hỗ trợ **12+ chủ đề tổng quát** (`village_wooden_house`, `ancestral_altar`, `highway_traffic`, `car_interior`, `city_street`, `office_balcony`, `ocean_ship`, `courtroom`, `historical_hall`, `science_lab`, `canyon_rail`, `dark_forest`, `custom_procedural`) với texture vẽ Canvas sắc nét + viền mực `#1A1614` (`addInkContourEdges`).
  - Đạo cụ vật lý có keyframe thật: `hinge_door`, `flip_counter` (bảng lật số cơ học `09 → 056 → 148 → 060`), `wheel_spin`, `chair_slide`, `oil_lamp_flicker`, `clock_hands`, `ship_pitch`, cùng các slot `attachedTo` (`driver_seat`, `behind_desk`, `on_balcony`).
- `frontend/src/engine/CharacterRig25D.ts`:
  - Rig 2.5D có khớp vai, khuỷu tay, hông, cổ ăn khớp kín (0 khe hở khi xoay), 10 loại trang phục (`traditional_ao_ba_ba`, `casual_street`, `historical_tunic`, `modern_suit`, `sailor_uniform`, `lab_coat`, `armor_uniform`, `worker_vest`, `judge_robe`, `hooded_cloak`).
  - Hỗ trợ `walk`, `drive`, `point`, `whisper`, `startled`, `work_tool`, `clutch_lantern`, `look_around`, đảo mắt theo `lookAtTarget`, chớp mắt tự nhiên, hardware Z-depth occlusion khi ngồi trong xe / sau bàn thờ, và khóa lip-sync tầng render.
- `frontend/src/engine/CameraDirector.ts` + `frontend/src/engine/RickClipsEngineV2.ts`:
  - Quỹ đạo liên hoàn `smooth_fly_pan` (cubic Bezier), `dolly_through`, `whip_pan` (kèm motion smear), `tracking_follow`, `punch_zoom` tối ưu tỷ lệ dọc 9:16 (chừa khoảng đáy cho Kinetic Subtitles).
  - Xuất deterministic WebCodecs H.264/AAC `1080×1920@30fps` MP4, quản lý RAM chặt cho M3 8GB.
- `frontend/src/pages/StoryStudio25DPage.tsx`: Đặt Engine V2 làm mặc định, hiển thị thanh tiến độ 5 bước SSE, Cast Sheet, Bản đồ Persistent Zones, và lưới Timeline Visual Beats (20–36+ beats).

---

## 2. Kết Quả Nghiệm Thu Thực Tế (Live Web `/studio-25d`)

| Chỉ số kiểm thử | Test A — Truyện Ma Dân Gian Việt Nam | Test B — Sóng Ma Giao Thông (Rick Clips) |
|---|---|---|
| **Số Visual Beats thực tế** | **25 beats** (~3.08s/beat, `slow_dread`) | **33 beats** (~2.54s/beat, `fast_viral`) |
| **Tổng thời lượng / Frames** | **77.10s** (`2,313 frames @ 30fps`) | **83.83s** (`2,515 frames @ 30fps`) |
| **Persistent 3D Zones** | **3 zones** (`village_wooden_house`, `ancestral_altar`, `dark_forest`) | **4 zones** (`highway_traffic`, `car_interior`, `city_street`, `office_balcony`) |
| **Dàn nhân vật & Trang phục** | `Bà Lão` (`traditional_ao_ba_ba`, `HoaiMyNeural`) · `Minh` (`casual_street`, `NamMinhNeural`) | `Tài Xế` (`casual_street` + mũ lưỡi trai) · `Chuyên gia` (`casual_street` + kính + tablet) |
| **Narrator vs Dialogue** | 21 Narrator / 4 Dialogue | 31 Narrator / 2 Dialogue |
| **Vi phạm Narrator nhép miệng** | **0** (100% `lipSyncTargetId=null`, RMS=0) | **0** (100% `lipSyncTargetId=null`, RMS=0) |
| **Lỗi fallback vest / cao ốc** | **0** | **0** |
| **TTS Engine** | `edge_tts_neural` (`vi-VN-NamMinhNeural` locked) | `edge_tts_neural` (`vi-VN-NamMinhNeural` locked) |
| **Thời gian render WebCodecs MP4** | **27.75s** (`70.80 MB`, `avc1.64002a`) | **28.35s** (`76.64 MB`, `avc1.64002a`) |
| **Peak JS Heap RAM (M3 8GB)** | **135.9 MB** | **144.0 MB** |
| **Độ ồn âm thanh MP4 (EBU R128)** | `-12.8 LUFS` / `-0.4 dBTP` | `-12.9 LUFS` / `-0.4 dBTP` |

---

## 3. Kiểm Tra Hình Ảnh Thực Tế & Các Đợt Tinh Chỉnh

Các khung hình xuất thực tế đã được soi trực tiếp qua contact sheets và full-res `1080×1920` stills (`artifacts/engine_v2_proof/`):
1. **Khớp nối nhân vật:** Sau đợt tinh chỉnh pivot vai/khuỷu/cổ trong `CharacterRig25D.ts`, cánh tay & cổ nhân vật ăn khớp mượt khi giơ đèn dầu, chỉ tay và lái xe, không còn khe hở khớp.
2. **Chống lơ lửng & Z-depth Occlusion:**
   - Đèn dầu trong `dark_forest` được đặt trên trụ gỗ tiếp đất (không lơ lửng); cây cối chuyển thành tán thông phân tầng có viền mực.
   - Trong `Test B`, `Tài Xế` ngồi lọt hẳn bên trong xe 3D phía sau taplo + vô lăng (Z-depth occlusion thật che thân dưới), bảng đếm số cơ học lật số thật (`09 → 056 → 148 → 060`), ban công nhìn thoáng ra skyline thành phố.
   - Đã phát hiện và khắc phục lỗi tòa nhà từ `zone_highway` đâm sang `zone_car_cabin` bằng cách tách đều các zone cách nhau **48 đơn vị dọc trục X**.
   - Đã nâng nhẹ vị trí ghế lái (`driverSlot.y = 0.50`) và khóa cứng `staging[]` cho mọi beat đối thoại trong `validate_and_repair_v2_semantics` để miệng nhân vật nói luôn nằm gọn phía trên vành vô lăng và không bao giờ bị cắt sang góc prop trong lúc đang thoại.
3. **Biên dịch & Test tự động:**
   - `cd frontend && npm run build`: **0 errors** (`tsc -b && vite build`, 2.48s).
   - `PYTHONPATH=. backend/.venv/bin/pytest backend/tests/ -q`: **132/132 passed**.

---

## 4. Artifacts Đã Xuất
- `artifacts/engine_v2_proof/testA_horror_v2.mp4` (`1080×1920@30fps`, 25 beats, 77.1s)
- `artifacts/engine_v2_proof/testB_traffic_v2.mp4` (`1080×1920@30fps`, 33 beats, 83.8s)
- `artifacts/engine_v2_proof/testA_horror_contact_sheet.png`, `testB_traffic_contact_sheet.png`
- `artifacts/engine_v2_proof/web_ui_testA_horror.png`, `web_ui_testB_traffic.png`
- `artifacts/engine_v2_proof/e2e_summary.json`
