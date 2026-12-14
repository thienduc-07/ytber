import type { CastMemberV2, StoryboardV2, VisualBeatV2 } from '../schema/storyboardV2';
import type { VisemeCode } from '../engine25d/types25d';

/**
 * Engine V2 Multi-Track Audio, Real RMS Lip-Sync & Word-by-Word Kinetic Subtitle Manager
 * (`src/engine/AudioSyncManager.ts`)
 *
 * Guarantees:
 *  1. ABSOLUTE NARRATOR LIP-SYNC LOCK:
 *       Whenever the active beat/segment has `speech.mode === 'narrator'` OR
 *       `lipSyncTargetId === null`, returns `activeLipSyncTargetId: null`,
 *       `mouthOpenness: 0`, `viseme: 'rest'`, `rms: 0`. ZERO characters can open their mouths!
 *  2. REAL AUDIO RMS AMPLITUDE LIP-SYNC:
 *       For `speech.mode === 'dialogue'`, samples the real 30fps PCM RMS amplitude envelope
 *       (`beat.rmsEnvelope` from backend OR live decoded Web Audio `AudioBuffer` RMS fallback)
 *       combined with phoneme viseme timing to drive crisp 5-shape cartoon mouths ONLY on
 *       the single character whose `id === lipSyncTargetId`.
 *  3. WORD-BY-WORD KINETIC SUBTITLES:
 *       Returns exact 2–4 word sliding caption window with `activeWordIndex` highlighted
 *       in sync with the spoken syllable timestamp, styled cleanly for 9:16 mobile safe zone.
 */

export type MouthShapeV2 = 'closed' | 'small_o' | 'wide_a' | 'teeth_e' | 'tense_m';

export interface FrameLipSyncState {
  mode: 'narrator' | 'dialogue';
  activeLipSyncTargetId: string | null;
  rms: number; // 0..1 real audio amplitude (strictly 0 for narrator!)
  mouthOpenness: number; // 0..1 continuous openness for expressive cartoon animation
  mouthShape: MouthShapeV2;
  viseme: VisemeCode;
}

export interface KineticSubtitleWord {
  word: string;
  isActive: boolean;
  isSpoken: boolean;
}

export interface FrameKineticSubtitleState {
  visible: boolean;
  words: KineticSubtitleWord[];
  isDialogue: boolean;
  speakerName: string | null;
  isFirstChunk?: boolean;
  isLastChunk?: boolean;
}

export interface FrameAudioSyncSnapshot {
  beat: VisualBeatV2;
  beatLocalSec: number;
  beatProgress: number; // 0..1
  lipSync: FrameLipSyncState;
  subtitle: FrameKineticSubtitleState;
}

export class AudioSyncManager {
  private decodedPcm: Float32Array | null = null;
  private decodedSampleRate = 48000;
  private loadedUrl: string | null = null;

  /**
   * Optional browser-side Web Audio API PCM loader for live preview playback RMS fallback
   * when a manifest doesn't carry precomputed `rmsEnvelope`.
   */
  public async loadAudioForRmsAnalysis(audioUrl: string | null | undefined): Promise<void> {
    if (!audioUrl || audioUrl === this.loadedUrl) return;
    try {
      const resp = await fetch(audioUrl);
      if (!resp.ok) return;
      const arrBuf = await resp.arrayBuffer();
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      try {
        const audioBuf = await ctx.decodeAudioData(arrBuf.slice(0));
        this.decodedSampleRate = audioBuf.sampleRate;
        this.decodedPcm = new Float32Array(audioBuf.getChannelData(0));
        this.loadedUrl = audioUrl;
      } finally {
        await ctx.close().catch(() => {});
      }
    } catch {
      // Non-fatal: deterministic `beat.rmsEnvelope` from backend handles offline rendering
    }
  }

  public dispose(): void {
    this.decodedPcm = null;
    this.loadedUrl = null;
  }

  public findBeatAtTime(storyboard: StoryboardV2, globalSec: number): VisualBeatV2 {
    const beats = storyboard.beats;
    if (beats.length === 0) {
      throw new Error('StoryboardV2 has no beats');
    }
    const clamped = Math.max(0, Math.min(storyboard.totalDurationSec, globalSec));
    for (let i = 0; i < beats.length; i++) {
      if (clamped < beats[i].endSec - 0.0005 || i === beats.length - 1) {
        return beats[i];
      }
    }
    return beats[beats.length - 1];
  }

