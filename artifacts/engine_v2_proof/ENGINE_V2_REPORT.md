# Engine V2 Chặng 3 — Báo Cáo Nghiệm Thu (Test A · Test B · Test C)

**Branch:** `feat/ricks-clips-25d-engine`  
**Định hướng:** 100% Thuần Code 2.5D (Three.js + Procedural Geometry + Layered SVG/Canvas, **KHÔNG dùng AI tạo ảnh**)  
**Live Web Route:** `/studio-25d`  
**Verification Script:** `scripts/verify_engine_v2_e2e.py`

---

## 1. Các Nâng Cấp Chặng 3 Đã Triển Khai

1. **Universal Parametric Stage + Layered 2.5D SVG Diorama (`diorama_builder.py`, `WorldBuilder.ts`, `storyboardV2.ts`, `director_v2.py`):**
   - Giữ toàn bộ các thế giới 3D chuyên biệt (`village_wooden_house`, `ancestral_altar`, `highway_traffic`, `car_interior`, `office_balcony`, `ocean_ship`, `courtroom`, `historical_hall`, `science_lab`, `canyon_rail`, `dark_forest`, `city_street`).
   - Với **mọi bối cảnh lạ ngoài danh sách** (VD: Phòng cấp cứu lúc 3h sáng, Kim Tự Tháp Ai Cập, quán ăn, lớp học, tàu ngầm...), tự động dựng **Universal Stage** (5 vỏ không gian gốc: `indoor_room`, `street_exterior`, `open_nature`, `water_vessel`, `vehicle_cabin`) kết hợp **4 lớp SVG `dioramaLayers[]` ở các độ sâu Z thực** (`far_backdrop` z=-10, `mid_architecture` z=-5.5, `set_props` z=-2.5, `foreground_frame` z=+1.5) raster hóa 1024px cho hiệu ứng 3D parallax thật — tuyệt đối không fallback sai về văn phòng/cao ốc.
   - **Khử vỡ hạt Skybox:** Thay skybox canvas cũ bằng **GLSL Shader Gradient Sky** mượt 3 tầng + sao/mặt trời procedural.
   - **Đồ họa giao thông & ban đêm:** Nâng cấp xe 3D có kính chắn gió vát, bánh xe tròn, đèn pha trắng & đèn phanh/hậu đỏ phát sáng (`emissive`); biển báo cao tốc `highway_sign` hiển thị chữ động từ kịch bản (`CAO TỐC · SÓNG MA 80 KM/H`); bỏ thanh đen che giữa số ở `flip_counter_board`; thêm đồng hồ tốc độ 3D `speedometer` có kim quay (`needle_sweep`); tăng ánh sáng trăng xanh lạnh cho cảnh đêm để thấy rõ vân gỗ và khe cửa.

2. **Giải Phẫu Nhân Vật, Đạo Cụ Cầm Tay & Z-Depth Occlusion (`CharacterRig25D.ts`):**
   - Bổ sung khối hông/quần (`drawPelvisBlockCanvas`) nối khít tuyệt đối đáy áo với 2 khớp hông (**0px khe hở** ở mọi tư thế `idle`, `walk`, `sit`, `drive`, `startled`).
   - Tư thế `drive` đặt 2 tay vươn thẳng về phía trước nắm vành vô lăng (10h–2h), ẩn hoàn toàn phần chân dưới hông khi ngồi trong cabin (`isSeatedAttached`) để không bao giờ xuyên cửa hay nổi đè lên trước vô lăng.
   - Đạo cụ treo (`lantern`) tự xoay ngược góc khớp tay để luôn rủ thẳng đứng theo trọng lực; không sao chép đạo cụ giữa các nhân vật (Minh không cầm đèn của Bà Lão; Bác sĩ Hải đeo `customPropSvg` ống nghe, Y tá Linh cầm máy tính bảng).

3. **Chống Bay Vào Void & Đa Dạng Góc Máy (`CameraDirector.ts`):**
   - Cấm tuyệt đối `smooth_fly_pan` bay qua khoảng trống giữa 2 zone cách xa nhau: tự động dùng **in-zone `whip_pan` match-cut 0.18s** (lia ngang tại zone cũ → cắt đúng đỉnh motion blur → hãm vào zone mới), đảm bảo **0 frame void**.
   - Khóa camera đối thoại (`speech.mode === 'dialogue'`) luôn đóng khung rõ mặt đúng nhân vật nói (`lipSyncTargetId`), tránh dí sát tường bằng giới hạn ngang trong zone, và tự động luân phiên góc máy.

