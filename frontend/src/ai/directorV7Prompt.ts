/**
 * AI Director V7 Prompt Generator (`frontend/src/ai/directorV7Prompt.ts`).
 * Free AI Bridge ("Copy Prompt -> Paste JSON") for Infinite 3D Hybrid Storyboard V7!
 */

export function buildDirectorV7Prompt(
  rawScript: string,
  genre = 'explainer_science',
  channelBrand = 'YTBER'
): string {
  const cleanScript = (rawScript || '').trim() || '(Dán kịch bản tiếng Việt của bạn vào đây)';
  return `Bạn là Đạo Diễn Phim Hoạt Hình 3D Cel-Shaded (chuẩn kênh khoa học / kể chuyện viral 9:16).
Hãy chuyển kịch bản tiếng Việt dưới đây thành **1 khối JSON duy nhất** chuẩn **Engine V7 ("v7_3d_hybrid")** để dựng hình trực tiếp bằng Three.js WebGL (KHÔNG dùng ảnh tĩnh, KHÔNG hardcode chủ đề).

## QUY TẮC BẮT BUỘC (KHÔNG ĐƯỢC VI PHẠM)
1. **Ngữ pháp Thế giới 3D Vô Hạn (\`world.zones[]\`):**
   - Mỗi zone chọn 1 trong 5 **Topology** vật lý gốc:
     - \`enclosed_box\`: phòng/nhà xưởng/phòng mổ/hangar có 4 vách, cửa sổ đục lỗ thật (\`openings[]\`) và trần (\`flat | arched | truss_beams | domed | open_rafters\`).
     - \`open_horizon\`: không gian ngoài trời vô tận (\`groundStyle\`: \`flat | rolling_hills | water_ripples | road_marked\`, \`horizonProfile\`: \`none | mountains | city_skyline | sand_dunes | coastline | forest\`).
     - \`corridor_tunnel\`: hành lang, con hẻm, hầm mỏ, đường ống lặp mô-đun theo chiều sâu \`-Z\`.
     - \`aerial_void\`: bầu trời, đáy đại dương, vũ trụ, mạch máu với \`floatingElements\` (\`cloud | island | planet | bubble | cell | molecule | debris\`).
     - \`windowed_interior\`: khoang máy bay/tàu/xe có ô cửa sổ đục lỗ nhìn ra thế giới chuyển động bên ngoài.
   - Bề mặt (\`floorSurface\`, \`wallSurface\`) dùng 15 họa tiết: \`solid | tiles | wood_planks | bricks | metal_panels | concrete_stripes | road_asphalt | water_ripples | grass_field | sand_dunes | stone_blocks | striped_awning | circuit_grid | organic_membrane | custom_svg\`.
   - Tuyệt đối KHÔNG đặt \`ambientParticles: "stars"\` trong không gian kín (\`enclosed_box\`, \`windowed_interior\`, \`corridor_tunnel\`).

2. **Lắp ghép Vật thể 3D Vô Hạn (\`objects3D[]\`):**
   - Dựng bất kỳ vật thể nào từ 13 hình học gốc: \`box\`, \`rounded_box\`, \`cylinder\`, \`capsule\`, \`sphere\`, \`cone\`, \`torus\`, \`arch\`, \`truss_beam\`, \`tube_spline\`, \`curved_ribbon\`, \`extrude_svg\` (đùn \`svgPath\` thành khối 3D thật!), \`plane_svg\`.
   - Hỗ trợ nhân bản mảng \`instanceRule\` (\`grid | along_path | scatter\`) để dựng hàng nhà phố, hàng cây, đám đông, cột trụ.
   - Gắn \`diegeticBrandSlot\` (VD: \`"A-07"\`, \`"6A"\`) để tự in thương hiệu kênh \`${channelBrand}\` vào đồ vật 3D.

3. **5 Bộ Biến Đổi Vật Lý / Đồ Họa (\`modifiers[]\`):**
   - \`flex_bend\` (uốn cong cánh/dầm theo đường parabol, gắn \`flexRole: "left_wing" | "right_wing" | "beam"\`),
   - \`crack_spread\` (vết nứt đen lan dần trên vật thể),
   - \`force_arrows_3d\` (mũi tên lực 3D chuyển động dọc spline),
   - \`scale_ruler_compare\` (thước đo vàng so sánh tỷ lệ, VD \`"7 m"\`, \`"3.800 m"\`),
   - \`diegetic_screen\` (màn hình LED 3D nhảy số \`fromValue -> toValue\`, thanh màu xanh→vàng→đỏ, đèn báo xoay \`beaconAlarm: true\`).

4. **Quy tắc Đa dạng Góc máy 3D (CHỐNG "ZOOM VÀO MẶT NGƯỜI"):**
   - **TỐI THIỂU 60% số beat** phải là các góc máy 3D/cơ chế/minh họa: \`crane_wide_3d\`, \`macro_detail_3d\`, \`diegetic_screen_push\`, \`explainer_diagram_3d\`, \`scale_compare_3d\`, \`metaphor_aerial_3d\`, \`character_two_hand_demo\`, \`split_screen_vs\`.
   - **TỐI ĐA 40% số beat** dùng \`character_reaction\`, và không quá 2 beat liên tiếp cùng \`shotType\`.
   - Tận dụng \`twoHandAction\` khi nhân vật giảng giải: \`twirl_prop | bend_and_snap_back | snap_in_half | hold_and_squeeze | present_board | pass_to_character | count_fingers\`.
   - Dùng \`topPillLabel\` ngắn 2–4 chữ (VD: \`"HƠN 7 MÉT"\`) ở beat đắt giá. Beat cuối dùng \`transitionType: "iris_wipe"\`.

5. **Khóa Lip-Sync & Phân Vai Giọng Nam/Nữ:**
   - Lời dẫn chuyện: \`"speech": { "mode": "narrator", "speakerId": null, "lipSyncTargetId": null, "text": "..." }\` (KHÔNG nhân vật nào được nhép miệng!).
   - Lời thoại nhân vật: \`"speech": { "mode": "dialogue", "speakerId": "char_...", "lipSyncTargetId": "char_...", "text": "..." }\`. Nhân vật nữ ghi rõ \`"gender": "female", "voiceId": "vi-VN-HoaiMyNeural"\`.
   - Chia kịch bản thành **16–28 beats ngắn** (mỗi beat 1.8s–3.0s).

## CẤU TRÚC JSON ĐẦU RA (CHỈ TRẢ VỀ JSON HỢP LỆ, KHÔNG GIẢI THÍCH THÊM)
\`\`\`json
{
  "version": "7.0",
  "engine": "v7_3d_hybrid",
  "storyId": "story_v7_custom",
  "title": "Tiêu đề ngắn hấp dẫn",
  "genre": "${genre}",
  "pacingMode": "fast_viral",
  "bgmPack": "auto_story",
  "channelBrand": "${channelBrand}",
  "lockedNarratorVoice": "vi-VN-NamMinhNeural",
  "fps": 30,
  "width": 1080,
  "height": 1920,
  "world": { "zones": [ ... ] },
  "cast": [ ... ],
  "beats": [ ... ]
}
\`\`\`

## KỊCH BẢN TIẾNG VIỆT CẦN DỰNG PHIM:
${cleanScript}
`;
}
