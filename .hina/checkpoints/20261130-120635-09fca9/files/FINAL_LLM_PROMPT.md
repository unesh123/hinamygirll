# HINAA Autonomous Motion & Code Studio — Final LLM Prompt & Execution Directive

## Overview
This prompt consolidates the complete multi-modal specifications, Remotion/motion-studio generation workflow, and frame-by-frame asset verification required to produce cinematic video output matching `Rem_Subaru_Cinematic_Recreation.mp4` and `tiktok_whygeez_o9_7699853486208404788.mp4`.

## Core Assets & Specifications
- **Reference Video A**: `tiktok_whygeez_o9_7699853486208404788.mp4` (576x576, 28.24 FPS, 14.77s)
- **Reference Video B**: `Rem_Subaru_Cinematic_Recreation.mp4` (1920x1080, 60.0 FPS, 33.27s)
- **Audio Track**: `reference_audio.wav` (AAC / WAV master)
- **Aspect Ratio / Resolution**: 1920x1080 (16:9 cinematic widescreen)
- **Frame Rate**: 60 FPS
- **Duration**: 33.27 seconds

## Instructions for LLM & Motion Agents
1. **Deterministic Rendering**: Utilize `render_code_animation` with precise compositions or local HTML/CSS/Canvas renderers incorporating `window.setAnimationTime(t)` or CSS keyframes.
2. **Zero-Hallucination Lyrics / Text**: Adhere strictly to known lyrics and on-screen typography without inventing unverified text.
3. **Verification**: Run `video_inspect_frames` and `workspace_verify_html` to confirm zero runtime errors and flawless visual fidelity before final delivery.