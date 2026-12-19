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

  it('say what is in the soundtrack', () => {
    render(
      <GenericResultRenderer
        toolName="render_html_video"
        result={{ ...success, audio: { voiceLines: 3, music: 'dusk.mp3', soundEffects: ['whoosh', 'impact'], captions: 5, hasAudio: true, lufs: -14.2, speechCheck: { coverage: 0.97 } } }}
      />,
    );
    const sound = screen.getByTestId('video-sound').textContent || '';
    expect(sound).toContain('voiceover (3 lines)');
    expect(sound).toContain('music');
    expect(sound).toContain('2 sound effects');
    expect(sound).toContain('-14.2 LUFS');
    expect(sound).toContain('97% of script heard back');
  });

  it('flag a silent video', () => {
    render(<GenericResultRenderer toolName="render_html_video" result={{ ...success, audio: { silent: true } }} />);
    expect(screen.getByTestId('video-sound').textContent).toContain('No sound');
  });

  it('show a clear failure instead of a dead player', () => {
    const { container } = render(<GenericResultRenderer toolName="render_html_video" result={{ status: 'error', error: 'ffmpeg is not installed' }} />);
    expect(container.querySelector('video')).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain('ffmpeg is not installed');
  });
});

describe('compose_music results', () => {
  it('play inline as audio with a download link', () => {
    const { container } = render(
      <GenericResultRenderer
        toolName="compose_music"
        result={{ status: 'success', format: 'mp3', docId: 'abc', title: 'Kathmandu Dusk', filename: 'kathmandu_dusk.mp3', downloadUrl: '/api/v1/generated-docs/abc', playUrl: '/api/v1/generated-docs/abc?inline=true', durationSeconds: 20.4, instrumental: true }}
      />,
    );
    expect(container.querySelector('audio')?.getAttribute('src')).toBe('/api/v1/generated-docs/abc?inline=true');
    expect(screen.getByText('Kathmandu Dusk')).toBeTruthy();
    expect(screen.getByText(/20s · instrumental/)).toBeTruthy();
    expect(screen.getByText(/Download MP3/).closest('a')?.getAttribute('href')).toContain('filename=kathmandu_dusk.mp3');
  });

  it('play a live preview inline before any MP4 exists', () => {
    const preview = {
      status: 'success', format: 'html', kind: 'video-preview', preview: true,
      docId: 'aa6f4f9e-1c2a-4d8e-9f00-1234567890ab', title: 'Quick look',
      previewUrl: '/api/v1/generated-docs/aa6f4f9e-1c2a-4d8e-9f00-1234567890ab/preview',
      duration: 8, width: 1080, height: 1920, audio: { silent: true }, warnings: [],
    };
    const { container } = render(<GenericResultRenderer toolName="make_video" result={preview} />);
    const frame = container.querySelector('iframe');
    expect(frame?.getAttribute('src')).toBe(preview.previewUrl);
    expect(screen.getByTestId('video-preview')).toBeTruthy();
    expect(screen.getByText(/not rendered yet/)).toBeTruthy();
    expect(container.querySelector('video')).toBeNull();
    expect(screen.queryByText(/Website Foundry/)).toBeNull();
  });
});
