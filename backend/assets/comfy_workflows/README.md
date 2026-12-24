# ComfyUI Workflow Templates — Engine V7 Phase 3B

Thư mục này chứa **template tham chiếu** cho `ComfyAssetProvider`, KHÔNG phải model hay
workflow đã chạy live. Provider dùng HTTP client stdlib (`urllib`) gọi ComfyUI Server API:

1. `POST {COMFYUI_BASE_URL}/prompt` với API-format workflow đã patch tham số.
2. Poll `GET {COMFYUI_BASE_URL}/history/{prompt_id}` đến khi có `outputs` (timeout + retry giới hạn).
3. Tải output từ `/view?filename=...` hoặc URL trả trong response, có giới hạn dung lượng.
4. Validate PNG/RGBA/GLB bằng `validate_asset_artifact` trước khi lưu vào `AssetCache`.

Không có fallback hộp vàng/khối giả: thiếu config, offline, timeout, workflow thiếu, output lỗi
đều trả `status="missing"` + warning có cấu trúc (ghi vào `manifest.json` và `06_qa_report.json`).

## Env

| Env | Ý nghĩa |
| --- | --- |
| `ASSET_PROVIDER=comfyui` | Bật `ComfyAssetProvider` (mặc định/`disabled` → `DisabledAssetProvider`) |
| `COMFYUI_BASE_URL` | URL ComfyUI local/GPU server hoặc Comfy Cloud/Platform (VD `http://127.0.0.1:8188`) |
| `COMFYUI_API_KEY` | Tùy chọn — gửi `Authorization: Bearer <key>` cho cùng origin |
| `COMFYUI_WORKFLOW_DIR` | Thư mục chứa workflow JSON + mapping (mặc định thư mục này) |
| `COMFYUI_TIMEOUT_SEC` | Tổng ngân sách timeout submit + poll + tải output (mặc định 120s) |
| `COMFYUI_OFFLINE=1` | Chặn mọi network call (CI/test) — luôn trả `missing` |
| `COMFYUI_WORKFLOWS` | Map tùy chọn dạng JSON hoặc `bg_plate=file.json,prop_25d=file2.json` |
| `COMFYUI_LICENSE_NOTE` | Ghi chú nguồn/bản quyền lưu cùng provenance của asset |
| `COMFYUI_POLL_INTERVAL_SEC`, `COMFYUI_MAX_RETRIES`, `COMFYUI_MAX_DOWNLOAD_MB` | Tinh chỉnh poll/retry/giới hạn tải |

Alias cũ `V7_ASSET_PROVIDER`, `V7_COMFYUI_*` vẫn được hỗ trợ. Mặc định theo loại asset:
`bg_plate.template.json`, `prop_25d.template.json`, `hero_glb.template.json`.

## Xuất workflow thật từ ComfyUI (API JSON)

1. Trong ComfyUI: bật **Settings → Dev mode Options** (hoặc bản có nút **Save (API Format)**).
2. Dựng workflow thật (checkpoint, sampler, Depth Anything 3 / BiRefNet / SAM 3.1 / Hunyuan3D 2.1).
3. Bấm **Save (API Format)** để xuất JSON dạng `{ "<node_id>": { "class_type": "...", "inputs": {...} } }`.
4. Thả file JSON vào `COMFYUI_WORKFLOW_DIR` (hoặc đặt tên đúng `bg_plate.json`, `prop_25d.json`, `hero_glb.json`)
   rồi khai báo node mapping. Có 3 cách:
   - **Wrapper** (giống template trong thư mục này):
     ```json
     {
       "workflow": { "...API JSON export..." : {} },
       "mapping": {
         "prompt": { "node_id": "6", "input": "text" },
         "negative_prompt": { "node_id": "7", "input": "text" },
         "width": { "node_id": "5", "input": "width" },
         "height": { "node_id": "5", "input": "height" },
         "seed": { "node_id": "3", "input": "seed" },
         "filename_prefix": { "node_id": "9", "input": "filename_prefix" }
       },
       "outputs": {
         "artifact": { "node_id": "9", "output": "images" },
         "depth": { "node_id": "12", "output": "images" }
       }
     }
     ```
   - **Raw API JSON + metadata**: giữ nguyên file export, thêm key `_v7_mapping` / `_v7_outputs`
     (các key bắt đầu bằng `_` sẽ được lược bỏ trước khi gửi `/prompt`).
   - **Companion mapping**: đặt cạnh file workflow là `<tên>.mapping.json` (VD `bg_plate.mapping.json`
     hoặc `bg_plate.template.mapping.json`) với `{ "mapping": {...}, "outputs": {...} }`.

`mapping` hỗ trợ dạng `{"node_id": "6", "input": "text"}`, list nhiều binding, hoặc chuỗi `"6.text"`.
Không có mapping rõ thì provider tự dò tối thiểu `text/prompt`, `width`, `height`, `seed`, `filename_prefix`
cho file raw API JSON; nên khai báo tường minh khi chạy live.

### Trường động hỗ trợ khi patch

- `prompt` ← `request.prompt`; `negative_prompt`, `steps`, `cfg`, `width`, `height`, `seed`,
  `filename_prefix`, `depth_filename_prefix`, hoặc key bất kỳ trong `request.metadata`
  (kể cả `metadata.params`).
- `width`/`height` ưu tiên `request.width`/`request.height`; `seed` lấy `metadata.seed`
  hoặc sinh deterministic từ cache key; `filename_prefix` lấy `metadata.filename_prefix`
  hoặc `v7_<asset_type>_<asset_id>`.

### Output mapping

- `outputs.artifact` → `{ "node_id": "...", "output": "images|glb|files", "filename": "optional substring" }`.
- `outputs.depth` (chỉ `bg_plate`, tùy chọn) → node SaveImage của Depth Anything 3; nếu có file depth
  hợp lệ, provider trả `depth_map_path` + metadata `depth_path` / `depthMapChecksum`.
- `hero_glb` phải là file `.glb` bắt đầu bằng magic `glTF`; `prop_25d` phải là PNG có alpha channel;
  `bg_plate` phải là PNG hợp lệ.

## Ghi chú template

- `bg_plate.template.json`: 9:16 (768×1344) + slot Depth Anything 3.
- `prop_25d.template.json`: prop image + slot tách nền BiRefNet/SAM 3.1 (RGBA PNG).
- `hero_glb.template.json`: slot xuất `.glb` Hunyuan3D 2.1 (tùy chọn).
- Tên node/model trong template chỉ là placeholder tham chiếu — thay bằng node thật từ workflow
  export của bạn và cập nhật `node_id` trong `mapping`/`outputs`.