  /**
   * Samples real audio RMS amplitude [0..1] at `(beat, localFrame)` from either:
   *  1. Deterministic precomputed 30fps `beat.rmsEnvelope` (exact for WebCodecs export!), OR
   *  2. Decoded Web Audio PCM buffer around `globalSec`.
   */
  private sampleRealRms(beat: VisualBeatV2, globalSec: number, localFrame: number): number {
    if (Array.isArray(beat.rmsEnvelope) && beat.rmsEnvelope.length > 0) {
      const idx = Math.max(0, Math.min(beat.rmsEnvelope.length - 1, localFrame));
      return Math.max(0, Math.min(1, beat.rmsEnvelope[idx] ?? 0));
    }
    if (this.decodedPcm && this.decodedPcm.length > 0) {
      const center = Math.floor(globalSec * this.decodedSampleRate);
      const halfWin = Math.floor(this.decodedSampleRate / 60);
      const s0 = Math.max(0, center - halfWin);
      const s1 = Math.min(this.decodedPcm.length, center + halfWin);
      if (s1 > s0) {
        let sumSq = 0;
        for (let i = s0; i < s1; i++) {
          const v = this.decodedPcm[i];
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / (s1 - s0));
        return rms < 0.015 ? 0 : Math.min(1, Math.pow(rms * 5.2, 0.72));
      }
    }
    return 0;
  }

  private mapVisemeAndRmsToMouthShape(viseme: VisemeCode, rms: number): MouthShapeV2 {
    if (rms < 0.08 || viseme === 'rest') return 'closed';
    if (viseme === 'M') return 'tense_m';
    if (viseme === 'O' || viseme === 'U') return 'small_o';
    if (viseme === 'E' || viseme === 'I' || viseme === 'F' || viseme === 'L') return 'teeth_e';
    if (viseme === 'A') return 'wide_a';
    return rms > 0.45 ? 'wide_a' : 'small_o';
  }

  /**
   * Evaluates complete audio/lip-sync/subtitle state at an exact frame/timestamp.
   * ENFORCES HARD RULE: `mode === 'narrator'` => `activeLipSyncTargetId = null`, `mouthShape = 'closed'`, `rms = 0`!
   */
  public evaluateFrame(storyboard: StoryboardV2, globalSec: number): FrameAudioSyncSnapshot {
    const fps = storyboard.fps || 30;
    const beat = this.findBeatAtTime(storyboard, globalSec);
    const beatLocalSec = Math.max(0, globalSec - beat.startSec);
    const beatProgress = beat.durationSec > 0 ? Math.max(0, Math.min(1, beatLocalSec / beat.durationSec)) : 0;
    const localFrame = Math.max(0, Math.floor(beatLocalSec * fps));

    // Resolve active speech segment (supports single `beat.speech` OR multi-segment `beat.speechSegments`)
    let activeSpeech = beat.speech;
    if (beat.speechSegments && beat.speechSegments.length > 0) {
      const matched = beat.speechSegments.find(
        (seg) =>
          seg.startSec != null &&
          seg.endSec != null &&
          globalSec >= seg.startSec - 0.015 &&
          globalSec <= seg.endSec + 0.025
      );
      if (matched) {
        activeSpeech = matched;
      } else if (beat.speechSegments.every((s) => s.startSec != null && s.endSec != null)) {
        // Inside inter-segment silence gap -> force silent closed mouth!
        activeSpeech = { mode: 'narrator', speakerId: null, lipSyncTargetId: null, text: '' };
      }
    }

    // 1. HARD LIP-SYNC GATE: Narrator mode ALWAYS keeps EVERY character's mouth strictly CLOSED!
    let lipSync: FrameLipSyncState;
    if (activeSpeech.mode !== 'dialogue' || !activeSpeech.lipSyncTargetId) {
      lipSync = {
        mode: 'narrator',
        activeLipSyncTargetId: null,
        rms: 0,
        mouthOpenness: 0,
        mouthShape: 'closed',
        viseme: 'rest',
      };
    } else {
      const targetId = activeSpeech.lipSyncTargetId;
      const rms = this.sampleRealRms(beat, globalSec, localFrame);

      let viseme: VisemeCode = 'rest';
      const vHit = (beat.visemes || []).find(
        (v) =>
          (!v.speakerId || v.speakerId === targetId) &&
          globalSec >= v.startSec - 0.01 &&
          globalSec <= v.endSec + 0.01
      );
      if (vHit) {
        viseme = vHit.viseme;
      } else if (rms >= 0.09) {
        // Drive crisp amplitude-modulated mouth shapes directly from real audio RMS!
        viseme = rms > 0.56 ? 'A' : rms > 0.30 ? 'E' : 'O';
      }

      // If audio RMS is truly silent (between words / breath pause), snap mouth closed!
      const effectiveRms = beat.rmsEnvelope && beat.rmsEnvelope.length > 0 ? rms : vHit && vHit.viseme !== 'rest' ? 0.55 : rms;
      const mouthShape = this.mapVisemeAndRmsToMouthShape(viseme, effectiveRms);
      lipSync = {
        mode: 'dialogue',
        activeLipSyncTargetId: targetId,
        rms: effectiveRms,
        mouthOpenness: mouthShape === 'closed' ? 0 : Math.max(0.18, effectiveRms),
        mouthShape,
        viseme: mouthShape === 'closed' ? 'rest' : viseme,
      };
    }

    // 2. Word-by-Word Kinetic Subtitles (chunk of 3 words with active spoken word highlight!)
    const subtitle = this.evaluateKineticSubtitle(beat, storyboard.cast, globalSec);

    return { beat, beatLocalSec, beatProgress, lipSync, subtitle };
  }

