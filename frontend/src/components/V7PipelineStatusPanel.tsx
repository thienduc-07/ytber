import React, { useEffect, useState } from 'react';

const STAGE_LABELS = [
  'ingest',
  'director_plan',
  'assets',
  'voice_audio',
  'validate_build',
  'render',
  'qa_gate',
  'publish',
];

interface PipelineStage {
  index?: number;
  name?: string;
  status?: string;
  attempts?: number;
  cacheHit?: boolean;
  warnings?: unknown[];
  metadata?: Record<string, unknown>;
  error?: string | null;
}

interface PipelineManifest {
  runId?: string;
  status?: string;
  stages?: PipelineStage[];
  missingAssets?: unknown[];
  warnings?: unknown[];
  [key: string]: unknown;
}

interface QaReport {
  passed?: boolean;
  canPublish?: boolean;
  summary?: string;
  blockingFailures?: string[];
  missingAssets?: unknown[];
  [key: string]: unknown;
}

interface PipelineRunPayload {
  runId?: string;
  status?: string;
  manifest?: PipelineManifest;
  qaReport?: QaReport | null;
  detail?: string;
  blockingFailures?: string[];
}

interface V7PipelineStatusPanelProps {
  initialRunId?: string;
}

const API_BASE = '/api/v1/director/v7/pipeline/runs';

const formatWarning = (warning: unknown): string => {
  if (typeof warning === 'string') return warning;
  if (!warning || typeof warning !== 'object') return String(warning);
  const record = warning as Record<string, unknown>;
  const parts = [record.code, record.assetId, record.message].filter(
    (part): part is string => typeof part === 'string' && part.length > 0,
  );
  return parts.length > 0 ? parts.join(' · ') : JSON.stringify(record);
};

const statusColor = (status?: string): string => {
  switch (status) {
    case 'passed':
    case 'completed':
      return '#34d399';
    case 'blocked':
    case 'failed':
      return '#f87171';
    case 'running':
      return '#60a5fa';
    case 'invalidated':
      return '#fb923c';
    default:
      return '#94a3b8';
  }
};

