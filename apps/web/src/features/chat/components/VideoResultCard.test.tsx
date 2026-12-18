import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { GenericResultRenderer } from './GenericResultRenderer';

const success = {
  status: 'success',
  format: 'mp4',
  docId: '0b6f4f9e-1c2a-4d8e-9f00-1234567890ab',
  title: 'Hina can make videos',
  filename: 'hina-can-make-videos.mp4',
  downloadUrl: '/api/v1/generated-docs/0b6f4f9e-1c2a-4d8e-9f00-1234567890ab',
  playUrl: '/api/v1/generated-docs/0b6f4f9e-1c2a-4d8e-9f00-1234567890ab?inline=true',
  duration: 12,
  width: 1920,
  height: 1080,
  fps: 30,
  renderSeconds: 41.2,
  warnings: [],
};

describe('render_html_video results', () => {
  it('play inline as a video, not a document card', () => {
    const { container } = render(<GenericResultRenderer toolName="render_html_video" result={success} />);
    const video = container.querySelector('video');
    expect(video).not.toBeNull();
    expect(video?.getAttribute('src')).toBe(success.playUrl);
    expect(screen.getByText('Hina can make videos')).toBeTruthy();
    expect(screen.getByText(/1920×1080/)).toBeTruthy();
    const link = screen.getByText(/Download MP4/).closest('a');
    expect(link?.getAttribute('href')).toContain('filename=hina-can-make-videos.mp4');
    expect(screen.queryByText('PDF')).toBeNull();
  });

  it('show render warnings so a broken frame is visible', () => {
    render(<GenericResultRenderer toolName="render_html_video" result={{ ...success, warnings: ['Frames at [0.0]s are a single flat colour'] }} />);
    expect(screen.getByText(/single flat colour/)).toBeTruthy();
  });

  it('show a clear failure instead of a dead player', () => {
    const { container } = render(<GenericResultRenderer toolName="render_html_video" result={{ status: 'error', error: 'ffmpeg is not installed' }} />);
    expect(container.querySelector('video')).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain('ffmpeg is not installed');
  });
});
