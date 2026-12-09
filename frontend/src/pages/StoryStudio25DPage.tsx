import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Header } from '../components/layout/Header';
import { Story25DEngine, type StoryRenderProgress } from '../engine25d/Story25DEngine';
import { renderCharacterPortraitDataURL } from '../engine25d/cutoutCharacter';
import type { Story25DManifest } from '../engine25d/types25d';
import {
  Sparkles,
  RefreshCw,
  Film,
  Play,
  Pause,
  Sliders,
  Download,
  Cpu,
  Users,
  Layers,
} from 'lucide-react';

export const SCRIPT_PRESETS: Array<{
  id: string;
  label: string;
  badge: string;
  script: string;
}> = [
  {
    id: 'historical_vn',
    label: 'Lịch sử Việt Nam / Cổ trang',
    badge: 'Đại Việt 1077',
    script: `Năm 1077, ba mươi vạn quân Tống ào ạt áp sát bờ bắc sông Như Nguyệt với tham vọng nuốt trọn Đại Việt.
Thái úy Lý Thường Kiệt bình tĩnh đứng trên lầu son, trải rộng tấm bản đồ phòng tuyến dài trăm dặm.
Sứ giả triều Tống nổi điên gào thét, đe dọa san phẳng kinh thành Thăng Long nếu không đầu hàng ngay lập tức.
Quân sư Đại Việt lo lắng nhìn dòng nước xiết, bởi lương thảo quân địch vẫn còn chất đầy bên kia bờ sông.
Lý Thường Kiệt chỉ mỉm cười, chỉ tay vào hàng nghìn cọc tre vót nhọn và chiến thuyền giấu kín sau rặng lau sậy.
Giữa đêm sương mù mịt, từ trong ngôi đền cổ bên sông bỗng vang lên bài thơ thần Nam Quốc Sơn Hà hào hùng!
Quân Tống kinh hoàng rúng động, tưởng trời đất đang giáng cơn thịnh nộ xuống đại doanh của chúng.
Ngay khoảnh khắc địch rối loạn, Thái úy Lý Thường Kiệt vung kiếm phát lệnh tổng phản công vượt sông trong đêm!
Ngọn lửa chiến thắng bùng cháy rực trời, đánh tan mộng xâm lược và khắc ghi trang sử vàng chói lọi của dân tộc.`,
  },
  {
    id: 'science_space',
    label: 'Khoa học / Vũ trụ',
    badge: 'Vật lý Lỗ đen',
    script: `Điều gì thực sự xảy ra nếu phi hành gia vô tình trôi qua chân trời sự kiện của một lỗ đen siêu khối lượng?
Tiến sĩ Thiên văn Minh bước vào phòng thí nghiệm không gian, bật màn hình mô phỏng trường hấp dẫn cực đại.
Phi hành gia trưởng Lan kiểm tra mũ kính không gian, nhìn thấy hành tinh khí khổng lồ đang bị xé toạc ngoài cửa kính!
Giám đốc trạm vũ trụ nổi điên gào thét qua bộ đàm, yêu cầu tắt ngay lò phản ứng trước khi cả con tàu bị hút vào.
Tại ranh giới tử thần này, trọng lực mạnh đến mức ngay cả tia sáng cũng không thể nào thoát ra ngoài.
Theo thuyết tương đối rộng, thời gian của người rơi vào lỗ đen chậm lại một cách kinh hoàng so với Trái Đất!
Chỉ một giờ lơ lửng gần hố đen có thể tương đương với hàng chục năm trôi qua trên hành tinh xanh của chúng ta.
Tiến sĩ Minh chỉ tay vào lõi tinh thể năng lượng lượng tử, phát hiện xung sóng hấp dẫn giúp tàu đổi hướng kịp thời!
Động cơ đẩy bùng sáng rực rỡ giữa tinh vân xanh tím, đưa cả phi hành đoàn thoát hiểm trong sự vỡ òa ngoạn mục.`,
  },
  {
    id: 'business_drama',
    label: 'Drama Kinh doanh / Đời thường',
    badge: 'Thương trường',
    script: `Chỉ còn đúng mười phút trước giờ ký hợp đồng sáp nhập tỷ đô, cả phòng họp tập đoàn bỗng chết lặng!
Chủ tịch tập đoàn nổi điên đập bàn quát tháo khi tờ thời báo tài chính bất ngờ tung tin công ty sắp phá sản.
Nhà sáng lập trẻ bình tĩnh bước tới, đặt chiếc cặp da cũ lên bàn gỗ và nhìn thẳng vào mắt hội đồng quản trị.
Chuyên gia tài chính lo lắng lật từng trang hồ sơ mật, phát hiện khoản nợ khổng lồ đã bị ai đó giấu kín suốt ba năm.
Hóa ra chính vị chủ tịch đã âm thầm bán cổ phiếu trước khi công bố báo cáo lỗ để bỏ túi hàng trăm tỷ đồng!
Nhà sáng lập trẻ mỉm cười đầy ẩn ý, chỉ tay vào chữ ký điện tử đã được kiểm toán độc lập xác thực từ tối qua.
Toàn bộ phòng họp sững sờ khi màn hình lớn chiếu công khai bằng chứng giao dịch nội gián không thể chối cãi.
Bản hợp đồng tỷ đô lập tức được ký lại dưới quyền điều hành mới, cứu sống hàng nghìn nhân viên khỏi cơn khủng hoảng.
Thương trường không chỉ là cuộc đua tiền bạc, mà là bản lĩnh đứng vững trước sóng gió bằng sự minh bạch.`,
  },
];