export const V7PipelineStatusPanel: React.FC<V7PipelineStatusPanelProps> = ({
  initialRunId = '',
}) => {
  const [runId, setRunId] = useState(initialRunId);
  const [loadedRunId, setLoadedRunId] = useState('');
  const [manifest, setManifest] = useState<PipelineManifest | null>(null);
  const [qaReport, setQaReport] = useState<QaReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [rerunningStage, setRerunningStage] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function fetchRun(target: string) {
    const clean = target.trim();
    if (!clean) {
      setError('Nhập run_id để tải trạng thái 8 stage.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/${encodeURIComponent(clean)}`, {
        headers: { Accept: 'application/json' },
      });
      const payload = (await response.json().catch(() => ({}))) as PipelineRunPayload;
      if (!response.ok) {
        setError(payload.detail || `Không tải được pipeline run (HTTP ${response.status}).`);
        if (response.status === 404) {
          setManifest(null);
          setQaReport(null);
          setLoadedRunId('');
        }
        return;
      }
      setManifest(payload.manifest ?? null);
      setQaReport(payload.qaReport ?? null);
      setLoadedRunId(payload.runId || clean);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi kết nối API pipeline V7.');
    } finally {
      setLoading(false);
    }
  }

  async function rerunFromStage(stageIndex: number) {
    const target = (loadedRunId || runId).trim();
    if (!target) {
      setError('Chưa có run_id để rerun.');
      return;
    }
    setRerunningStage(stageIndex);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/${encodeURIComponent(target)}/rerun`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ start_stage: stageIndex }),
      });
      const payload = (await response.json().catch(() => ({}))) as PipelineRunPayload;
      if (payload.manifest) {
        setManifest(payload.manifest);
        setQaReport(payload.qaReport ?? null);
        setLoadedRunId(payload.runId || target);
      } else if (payload.qaReport !== undefined) {
        setQaReport(payload.qaReport ?? null);
      }
      if (!response.ok) {
        setError(payload.detail || `Rerun bị chặn (HTTP ${response.status}).`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi kết nối khi rerun pipeline V7.');
    } finally {
      setRerunningStage(null);
    }
  }

  useEffect(() => {
    const initial = initialRunId.trim();
    if (initial) {
      setRunId(initial);
      void fetchRun(initial);
    }
    // Only auto-load when the query param changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialRunId]);

  const stages: PipelineStage[] =
    manifest && Array.isArray(manifest.stages) && manifest.stages.length > 0
      ? manifest.stages.map((stage, idx) => ({
          ...stage,
          index: typeof stage.index === 'number' ? stage.index : idx,
          name: stage.name || STAGE_LABELS[idx] || `stage_${idx}`,
        }))
      : STAGE_LABELS.map((name, index) => ({
          index,
          name,
          status: 'pending',
          attempts: 0,
          warnings: [],
        }));
  const missingAssets = manifest && Array.isArray(manifest.missingAssets) ? manifest.missingAssets : [];
  const blockingFailures = qaReport?.blockingFailures ?? [];
  const panelBusy = loading || rerunningStage !== null;

  return (
    <aside
      style={{
        position: 'fixed',
        top: '12px',
        right: '12px',
        width: '460px',
        maxWidth: 'calc(100vw - 24px)',
        maxHeight: 'calc(100vh - 24px)',
        overflow: 'auto',
        zIndex: 1000,
        background: 'rgba(8, 12, 20, 0.95)',
        color: '#e5e7eb',
        border: '1px solid rgba(148, 163, 184, 0.35)',
        borderRadius: '12px',
        padding: '14px',
        fontFamily: 'ui-sans-serif, system-ui, -apple-system, sans-serif',
        fontSize: '12px',
        boxShadow: '0 16px 48px rgba(0, 0, 0, 0.45)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
        <strong style={{ fontSize: '14px' }}>V7 Pipeline · 8 Stage</strong>
        <span style={{ color: statusColor(manifest?.status), fontWeight: 600 }}>
          {manifest?.status || 'chưa tải run'}
        </span>
      </div>

      <div style={{ display: 'flex', gap: '6px', marginTop: '10px' }}>
        <input
          value={runId}
          onChange={(event) => setRunId(event.target.value)}
          placeholder="run_id (hoặc ?pipelineRunId=...)"
          style={{
            flex: 1,
            minWidth: 0,
            background: '#0f172a',
            color: '#e5e7eb',
            border: '1px solid rgba(148, 163, 184, 0.35)',
            borderRadius: '6px',
            padding: '6px 8px',
            fontSize: '12px',
          }}
        />
        <button
          type="button"
          onClick={() => void fetchRun(runId)}
          disabled={panelBusy}
          style={{
            background: '#2563eb',
            color: '#ffffff',
            border: 'none',
            borderRadius: '6px',
            padding: '6px 10px',
            cursor: panelBusy ? 'not-allowed' : 'pointer',
            opacity: panelBusy ? 0.55 : 1,
          }}
        >
          {loading ? 'Đang tải…' : 'Tải trạng thái'}
        </button>
      </div>

      {error && (
        <div
          style={{
            marginTop: '10px',
            padding: '8px 10px',
            borderRadius: '6px',
            background: 'rgba(127, 29, 29, 0.45)',
            border: '1px solid rgba(248, 113, 113, 0.55)',
            color: '#fecaca',
          }}
        >
          {error}
        </div>
      )}

      {qaReport && (
        <div
          style={{
            marginTop: '10px',
            padding: '8px 10px',
            borderRadius: '6px',
            background: qaReport.passed ? 'rgba(6, 78, 59, 0.4)' : 'rgba(127, 29, 29, 0.45)',
            border: `1px solid ${qaReport.passed ? 'rgba(52, 211, 153, 0.45)' : 'rgba(248, 113, 113, 0.55)'}`,
          }}
        >
          <div style={{ fontWeight: 700, color: qaReport.passed ? '#6ee7b7' : '#fca5a5' }}>
            {qaReport.passed ? 'QA Gate PASSED' : 'QA Gate BLOCKED'}
          </div>
          {qaReport.summary && <div style={{ marginTop: '4px', color: '#cbd5e1' }}>{qaReport.summary}</div>}
          {blockingFailures.length > 0 && (
            <div style={{ marginTop: '4px', color: '#fca5a5' }}>
              QA blocking: {blockingFailures.join(', ')}
            </div>
          )}
        </div>
      )}

      {missingAssets.length > 0 && (
        <div
          style={{
            marginTop: '10px',
            padding: '8px 10px',
            borderRadius: '6px',
            background: 'rgba(120, 53, 15, 0.35)',
            border: '1px solid rgba(251, 191, 36, 0.4)',
            color: '#fde68a',
          }}
        >
          <strong>Missing assets (warning, không fallback giả):</strong>
          {missingAssets.map((warning, index) => (
            <div key={`manifest-missing-${index}`} style={{ marginTop: '3px' }}>
              {formatWarning(warning)}
            </div>
          ))}
        </div>
      )}

      <div
        style={{
          marginTop: '10px',
          border: '1px solid rgba(148, 163, 184, 0.25)',
          borderRadius: '8px',
          overflow: 'hidden',
        }}
      >
        {stages.map((stage, rowIndex) => {
          const stageIndex = stage.index ?? rowIndex;
          const stageWarnings = Array.isArray(stage.warnings) ? stage.warnings : [];
          const qaBlockingForStage =
            stage.name === 'qa_gate' && blockingFailures.length > 0 ? blockingFailures : [];
          const missingForStage =
            stage.name === 'assets' && missingAssets.length > 0 ? missingAssets : [];
          const stageRunning = rerunningStage === stageIndex;
          return (
            <div
              key={`${stageIndex}-${stage.name || rowIndex}`}
              style={{
                padding: '9px 10px',
                borderTop: rowIndex === 0 ? 'none' : '1px solid rgba(148, 163, 184, 0.18)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', minWidth: 0 }}>
                  <strong style={{ whiteSpace: 'nowrap' }}>
                    {stageIndex}: {stage.name}
                  </strong>
                  <span
                    style={{
                      color: statusColor(stage.status),
                      border: `1px solid ${statusColor(stage.status)}`,
                      borderRadius: '999px',
                      padding: '1px 6px',
                      fontSize: '10px',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {stage.status || 'pending'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void rerunFromStage(stageIndex)}
                  disabled={panelBusy || !loadedRunId}
                  style={{
                    background: 'transparent',
                    color: panelBusy || !loadedRunId ? '#64748b' : '#93c5fd',
                    border: '1px solid rgba(147, 197, 253, 0.35)',
                    borderRadius: '5px',
                    padding: '4px 6px',
                    fontSize: '10px',
                    cursor: panelBusy || !loadedRunId ? 'not-allowed' : 'pointer',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {stageRunning ? 'Đang chạy lại…' : 'Chạy lại từ stage này'}
                </button>
              </div>
              <div style={{ marginTop: '4px', color: '#94a3b8', fontSize: '10px' }}>
                attempts: {stage.attempts ?? 0}
                {stage.cacheHit ? ' · cache hit' : ''}
                {stage.error ? ` · ${stage.error}` : ''}
              </div>
              {(missingForStage.length > 0 || qaBlockingForStage.length > 0 || stageWarnings.length > 0) && (
                <div style={{ marginTop: '4px' }}>
                  {missingForStage.map((warning, index) => (
                    <div key={`stage-missing-${index}`} style={{ color: '#fbbf24', fontSize: '10px' }}>
                      missing asset: {formatWarning(warning)}
                    </div>
                  ))}
                  {qaBlockingForStage.map((failure, index) => (
                    <div key={`stage-qa-${index}`} style={{ color: '#f87171', fontSize: '10px' }}>
                      QA blocking: {failure}
                    </div>
                  ))}
                  {stageWarnings.map((warning, index) => (
                    <div key={`stage-warning-${index}`} style={{ color: '#fcd34d', fontSize: '10px' }}>
                      warning: {formatWarning(warning)}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </aside>
  );
};

export default V7PipelineStatusPanel;
