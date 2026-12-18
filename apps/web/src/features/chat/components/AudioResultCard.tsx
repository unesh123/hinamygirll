import { AlertTriangle, Download, Music } from 'lucide-react';

export function isAudioResult(toolName: string, data: any): boolean {
  return toolName === 'compose_music' || (data && data.format === 'mp3' && Boolean(data.docId || data.downloadUrl));
}

export function AudioResultCard({ data }: { data: any }) {
  if (data?.status === 'error' || data?.error) {
    return (
      <div role="alert" style={{ marginTop: 12, padding: 12, borderRadius: 12, background: 'rgba(239, 68, 68, 0.08)', border: '1px solid rgba(239, 68, 68, 0.25)' }}>
        <div style={{ color: '#ef4444', fontWeight: 650, fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: 6 }}>
          <AlertTriangle size={14} /> Music generation failed
        </div>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.78rem', margin: '6px 0 0' }}>{data?.error || 'The track could not be created.'}</p>
      </div>
    );
  }
  const base = data.downloadUrl || (data.docId ? `/api/v1/generated-docs/${data.docId}` : '');
  const playUrl = data.playUrl || (base ? `${base}${base.includes('?') ? '&' : '?'}inline=true` : '');
  const filename = data.filename || 'track.mp3';
  const downloadUrl = base ? `${base}${base.includes('?') ? '&' : '?'}filename=${encodeURIComponent(filename)}` : '';
  const seconds = typeof data.durationSeconds === 'number' ? Math.round(data.durationSeconds) : null;
  return (
    <figure data-testid="audio-result" style={{ margin: '14px 0 0', padding: '12px 14px', borderRadius: 14, border: '1px solid rgba(244, 114, 182, 0.3)', background: 'rgba(20, 16, 28, 0.7)' }}>
      <figcaption style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 8, flexWrap: 'wrap' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Music size={16} aria-hidden />
          <span style={{ fontWeight: 700, fontSize: '0.85rem' }}>{data.title || filename}</span>
          <span style={{ color: 'var(--text-secondary)', fontSize: '0.75rem' }}>
            {[seconds !== null ? `${seconds}s` : null, data.instrumental ? 'instrumental' : 'vocals'].filter(Boolean).join(' · ')}
          </span>
        </span>
        {downloadUrl && (
          <a href={downloadUrl} download={filename} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.78rem', fontWeight: 650 }}>
            <Download size={14} aria-hidden /> Download MP3
          </a>
        )}
      </figcaption>
      {playUrl && <audio src={playUrl} controls preload="metadata" style={{ width: '100%' }} />}
    </figure>
  );
}
