/** Builds a topic-neutral prompt for authoring data-driven Engine V7 storyboards. */

export function buildDirectorV7Prompt(
  rawScript: string,
  genre = 'auto'
): string {
  const cleanScript = (rawScript || '').trim() || '(Dán kịch bản tiếng Việt của bạn vào đây)';
  return `Bạn là đạo diễn hoạt hình 2.5D Hybrid cho Engine V7 (v7_3d_hybrid, khung dọc 9:16).
Hãy chuyển kịch bản bên dưới thành đúng một JSON object theo schema StoryboardV7. Chỉ dùng trường và enum được Engine V7 hỗ trợ; giữ nguyên lời thoại tiếng Việt.

## Hình ảnh và đạo diễn
- Bối cảnh là 3D cel-shaded sạch, mảng màu rõ, ánh sáng/bóng đổ thống nhất. Nhân vật là cutout hoạt hình 2D viền đen rõ, tỷ lệ dễ đọc, diễn xuất biểu cảm và cầm đúng đạo cụ mà kịch bản yêu cầu.
- Chọn bối cảnh, kiến trúc, đạo cụ và focus object từ nội dung từng zone/beat. Không thêm vật thể trang trí, màn hình, thương hiệu, chữ nền hoặc tài sản thuộc chủ đề khác nếu kịch bản không yêu cầu.
- Dùng \`genre\` (hoặc \`meta.genre\` nếu nguồn có metadata) cùng \`world.zones[].palette\` và mood của lời kể để quyết định color grading, ánh sáng, màu thẻ giải thích và màu nhấn. Kinh dị dùng tối/sương/vignette khi hợp bối cảnh; lịch sử dùng grade ấm; khoa học có tương phản sáng rõ. Không ép cùng một bảng màu cho mọi câu chuyện.
- Luân phiên toàn cảnh không gian, trung cảnh nhân vật trọn người và cận cảnh vật thể/biểu cảm. Khi có người, giữ nhân vật trong vùng an toàn trung tâm, tránh cắt cụt đầu/chân hoặc vật thể chắn ống kính. Chuyển động máy êm; nhịp cắt, khoảng nghỉ và chuyển cảnh thích ứng với genre và thời lượng.
- Thể hiện sợ hãi bằng tint xanh nhạt, mồ hôi, miệng run; sốc bằng mắt mở và đồng tử nhỏ; tự tin bằng nháy mắt/nụ cười nếu beat phù hợp. Hành động và đạo cụ phải đổi theo beat.
- Khóa lip-sync: narrator chỉ làm biểu cảm/mắt/tay, không nhép miệng; chỉ nhân vật được chỉ định trong beat dialogue mới nhép miệng.
- Phụ đề ngắn theo nhịp lời nói, thường 2–4 từ, ở vùng 1/3 dưới, chữ đậm có viền dễ đọc; nhấn từ khóa bằng màu phù hợp palette và không che mặt/đạo cụ trọng tâm.
- Khi có số liệu, dùng callout hoặc infographic rõ nét, viền đậm, chữ không bị cắt. Giữ năm lịch sử ở dạng số năm, không thêm dấu phân tách hàng nghìn.

## JSON đầu ra
- Gồm metadata Engine V7, \`world.zones[]\`, \`cast[]\`, và \`beats[]\`; mỗi beat phải liên kết đúng zone, staging, camera và speech.
- Chia lời thoại thành beat ngắn theo nhịp nói và tổng thời lượng. Đặt \`genre\` theo thể loại suy ra từ kịch bản${genre === 'auto' ? '' : ` (gợi ý: ${genre})`}; chọn \`pacingMode\` nhanh cho nội dung ngắn/khoa học/hài, chậm có khoảng nghỉ cho kinh dị/kể chuyện dài, cân bằng cho các thể loại còn lại.
- Dùng đúng tên trường và enum từ schema. Không tạo schema/field mới; không rút gọn, diễn giải lại hoặc thay lời thoại bằng nhãn beat.
- Narrator: \`speech.mode="narrator"\`, \`speakerId=null\`, \`lipSyncTargetId=null\`. Dialogue: cả hai ID trỏ tới đúng nhân vật đang nói.
- Nếu input đã có \`meta.genre\`, palette, cast, zone hoặc focus object, giữ và dùng chúng làm nguồn chuẩn.

## Kịch bản cần dựng
${cleanScript}
`;
}
