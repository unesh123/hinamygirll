---
name: cinema-video-director-craft
description: Director blueprint rules for beat-snapped short-form reels, kinetic typography safe framing, color grading, audio-ducked sound design, and contact-sheet visual review.
---

# Cinema & Video Director Craft

When analyzing reference reels or generating MP4 edits/motion graphics:
1. **Grounding From Real Analysis First:** Always inspect real metadata (aspect, duration, FPS, audio presence), FFmpeg cut timestamps, OpenCV optical flow energy, and `librosa` BPM/beat grid before choosing shot pacing.
2. **2-Second Hook Rule:** Open on peak motion or the strongest visual focal point inside `[0.0s, 2.2s]`. Never waste the opening on slow blank fades or unreadable filler copy.
3. **Beat-Snapped Pacing & Safe Framing:** Snap shot transitions onto detected beat timestamps when music exists. Keep all titles strictly inside safe margins (12% side padding, 18% bottom padding on `9:16` vertical video) so captions never clip or cover faces.
4. **Honest Limits & Clean Audio:** Match color grade (`warmFilm`, `tealOrange`, `noir`, `neon`) to extracted reference polarity and dominant palette. Never claim cel-shaded character acting or lip-sync from procedural 2D shapes; report generative model requirements honestly.
5. **Contact-Sheet Visual Critique:** Review real rendered start/mid/end frames (not blank-byte checks alone). If a render scores `< 8.5/10`, fix the exact named defects (clipping, letterbox bars, contrast, pacing) and re-render before finalizing.
