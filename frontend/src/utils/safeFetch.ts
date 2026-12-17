/** Safe HTTP JSON reader & shared Watermark types (prevents `Unexpected token 'I'` crashes on non-JSON 500s). */

export type WatermarkPosition = 'top_left' | 'top_right' | 'bottom_left' | 'bottom_right';
export type WatermarkStyle = 'clean_shadow' | 'glass_pill';

export interface WatermarkConfig {
  enabled: boolean;
  text: string;
  position: WatermarkPosition;
  opacity: number;
  fontSize: number;
  style: WatermarkStyle;
}

export const DEFAULT_WATERMARK: WatermarkConfig = {
  enabled: true,
  text: '@tenkenhcuaban',
  position: 'bottom_right',
  opacity: 0.72,
  fontSize: 30,
  style: 'clean_shadow',
};

export interface SafeJsonResult<T = any> {
  ok: boolean;
  status: number;
  data: T | null;
  errorMessage: string | null;
}

export async function safeReadJson<T = any>(resp: Response): Promise<SafeJsonResult<T>> {
  let raw = '';
  try {
    raw = await resp.text();
  } catch (err: any) {
    return {
      ok: false,
      status: resp.status,
      data: null,
      errorMessage: `Không đọc được phản hồi máy chủ (${resp.status}): ${err?.message || 'Lỗi mạng'}`,
    };
  }

  let parsed: any = null;
  if (raw.trim().length > 0) {
    try {
      parsed = JSON.parse(raw);
    } catch {
      const snippet = raw.replace(/\s+/g, ' ').trim().slice(0, 180);
      return {
        ok: false,
        status: resp.status,
        data: null,
        errorMessage: `Lỗi máy chủ (${resp.status}): ${snippet || 'Phản hồi không phải JSON hợp lệ'}`,
      };
    }
  }

  if (!resp.ok) {
    if (resp.status >= 500 && raw.trim().length === 0) {
      return {
        ok: false,
        status: resp.status,
        data: null,
        errorMessage: `Không kết nối được máy chủ Backend (HTTP ${resp.status} — cổng 8000 đang tắt hoặc vừa khởi động lại).`,
      };
    }
    const detail =
      (parsed && typeof parsed === 'object' && (parsed.detail || parsed.message || parsed.error)) ||
      raw.trim().slice(0, 180) ||
      `HTTP ${resp.status}`;
    return {
      ok: false,
      status: resp.status,
      data: parsed,
      errorMessage: typeof detail === 'string' ? detail : JSON.stringify(detail),
    };
  }

  return {
    ok: true,
    status: resp.status,
    data: parsed as T,
    errorMessage: null,
  };
}