  private evaluateKineticSubtitle(
    beat: VisualBeatV2,
    cast: CastMemberV2[],
    globalSec: number
  ): FrameKineticSubtitleState {
    const caps = beat.captions || [];
    if (caps.length === 0) {
      return { visible: false, words: [], isDialogue: false, speakerName: null };
    }

    // Locate currently spoken word index
    let activeIdx = -1;
    for (let i = 0; i < caps.length; i++) {
      if (globalSec >= caps[i].startSec - 0.04 && globalSec <= caps[i].endSec + 0.14) {
        activeIdx = i;
        break;
      }
    }
    if (activeIdx === -1) {
      // Hold latest spoken word briefly during short inter-word pauses inside the same beat
      const prevIdx = caps.findIndex((c) => c.startSec > globalSec) - 1;
      if (prevIdx >= 0 && globalSec - caps[prevIdx].endSec < 0.32) {
        activeIdx = prevIdx;
      } else {
        return { visible: false, words: [], isDialogue: false, speakerName: null };
      }
    }

    const chunks = splitCaptionsIntoSemanticChunksV45(caps);
    let chunkStart = 0;
    let chunkEnd = caps.length;
    let chunkIndex = 0;
    for (let ci = 0; ci < chunks.length; ci++) {
      const range = chunks[ci];
      if (activeIdx >= range.start && activeIdx < range.end) {
        chunkStart = range.start;
        chunkEnd = range.end;
        chunkIndex = ci;
        break;
      }
    }
    const chunk = caps.slice(chunkStart, chunkEnd);
    const activeCap = caps[activeIdx];
    const isDialogue = Boolean(activeCap.isDialogue && activeCap.speakerId);
    const speakerName = isDialogue
      ? cast.find((c) => c.id === activeCap.speakerId)?.name ?? null
      : null;

    return {
      visible: true,
      words: chunk.map((c, offset) => ({
        word: c.word,
        isActive: chunkStart + offset === activeIdx,
        isSpoken: chunkStart + offset <= activeIdx,
      })),
      isDialogue,
      speakerName,
      isFirstChunk: chunkIndex === 0,
      isLastChunk: chunkIndex === Math.max(0, chunks.length - 1),
    };
  }
}

