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

/**
 * Returns Backend API origin (`http://localhost:8000` or `http://127.0.0.1:8000` during Vite dev on :5173,
 * or `VITE_API_BASE_URL` if configured) so `<video>` Range streaming & cross-port downloads NEVER stall on Vite proxy!
 */
export function getApiBaseUrl(): string {
  const envBase = (import.meta as any)?.env?.VITE_API_BASE_URL;
  if (typeof envBase === 'string' && envBase.trim()) {
    return envBase.trim().replace(/\/+$/, '');
  }
  if (typeof window !== 'undefined' && window.location) {
    const port = window.location.port;
    const host = window.location.hostname || 'localhost';
    if (port === '5173' || port === '3000') {
      return `http://${host}:8000`;
    }
    return window.location.origin;
  }
  return 'http://localhost:8000';
}

/**
 * Normalizes any backend relative path (`/api/...`, `/static/...`, `/outputs/...`) with `API_BASE_URL`
 * and optional `?t=<timestamp>` cache-buster so `<video>` never replays stale/broken cached media.
 */
export function resolveApiUrl(rawUrl: string | null | undefined, bustCache = false): string {
  const s = String(rawUrl || '').trim();
  if (!s) return '';
  if (s.startsWith('blob:') || s.startsWith('data:')) return s;
  let full = s;
  if (!/^https?:\/\//i.test(s)) {
    const base = getApiBaseUrl();
    full = s.startsWith('/') ? `${base}${s}` : `${base}/${s}`;
  }
  if (bustCache) {
    const sep = full.includes('?') ? '&' : '?';
    full = `${full}${sep}t=${Date.now()}`;
  }
  return full;
}

/**
 * Triggers a guaranteed MP4 file download via `fetch(downloadUrl) -> blob -> URL.createObjectURL(blob)`
 * so cross-port `5173 -> 8000` downloads are NEVER blocked by browser `download` attribute restrictions!
 */
export async function downloadVideoViaBlob(downloadUrl: string, filename: string): Promise<void> {
  const resolved = resolveApiUrl(downloadUrl, true);
  if (!resolved) {
    throw new Error('Không có đường dẫn tải video hợp lệ.');
  }
  const resp = await fetch(resolved, { method: 'GET', cache: 'no-store' });
  if (!resp.ok) {
    throw new Error(`Không thể tải video (HTTP ${resp.status})`);
  }
  const blob = await resp.blob();
  if (!blob || blob.size < 1024) {
    throw new Error('File video tải về bị rỗng hoặc hỏng.');
  }
  const blobUrl = URL.createObjectURL(blob);
  try {
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename || 'video.mp4';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  } finally {
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
  }
}