declare global {
  interface Window {
    __STORY_25D_HARNESS__?: {
      loadManifest: (manifest: Story25DManifest) => Promise<{ thumbnails: number; castCount: number }>;
      renderFrameToPng: (frameIndex: number) => string;
      exportMp4ToUrl: (uploadUrl: string) => Promise<{
        ok: boolean;
        size: number;
        totalFrames: number;
        durationSec: number;
        codecUsed: string;
        renderSeconds: number;
        peakMemoryMb: number;
      }>;
    };
  }
}

export const StoryStudio25DPage: React.FC = () => {
  const [scriptText, setScriptText] = useState<string>(SCRIPT_PRESETS[0].script);
  const [synthesizeAudio, setSynthesizeAudio] = useState<boolean>(true);
  const [showLlmConfig, setShowLlmConfig] = useState<boolean>(false);
  const [geminiKey, setGeminiKey] = useState<string>('');
  const [openaiKey, setOpenaiKey] = useState<string>('');
  const [ollamaUrl, setOllamaUrl] = useState<string>('');

  const [manifest, setManifest] = useState<Story25DManifest | null>(null);
  const [thumbnails, setThumbnails] = useState<Record<number, string>>({});
  const [selectedSceneIdx, setSelectedSceneIdx] = useState<number>(0);

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [regenLoadingIdx, setRegenLoadingIdx] = useState<number | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>(
    'Chọn một kịch bản mẫu hoặc dán kịch bản tiếng Việt của bạn rồi nhấn Generate Storyboard.'
  );

  // Live preview & MP4 export state
  const previewCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const engineRef = useRef<Story25DEngine | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);

  const [previewFrame, setPreviewFrame] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [exportProgress, setExportProgress] = useState<StoryRenderProgress | null>(null);
  const [lastExportInfo, setLastExportInfo] = useState<string>('');

  // Render crisp 2D portrait thumbnails for the Character Cast Sheet whenever cast changes
  const castPortraits = useMemo(() => {
    if (!manifest) return {};
    const out: Record<string, string> = {};
    for (const c of manifest.cast) {
      out[c.id] = renderCharacterPortraitDataURL(c, 'neutral');
    }
    return out;
  }, [manifest?.storyId, manifest?.cast]);

  // Mount single reusable Story25DEngine (M3 8GB RAM discipline)
  useEffect(() => {
    const canvas = previewCanvasRef.current;
    if (!canvas) return;
    const engine = new Story25DEngine(canvas, 1080, 1920);
    engineRef.current = engine;

    window.__STORY_25D_HARNESS__ = {
      loadManifest: async (m: Story25DManifest) => {
        latestManifestRef.current = m;
        setManifest(m);
        const thumbs: Record<number, string> = {};
        for (let i = 0; i < m.scenes.length; i++) {
          thumbs[i] = engine.renderSceneThumbnail(m, i);
        }
        setThumbnails(thumbs);
        engine.renderGlobalFrame(m, 0);
        return { thumbnails: Object.keys(thumbs).length, castCount: m.cast.length };
      },
      renderFrameToPng: (frameIndex: number) => {
        const cur = latestManifestRef.current;
        if (!cur) throw new Error('No manifest loaded in Story25D harness');
        engine.renderGlobalFrame(cur, frameIndex);
        return engine.outputCanvas.toDataURL('image/png');
      },
      exportMp4ToUrl: async (uploadUrl: string) => {
        const cur = latestManifestRef.current;
        if (!cur) throw new Error('No manifest loaded in Story25D harness');
        const res = await engine.exportStoryMP4(cur);
        const postRes = await fetch(uploadUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'video/mp4' },
          body: res.blob,
        });
        if (!postRes.ok) {
          throw new Error(`Upload failed: ${postRes.status}`);
        }
        return {
          ok: true,
          size: res.fileSizeBytes,
          totalFrames: res.totalFrames,
          durationSec: res.durationSec,
          codecUsed: res.codecUsed,
          renderSeconds: res.renderSeconds,
          peakMemoryMb: res.peakMemoryMb,
        };
      },
    };

    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      delete window.__STORY_25D_HARNESS__;
      engine.dispose();
      engineRef.current = null;
    };
  }, []);

  const latestManifestRef = useRef<Story25DManifest | null>(null);
  useEffect(() => {
    latestManifestRef.current = manifest;
  }, [manifest]);

  const generateThumbnailsForManifest = async (m: Story25DManifest) => {
    const engine = engineRef.current;
    if (!engine) return;
    const nextThumbs: Record<number, string> = {};
    for (let i = 0; i < m.scenes.length; i++) {
      nextThumbs[i] = engine.renderSceneThumbnail(m, i);
      if (i % 2 === 1) {
        await new Promise((r) => setTimeout(r, 0));
      }
    }
    setThumbnails(nextThumbs);
    setSelectedSceneIdx(0);
    setPreviewFrame(0);
    engine.renderGlobalFrame(m, 0);
  };

  const handleGenerateStoryboard = async () => {
    if (!scriptText.trim() || scriptText.trim().length < 10) {
      setStatusMessage('Vui lòng nhập kịch bản tiếng Việt ít nhất 10 ký tự.');
      return;
    }
    setIsGenerating(true);
    setIsPlaying(false);
    audioRef.current?.pause();
    setStatusMessage('AI Story Art-Director đang thiết kế nhân vật, thế giới 3D & âm thanh tiếng Việt...');

    try {
      const resp = await fetch('/api/v1/director/story-25d/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          script_text: scriptText,
          target_duration_sec: 60,
          synthesize_audio: synthesizeAudio,
          gemini_api_key: geminiKey.trim() || null,
          openai_api_key: openaiKey.trim() || null,
          ollama_url: ollamaUrl.trim() || null,
        }),
      });
      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(`HTTP ${resp.status}: ${err.slice(0, 200)}`);
      }
      const data = await resp.json();
      const nextManifest: Story25DManifest = data.manifest;
      setManifest(nextManifest);
      latestManifestRef.current = nextManifest;
      setStatusMessage(
        `Đã thiết kế ${nextManifest.cast.length} nhân vật mới & ${nextManifest.scenes.length} cảnh (${nextManifest.totalDurationSec.toFixed(1)}s · ${nextManifest.sourceEngine}). Đang kết xuất thumbnail WebGL...`
      );
      await generateThumbnailsForManifest(nextManifest);
      setStatusMessage(
        `Sẵn sàng! ${nextManifest.scenes.length} cảnh · ${nextManifest.totalDurationSec.toFixed(1)}s (${nextManifest.totalFrames} frames) · ${nextManifest.eraLabel}`
      );
    } catch (err: any) {
      setStatusMessage(`Lỗi tạo Storyboard: ${err?.message || String(err)}`);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleRegenerateScene = async (sceneIndex: number) => {
    if (!manifest || regenLoadingIdx !== null) return;
    setRegenLoadingIdx(sceneIndex);
    try {
      const resp = await fetch('/api/v1/director/story-25d/regenerate-scene', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ manifest, scene_index: sceneIndex }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const updated: Story25DManifest = data.manifest;
      setManifest(updated);
      latestManifestRef.current = updated;

      if (engineRef.current) {
        const thumb = engineRef.current.renderSceneThumbnail(updated, sceneIndex);
        setThumbnails((prev) => ({ ...prev, [sceneIndex]: thumb }));
        const sc = updated.scenes[sceneIndex];
        const midFrame = Math.floor((sc.startFrame + sc.endFrame) / 2);
        setSelectedSceneIdx(sceneIndex);
        setPreviewFrame(midFrame);
        engineRef.current.renderGlobalFrame(updated, midFrame);
      }
    } catch (err: any) {
      setStatusMessage(`Lỗi Regenerate Scene ${sceneIndex + 1}: ${err?.message || String(err)}`);
    } finally {
      setRegenLoadingIdx(null);
    }
  };

  const jumpToScene = (idx: number) => {
    if (!manifest || !engineRef.current) return;
    const sc = manifest.scenes[idx];
    if (!sc) return;
    const sampleFrame = Math.min(sc.endFrame - 1, Math.floor(sc.startFrame + (sc.endFrame - sc.startFrame) * 0.52));
    setSelectedSceneIdx(idx);
    setPreviewFrame(sampleFrame);
    engineRef.current.renderGlobalFrame(manifest, sampleFrame);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = sampleFrame / (manifest.fps || 30);
    }
  };

  const scrubFrame = (f: number) => {
    if (!manifest || !engineRef.current) return;
    const clamped = Math.max(0, Math.min(manifest.totalFrames - 1, f));
    setPreviewFrame(clamped);
    const { sceneIndex } = engineRef.current.renderGlobalFrame(manifest, clamped);
    setSelectedSceneIdx(sceneIndex);
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = clamped / (manifest.fps || 30);
    }
  };

  const togglePlay = async () => {
    if (!manifest || !engineRef.current) return;
    if (isPlaying) {
      setIsPlaying(false);
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      audioRef.current?.pause();
      return;
    }

    const fps = manifest.fps || 30;
    const startF = previewFrame >= manifest.totalFrames - 2 ? 0 : previewFrame;
    const audio = audioRef.current;
    if (audio && manifest.audioUrl) {
      audio.currentTime = startF / fps;
      try {
        await audio.play();
      } catch {
        // fallback to wall clock
      }
    }
    setIsPlaying(true);
    const wall0 = performance.now() - (startF / fps) * 1000;
    const tick = () => {
      const m = latestManifestRef.current;
      if (!m || !engineRef.current) return;
      const tSec =
        audio && m.audioUrl && !audio.paused
          ? audio.currentTime
          : (performance.now() - wall0) / 1000;
      const f = Math.min(m.totalFrames - 1, Math.floor(tSec * fps));
      setPreviewFrame(f);
      const { sceneIndex } = engineRef.current.renderGlobalFrame(m, f);
      setSelectedSceneIdx(sceneIndex);
      if (f >= m.totalFrames - 1) {
        setIsPlaying(false);
        audio?.pause();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const handleExportMP4 = async () => {
    if (!manifest || !engineRef.current || isExporting) return;
    setIsExporting(true);
    setIsPlaying(false);
    audioRef.current?.pause();
    setLastExportInfo('');

    try {
      const res = await engineRef.current.exportStoryMP4(manifest, (ev) => {
        setExportProgress(ev);
      });
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${manifest.storyId}_60s.mp4`;
      a.click();
      URL.revokeObjectURL(url);
      setLastExportInfo(
        `Xuất thành công ${(res.fileSizeBytes / (1024 * 1024)).toFixed(2)} MB (${res.totalFrames} frames · ${res.durationSec.toFixed(1)}s · ${res.codecUsed}) trong ${res.renderSeconds}s · Peak RAM: ${res.peakMemoryMb} MB`
      );
    } catch (err: any) {
      setLastExportInfo(`Lỗi xuất MP4: ${err?.message || String(err)}`);
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#120f1c] text-[#f5efe6] font-sans flex flex-col">
      <Header />
      {manifest?.audioUrl && <audio ref={audioRef} src={manifest.audioUrl} preload="auto" />}

      <main className="max-w-[1520px] w-full mx-auto px-5 py-6 grid grid-cols-1 xl:grid-cols-12 gap-6 flex-1">
        {/* LEFT COLUMN: Script Input, 3 Contrasting Presets & Optional AI Key Config */}
        <section className="xl:col-span-4 space-y-5">
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider px-2.5 py-1 rounded bg-[#ffae4a]/20 text-[#ffd08a]">
                  <Sparkles className="w-3.5 h-3.5" /> Phase B · Dynamic 2.5D Engine
                </span>
                <h1 className="text-lg font-bold text-white mt-1.5">
                  Dán Kịch Bản → Phim 2.5D Độc Bản
                </h1>
              </div>
            </div>

            {/* 3 Contrasting Test Presets */}
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-[#b8aed0]">Kịch bản mẫu đối chiếu (3 bối cảnh khác hẳn):</div>
              <div className="grid grid-cols-1 gap-2">
                {SCRIPT_PRESETS.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => setScriptText(p.script)}
                    className="text-left px-3 py-2 rounded-xl bg-[#251f38] hover:bg-[#31294b] border border-[#3b3259] flex items-center justify-between transition"
                  >
                    <span className="text-xs font-semibold text-white">{p.label}</span>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#ffae4a]/15 text-[#ffd08a]">
                      {p.badge}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            {/* Script Textarea */}
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-[#b8aed0]">
                Kịch bản tiếng Việt (~55–70 giây):
              </label>
              <textarea
                rows={9}
                value={scriptText}
                onChange={(e) => setScriptText(e.target.value)}
                placeholder="Dán bất kỳ kịch bản tiếng Việt nào vào đây..."
                className="w-full rounded-xl bg-[#120f1c] border border-[#352c4f] p-3 text-sm text-[#f4eee5] focus:outline-none focus:border-[#ffae4a] leading-relaxed"
              />
            </div>

            {/* Audio & Optional LLM Key Config */}
            <div className="space-y-2 pt-1">
              <label className="flex items-center gap-2 text-xs text-[#d6cde8] cursor-pointer">
                <input
                  type="checkbox"
                  checked={synthesizeAudio}
                  onChange={(e) => setSynthesizeAudio(e.target.checked)}
                  className="accent-[#ffae4a]"
                />
                Tổng hợp giọng Edge-TTS + cắt khoảng lặng ≤ 0.18s + Master -14 LUFS
              </label>

              <button
                type="button"
                onClick={() => setShowLlmConfig((s) => !s)}
                className="flex items-center gap-1.5 text-xs text-[#9f93bd] hover:text-[#ffd08a] transition"
              >
                <Sliders className="w-3.5 h-3.5" />
                {showLlmConfig ? 'Ẩn cấu hình AI API Key (tùy chọn)' : 'Cấu hình AI API Key (Gemini / OpenAI / Ollama — tùy chọn)'}
              </button>

              {showLlmConfig && (
                <div className="bg-[#131020] border border-[#2f2747] rounded-xl p-3 space-y-2 text-xs">
                  <input
                    type="password"
                    value={geminiKey}
                    onChange={(e) => setGeminiKey(e.target.value)}
                    placeholder="GEMINI_API_KEY (tùy chọn — để trống dùng Art-Director nội bộ)"
                    className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="password"
                    value={openaiKey}
                    onChange={(e) => setOpenaiKey(e.target.value)}
                    placeholder="OPENAI_API_KEY (tùy chọn)"
                    className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                  <input
                    type="text"
                    value={ollamaUrl}
                    onChange={(e) => setOllamaUrl(e.target.value)}
                    placeholder="OLLAMA_URL (vd: http://127.0.0.1:11434)"
                    className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white"
                  />
                </div>
              )}
            </div>

            <button
              onClick={handleGenerateStoryboard}
              disabled={isGenerating}
              className="w-full py-3 rounded-xl bg-gradient-to-r from-[#ffae4a] to-[#ff8442] hover:brightness-110 disabled:opacity-50 text-[#1a1614] font-extrabold text-sm shadow-lg transition flex items-center justify-center gap-2"
            >
              <Sparkles className="w-4 h-4" />
              {isGenerating ? 'Đang thiết kế Cast & Storyboard 3D...' : 'Generate Storyboard'}
            </button>

            <p className="text-xs text-[#cfc6e2] font-mono bg-[#131020] border border-[#2d2642] rounded-xl p-3">
              {statusMessage}
            </p>
          </div>

          {/* Live 9:16 WebGL Preview Player + Render 60s MP4 */}
          <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-white flex items-center gap-2">
                <Film className="w-4 h-4 text-[#ffae4a]" />
                Xem Trước WebGL 9:16 & Xuất 60s MP4
              </h2>
              {manifest && (
                <span className="text-[11px] font-mono text-[#ffd08a]">
                  {(previewFrame / (manifest.fps || 30)).toFixed(1)}s / {manifest.totalDurationSec.toFixed(1)}s
                </span>
              )}
            </div>

            <div className="flex justify-center">
              <div className="rounded-xl overflow-hidden border border-[#3e345c] bg-black shadow-2xl">
                <canvas
                  ref={previewCanvasRef}
                  width={1080}
                  height={1920}
                  className="block w-[225px] h-[400px]"
                />
              </div>
            </div>

            {manifest && (
              <div className="space-y-3">
                <input
                  type="range"
                  min={0}
                  max={Math.max(1, manifest.totalFrames - 1)}
                  value={previewFrame}
                  onChange={(e) => scrubFrame(Number(e.target.value))}
                  className="w-full accent-[#ffae4a] cursor-pointer"
                />
                <div className="flex gap-2">
                  <button
                    onClick={togglePlay}
                    className="flex-1 py-2 rounded-xl bg-[#2d2645] hover:bg-[#3c335c] text-white text-xs font-bold flex items-center justify-center gap-1.5"
                  >
                    {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                    {isPlaying ? 'Tạm dừng' : 'Phát thử'}
                  </button>
                  <button
                    onClick={handleExportMP4}
                    disabled={isExporting}
                    className="flex-[1.5] py-2 rounded-xl bg-[#664db2] hover:bg-[#775cc9] disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5"
                  >
                    <Download className="w-4 h-4" />
                    {isExporting ? 'Đang xuất MP4...' : 'Render MP4 (1080×1920)'}
                  </button>
                </div>

                {exportProgress && (
                  <div className="bg-[#131020] rounded-xl p-3 space-y-1.5 text-xs font-mono border border-[#2f2747]">
                    <div className="flex justify-between text-[#ffd08a]">
                      <span>{exportProgress.statusText}</span>
                      <span>{exportProgress.percent}%</span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-[#2a2340] overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-[#ffae4a] to-[#ff7252] transition-all"
                        style={{ width: `${exportProgress.percent}%` }}
                      />
                    </div>
                    <div className="flex justify-between text-[11px] text-[#a69bc4]">
                      <span>Tốc độ: {exportProgress.effectiveFps} fps</span>
                      <span className="flex items-center gap-1">
                        <Cpu className="w-3 h-3" /> RAM: {exportProgress.memoryMb || 'N/A'} MB
                      </span>
                    </div>
                  </div>
                )}

                {lastExportInfo && (
                  <div className="text-xs font-mono text-[#7ef4c2] bg-[#132426] border border-[#254b4d] rounded-xl p-2.5">
                    {lastExportInfo}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>

        {/* RIGHT COLUMN: Generated Cast Sheet + 1-Frame WebGL Storyboard Thumbnail Grid */}
        <section className="xl:col-span-8 space-y-6">
          {!manifest ? (
            <div className="h-full min-h-[540px] bg-[#1b1729]/60 border border-dashed border-[#3b3159] rounded-2xl flex flex-col items-center justify-center p-10 text-center space-y-3">
              <Layers className="w-12 h-12 text-[#ffae4a]/70" />
              <h2 className="text-xl font-bold text-white">
                Dàn Nhân Vật Độc Bản & Bảng Phân Cảnh WebGL 3D
              </h2>
              <p className="text-sm text-[#b4a9cc] max-w-lg">
                Mỗi kịch bản sẽ tự động sinh ra dàn nhân vật 2D nét mực hoàn toàn mới (trang phục, mũ mão, đạo cụ, màu sắc riêng), bối cảnh 3D đa lớp và ánh sáng màu phù hợp thể loại.
              </p>
            </div>
          ) : (
            <>
              {/* Character Cast Sheet */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <Users className="w-4 h-4 text-[#ffae4a]" />
                      Dàn Nhân Vật Độc Bản (Character Cast Sheet)
                    </h2>
                    <p className="text-xs text-[#b8aed0]">
                      {manifest.eraLabel} · Palette: <span className="text-[#ffd08a] font-mono">{manifest.stylePalette}</span> · Engine: <span className="font-mono">{manifest.sourceEngine}</span>
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {manifest.cast.map((ch) => (
                    <div
                      key={ch.id}
                      className="bg-[#131020] border border-[#2f2747] rounded-xl p-3 flex items-center gap-3"
                    >
                      <div className="w-20 h-20 rounded-xl bg-gradient-to-b from-[#2b2442] to-[#1a152b] border border-[#3d345c] flex items-center justify-center overflow-hidden flex-shrink-0">
                        {castPortraits[ch.id] && (
                          <img
                            src={castPortraits[ch.id]}
                            alt={ch.name}
                            className="w-full h-full object-contain"
                          />
                        )}
                      </div>
                      <div className="min-w-0 space-y-1">
                        <div className="text-sm font-bold text-white truncate">{ch.name}</div>
                        <div className="text-[11px] font-mono text-[#ffd08a] uppercase">
                          {ch.role} · {ch.bodyBuild}
                        </div>
                        <div className="text-[11px] text-[#afa3ca] truncate">
                          {ch.outfitStyle} · {ch.headgear}
                        </div>
                        <div className="flex items-center gap-1.5 pt-0.5">
                          {[ch.primaryColor, ch.secondaryColor, ch.accentColor].map((col, idx) => (
                            <span
                              key={idx}
                              className="w-4 h-4 rounded-full border border-white/30"
                              style={{ backgroundColor: col }}
                              title={col}
                            />
                          ))}
                          <span className="text-[10px] font-mono text-[#9689b8] ml-1">
                            prop: {ch.heldProp}
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* 1-Frame WebGL Storyboard Thumbnail Grid */}
              <div className="bg-[#1b1729] border border-[#32294a] rounded-2xl p-5 space-y-4 shadow-xl">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <Layers className="w-4 h-4 text-[#ffae4a]" />
                    Bảng Phân Cảnh WebGL 3D ({manifest.scenes.length} cảnh · {manifest.totalDurationSec.toFixed(1)}s)
                  </h2>
                  <span className="text-xs text-[#b8aed0]">
                    Nhấn vào cảnh để xem trước hoặc bấm Regenerate Scene để đổi góc máy/đạo cụ
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
                  {manifest.scenes.map((sc) => {
                    const active = sc.sceneIndex === selectedSceneIdx;
                    const primaryPose = sc.actingCues[sc.actingCues.length - 1]?.pose || 'neutral';
                    return (
                      <div
                        key={sc.sceneIndex}
                        onClick={() => jumpToScene(sc.sceneIndex)}
                        className={`rounded-xl overflow-hidden border transition cursor-pointer bg-[#131020] flex flex-col ${
                          active
                            ? 'border-[#ffae4a] ring-2 ring-[#ffae4a]/40'
                            : 'border-[#2f2747] hover:border-[#53467d]'
                        }`}
                      >
                        <div className="relative aspect-[9/16] bg-black overflow-hidden">
                          {thumbnails[sc.sceneIndex] ? (
                            <img
                              src={thumbnails[sc.sceneIndex]}
                              alt={sc.title}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-xs text-gray-500">
                              Rendering WebGL...
                            </div>
                          )}
                          <span className="absolute top-2 left-2 text-[10px] font-bold font-mono px-2 py-0.5 rounded bg-black/75 text-[#ffd08a]">
                            #{sc.sceneIndex + 1} · {sc.durationSec.toFixed(1)}s
                          </span>
                          <span className="absolute top-2 right-2 text-[9px] font-mono px-1.5 py-0.5 rounded bg-[#251f3d]/85 text-[#d7cef0]">
                            {sc.cameraMove}
                          </span>
                        </div>

                        <div className="p-2.5 space-y-2 flex-1 flex flex-col justify-between">
                          <div className="space-y-1">
                            <div className="text-[11px] font-semibold text-white line-clamp-2 leading-snug">
                              {sc.narrationText}
                            </div>
                            <div className="text-[10px] font-mono text-[#a69bc4] truncate">
                              {sc.worldSpec.terrain} / {sc.worldSpec.backdrop}
                            </div>
                            <div className="text-[10px] font-mono text-[#ffd08a] truncate">
                              pose: {primaryPose}
                            </div>
                          </div>

                          <button
                            type="button"
                            disabled={regenLoadingIdx === sc.sceneIndex}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleRegenerateScene(sc.sceneIndex);
                            }}
                            className="w-full py-1.5 rounded-lg bg-[#27203d] hover:bg-[#392f59] disabled:opacity-50 text-[11px] font-bold text-[#ece5fa] flex items-center justify-center gap-1.5 transition"
                          >
                            <RefreshCw
                              className={`w-3 h-3 ${regenLoadingIdx === sc.sceneIndex ? 'animate-spin' : ''}`}
                            />
                            Regenerate Scene
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </section>
      </main>
    </div>
  );
};

export default StoryStudio25DPage;