const VN_LOCKED_COMPOUND_PAIRS = new Set([
  'thu mua', 'siêu lừa', 'tiền cọc', 'tháp eiffel', 'sắt vụn', 'đồng nát',
  'nhà nước', 'công an', 'bác sĩ', 'khách hàng', 'ông trùm', 'cảnh sát',
  'phóng viên', 'bàn thờ', 'đèn dầu', 'giao thông', 'cao tốc', 'học sinh',
  'nhân viên', 'chính phủ', 'đất nước', 'con người', 'thành phố', 'triều đình',
  'chiến thắng', 'lịch sử', 'vũ trụ', 'đại dương', 'bệnh viện', 'sân ga',
  'quảng trường', 'cà phê', 'tiền mặt', 'hợp đồng', 'chữ ký', 'bí mật',
  'sự thật', 'câu chuyện', 'bài học', 'thế giới', 'tài xế', 'bà lão',
  'nạn nhân', 'thương gia', 'nhà báo', 'luật sư', 'thẩm phán', 'hoàng đế',
  'quân lính', 'người dân', 'trung tâm', 'tòa nhà', 'công ty', 'văn phòng',
  'lỗ đen', 'tàu ngầm', 'biển báo', 'đồng hồ', 'trà đá', 'vỉa hè',
]);

function stripPunctLower(w: string): string {
  return (w || '').replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '').toLowerCase();
}

/**
 * V4.5 Semantic Vietnamese Subtitle Chunker:
 *  - Breaks preferentially at punctuation (`,` `.` `;` `:` `!` `?`).
 *  - Groups 3–5 words per chunk while NEVER splitting locked Vietnamese compound phrases.
 */
export function splitCaptionsIntoSemanticChunksV45(
  caps: Array<{ word: string }>
): Array<{ start: number; end: number }> {
  const n = caps.length;
  if (n === 0) return [];
  const ranges: Array<{ start: number; end: number }> = [];
  let start = 0;

  for (let i = 0; i < n; i++) {
    const w = (caps[i].word || '').trim();
    const curLen = i - start + 1;
    const rem = n - (i + 1);
    const endsClause = /[,.;:!?—–]$/.test(w);

    if ((endsClause && curLen >= 2) || curLen >= 5) {
      ranges.push({ start, end: i + 1 });
      start = i + 1;
      continue;
    }
    if (curLen >= 3 && rem > 0) {
      const pair = `${stripPunctLower(w)} ${stripPunctLower(caps[i + 1].word || '')}`;
      if (VN_LOCKED_COMPOUND_PAIRS.has(pair) && curLen < 5) {
        continue;
      }
      if (rem === 1 && curLen + 1 <= 5) {
        continue;
      }
      if (curLen >= 4) {
        ranges.push({ start, end: i + 1 });
        start = i + 1;
      }
    }
  }
  if (start < n) {
    if (
      n - start === 1 &&
      ranges.length > 0 &&
      ranges[ranges.length - 1].end - ranges[ranges.length - 1].start < 5 &&
      !/[.!?]$/.test((caps[ranges[ranges.length - 1].end - 1].word || '').trim())
    ) {
      ranges[ranges.length - 1].end = n;
    } else {
      ranges.push({ start, end: n });
    }
  }
  return ranges;
}

/**
 * Renders clean Shorts Word-by-Word Kinetic Subtitles onto a 1080×1920 2D canvas
 * strictly in Sentence/Title Case at Safe Zone `y ≈ 77%`, completely separated from Watermark!
 */