4. **Biên Đạo Diễn Viên Tổng Quát & Dual-Mode Script Parser (`director_v2.py`, `diorama_builder.py`, `StoryStudio25DPage.tsx`):**
   - Sắp xếp dàn nhân vật theo thứ tự xuất hiện đầu tiên trong kịch bản (`firstAppearanceByChar`) để **không bao giờ spawn sớm nhân vật phụ** trước beat giới thiệu họ; giữ tính liên tục `zoneId` giữa các beat; không đặt người đi bộ giữa làn cao tốc.
   - Hỗ trợ nhập liệu **Dual-Mode**: văn xuôi tự do HOẶC 4 thẻ `[BỐI CẢNH]:`, `[NHÂN VẬT]:`, `[KỂ]:`, `[THOẠI - Tên]:` + `(Hình: ... | SFX: ...)` kèm thanh **"Hướng dẫn thẻ"** và nút **"Chèn mẫu kịch bản chuẩn"** ngay trên `/studio-25d`.

---

## 2. Kết Quả Nghiệm Thu Thực Tế (Test A · Test B · Test C)

- **Frontend build (`cd frontend && npm run build`):** **0 lỗi** (`tsc -b && vite build`).
- **Backend pytest (`pytest backend/tests/ -q`):** **136/136 passed** (bao gồm bộ test mới `test_engine_v2_stage3.py`).

| Chỉ số kiểm thử | Test A — Truyện Ma Dân Gian VN | Test B — Sóng Ma Giao Thông | Test C — Phòng Cấp Cứu 3h Sáng (2.5D Diorama · Thẻ chuẩn) |
|---|---|---|---|
| **Số Visual Beats** | **25 beats** (`slow_dread`) | **33 beats** (`fast_viral`) | **21 beats** (`balanced`, tagged parser) |
| **Thời lượng / Frames** | **77.10s** (`2,313 frames`) | **83.83s** (`2,515 frames`) | **40.13s** (`1,204 frames`) |
| **Zones 3D / Diorama** | 3 zones (`village_wooden_house`, `ancestral_altar`, `dark_forest`) | 4 zones (`highway_traffic`, `car_interior`, `city_street`, `office_balcony`) | **2 `universal_diorama` zones** (4 lớp SVG parallax: giường bệnh, ECG `142 BPM`, tủ thuốc, rèm xanh, đồng hồ 3h) |
| **Cast & Đạo cụ riêng** | `Minh` (`casual_street`, `none`) · `Bà Lão` (`traditional_ao_ba_ba`, `lantern`) | `Tài Xế` (`casual_street` + mũ) · `Chuyên gia` (`casual_street` + kính) | `Bác sĩ Hải` (`lab_coat` + SVG `stethoscope`) · `Y tá Linh` (`casual_street` + `tablet`) |
| **Narrator / Dialogue** | 21 Narrator / 4 Dialogue | 31 Narrator / 2 Dialogue | 13 Narrator / 8 Dialogue |
| **Vi phạm Narrator nhép miệng** | **0** | **0** | **0** |
| **TTS Engine** | `edge_tts_neural` (locked) | `edge_tts_neural` (locked) | `edge_tts_neural` (locked) |
| **WebCodecs Export & RAM** | **28.73s** · `70.62 MB` · Peak **135.0 MB** | **32.24s** · `76.59 MB` · Peak **144.8 MB** | **15.13s** · `36.88 MB` · Peak **98.5 MB** |

---

## 3. Kiểm Tra 5 Tiêu Chí Trên Khung Hình Thực Tế

- [x] **0 lỗi chân lơ lửng / đạo cụ xoay ngang / xuyên lan can:** Đã kiểm chứng trên `testA_horror_dialogue_mouth_open.png` (đèn lồng Bà Lão rủ thẳng đứng theo trọng lực), `testB_traffic_dialogue_mouth_open.png` (Tài xế ngồi gọn sau vô lăng, chân ẩn sạch dưới taplo), `testC_er_diorama_narrator_mouth_closed.png` (khối hông/quần liền khít 0px khe hở).
- [x] **0 frame camera bay ra void / đâm sát tường / mất người:** Chuyển zone dùng `whip_pan` match-cut 0.18s trong zone; `testA`, `testB`, `testC` contact sheets sạch hoàn toàn vùng void.
- [x] **100% beat dialogue đóng khung rõ mặt đúng người nói:** `Bà Lão` (`testA_horror_dialogue_mouth_open.png`), `Tài Xế` (`testB_traffic_dialogue_mouth_open.png`), `Bác sĩ Hải` & `Y tá Linh` (`testC_er_diorama_contact_sheet.png`) đều đóng khung rõ mặt & khẩu hình RMS lip-sync.
- [x] **0 lỗi spawn thừa nhân vật hoặc teleport vô lý:** Bà Lão không xuất hiện ở Beat 1–12 trước khi được giới thiệu; không có người đi bộ trên cao tốc; Test A không teleport ra rừng rồi quay lại nhà; Test C giữ các beat cấp cứu ở `zone_er_main` rồi mới sang `zone_er_corridor` cuối truyện.
- [x] **Bầu trời mượt không vỡ hạt & Test C dựng đúng bằng 2.5D Diorama SVG nhiều lớp có parallax:** GLSL Gradient Sky mượt trên Test B; Test C hiển thị đầy đủ 4 lớp SVG phòng cấp cứu 3h sáng + máy đo nhịp tim `142 BPM` + bảng đếm `CA CẤP CỨU 3H` thuần code 100%.
