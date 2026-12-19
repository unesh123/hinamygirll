import { AlertTriangle, Download, Film, Volume2, VolumeX } from 'lucide-react';

export interface VideoResultData {
  status?: string;
  error?: string;
  title?: string;
  filename?: string;
  playUrl?: string;
  downloadUrl?: string;
  docId?: string;
  duration?: number;
  width?: number;
  height?: number;
  fps?: number;
  renderSeconds?: number;
  warnings?: string[];
  audio?: VideoAudio;
}

export interface VideoAudio {
  silent?: boolean;
  voiceLines?: number;
  music?: string | null;
  soundEffects?: string[];
  captions?: number;
  hasAudio?: boolean;
  lufs?: number | null;
  speechCheck?: { coverage: number; transcript?: string };
}

export function soundSummary(audio?: VideoAudio): string {
  if (!audio || audio.silent || audio.hasAudio === false) return 'No sound';
  const parts = [
    audio.voiceLines ? `voiceover (${audio.voiceLines} line${audio.voiceLines === 1 ? '' : 's'})` : null,
    audio.music ? 'music' : null,
    audio.soundEffects && audio.soundEffects.length ? `${audio.soundEffects.length} sound effect${audio.soundEffects.length === 1 ? '' : 's'}` : null,
    audio.captions ? 'captions' : null,
    typeof audio.lufs === 'number' ? `${audio.lufs} LUFS` : null,
    audio.speechCheck ? `${Math.round(audio.speechCheck.coverage * 100)}% of script heard back` : null,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : 'Sound';
}

export function isVideoResult(toolName: string, data: any): boolean {
  return toolName === 'render_html_video' || (data && data.format === 'mp4' && Boolean(data.docId || data.downloadUrl));
}

export function VideoResultCard({ data }: { data: VideoResultData }) {
  if (data.status === 'error' || data.error) {
    return (
      <div role="alert" style={{ marginTop: 12, padding: 12, borderRadius: 12, background: 'rgba(239, 68, 68, 0.08)', border: '1px solid rgba(239, 68, 68, 0.25)' }}>
        <div style={{ color: '#ef4444', fontWeight: 650, fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: 6 }}>
          <AlertTriangle size={14} /> Video render failed
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.78rem', margin: '6px 0 0' }}>{data.error || 'The video could not be rendered.'}</p>
      </div>
    );
  }
  const base = data.downloadUrl || (data.docId ? `/api/v1/generated-docs/${data.docId}` : '');
  const playUrl = data.playUrl || (base ? `${base}${base.includes('?') ? '&' : '?'}inline=true` : '');
  const filename = data.filename || 'video.mp4';
  const downloadUrl = base ? `${base}${base.includes('?') ? '&' : '?'}filename=${encodeURIComponent(filename)}` : '';
  const portrait = (data.height || 0) > (data.width || 0);
  const facts = [
    data.duration ? `${Math.round(data.duration * 10) / 10}s` : null,
    data.width && data.height ? `${data.width}×${data.height}` : null,
    data.fps ? `${data.fps} fps` : null,
    data.renderSeconds ? `rendered in ${data.renderSeconds}s` : null,
  ].filter(Boolean);

  return (
    <figure data-testid="video-result" style={{ margin: '14px 0 0', borderRadius: 14, overflow: 'hidden', border: '1px solid rgba(244, 114, 182, 0.3)', background: 'rgba(20, 16, 28, 0.7)' }}>
      {playUrl && (
        <video
          src={playUrl}
          controls
          playsInline
          preload="metadata"
          style={{ display: 'block', width: '100%', maxHeight: portrait ? 560 : 420, background: '#000', objectFit: 'contain' }}
        />
      )}
      <figcaption style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '10px 14px', flexWrap: 'wrap' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
          <Film size={16} aria-hidden />
          <span style={{ fontWeight: 700, fontSize: '0.85rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{data.title || filename}</span>
          {facts.length > 0 && <span style={{ color: 'var(--text-secondary)', fontSize: '0.75rem' }}>{facts.join(' · ')}</span>}
        </span>
        {downloadUrl && (
          <a href={downloadUrl} download={filename} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.78rem', fontWeight: 650 }}>
            <Download size={14} aria-hidden /> Download MP4
          </a>
        )}
      </figcaption>
      {data.audio && (
        <div data-testid="video-sound" style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '0 14px 10px', color: 'var(--text-secondary)', fontSize: '0.74rem' }}>
          {data.audio.silent || data.audio.hasAudio === false ? <VolumeX size={13} aria-hidden /> : <Volume2 size={13} aria-hidden />}
          <span>{soundSummary(data.audio)}</span>
        </div>
      )}
      {data.warnings && data.warnings.length > 0 && (
        <ul style={{ margin: 0, padding: '0 14px 12px 32px', color: '#f59e0b', fontSize: '0.74rem' }}>
          {data.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
    </figure>
  );
}