export function drawKineticSubtitlesV2(
  ctx: CanvasRenderingContext2D,
  subtitle: FrameKineticSubtitleState,
  width = 1080,
  height = 1920
): void {
  if (!subtitle.visible || subtitle.words.length === 0) return;

  ctx.save();
  // Safe Zone lock at y ≈ 77% (well clear of both faces above and watermark corners!)
  const baseY = Math.round(height * 0.77);
  const cx = width * 0.5;

  // Optional clean speaker pill ONLY for direct character dialogue (Title Case, not loud ALL CAPS)
  if (subtitle.isDialogue && subtitle.speakerName) {
    const label = subtitle.speakerName.trim();
    ctx.font = '800 28px "Be Vietnam Pro", "Montserrat", "Inter", Arial, sans-serif';
    const tw = ctx.measureText(label).width;
    const pw = tw + 36;
    const ph = 42;
    const px = cx - pw * 0.5;
    const py = baseY - 102;

    ctx.fillStyle = 'rgba(14, 24, 42, 0.85)';
    ctx.strokeStyle = '#6CE6FF';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.roundRect(px, py, pw, ph, 21);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#9CF3FF';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, cx, py + ph * 0.5 + 1);
  }

  // Natural Sentence/Title Case (NO harsh ALL CAPS!), 3–4 words per beat, 1-line fit with soft shadow + crisp 5px stroke
  const maxLineWidth = width * 0.86;
  let fontSizeBase = 58;
  let fontSizeActive = 62;
  const gap = 18;

  // V4.1/V4.5 Natural Vietnamese Casing: NEVER auto-capitalize mid-sentence chunks!
  // Keeps exact capitalization from the original script (only calming shouting ALL-CAPS > 4 letters).
  const formatSentenceWord = (rawWord: string): string => {
    const clean = (rawWord || '').trim();
    if (!clean) return '';
    const alphaOnly = clean.replace(/[^\p{L}]/gu, '');
    const isShoutingAllCaps =
      alphaOnly.length > 4 && alphaOnly === alphaOnly.toUpperCase() && alphaOnly !== alphaOnly.toLowerCase();
    return isShoutingAllCaps ? clean.toLowerCase() : clean;
  };

  const buildMeasured = (fsBase: number, fsAct: number) => {
    const fBase = `800 ${fsBase}px "Be Vietnam Pro", "Montserrat", "Inter", Arial, sans-serif`;
    const fAct = `800 ${fsAct}px "Be Vietnam Pro", "Montserrat", "Inter", Arial, sans-serif`;
    // V5 Clean Dialogue Quotes: ONLY open `“` on the very first word of chunk 0 and close `”`
    // on the very last word of the final chunk (NEVER repeating `“...”` on every 3-word chunk!)
    const showOpenQ = Boolean(subtitle.isDialogue && subtitle.isFirstChunk !== false);
    const showCloseQ = Boolean(subtitle.isDialogue && subtitle.isLastChunk !== false);
    const list = subtitle.words.map((w, idx) => {
      const stripped = subtitle.isDialogue
        ? w.word.replace(/^["“”«»]+|["“”«»]+$/g, '')
        : w.word;
      const raw = formatSentenceWord(stripped);
      const display =
        subtitle.isDialogue
          ? `${showOpenQ && idx === 0 ? '“' : ''}${raw}${showCloseQ && idx === subtitle.words.length - 1 ? '”' : ''}`
          : raw;
      ctx.font = w.isActive ? fAct : fBase;
      return { ...w, display, width: ctx.measureText(display).width, font: w.isActive ? fAct : fBase };
    });
    const totalW = list.reduce((acc, it) => acc + it.width, 0) + gap * Math.max(0, list.length - 1);
    return { list, totalW };
  };

  let measured = buildMeasured(fontSizeBase, fontSizeActive);
  if (measured.totalW > maxLineWidth) {
    const shrink = Math.max(0.68, maxLineWidth / measured.totalW);
    fontSizeBase = Math.round(fontSizeBase * shrink);
    fontSizeActive = Math.round(fontSizeActive * shrink);
    measured = buildMeasured(fontSizeBase, fontSizeActive);
  }

  let cursorX = cx - measured.totalW * 0.5;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  for (const it of measured.list) {
    ctx.font = it.font;
    const yOff = it.isActive ? -4 : 0;

    // Soft drop shadow + crisp 5px-equivalent dark outline (11px on 1080p)
    ctx.save();
    ctx.shadowColor = 'rgba(0, 0, 0, 0.55)';
    ctx.shadowBlur = 12;
    ctx.shadowOffsetY = 5;
    ctx.lineWidth = 11;
    ctx.strokeStyle = '#111111';
    ctx.strokeText(it.display, cursorX, baseY + yOff);
    ctx.restore();

    // Warm yellow #FACC15 active spoken highlight, crisp white non-active text!
    ctx.fillStyle = it.isActive ? (subtitle.isDialogue ? '#7EF4FF' : '#FACC15') : '#FFFFFF';
    ctx.fillText(it.display, cursorX, baseY + yOff);
    cursorX += it.width + gap;
  }

  ctx.restore();
}
