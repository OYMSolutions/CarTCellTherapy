# CAR T-Cell Therapy Animated Explainer — Agentic Pipeline

## Project Overview

**Deliverable:** 1:40 animated explainer video about CAR T-Cell therapy
**Client:** On Your Mark Solutions
**Reference:** `inputs/reference_video.mp4`

## Quick Start

```bash
# 1. Bootstrap environment
bash setup.sh

# 2. Fill in your API keys
nano .env

# 3. Export Google Doc content brief to inputs/content_brief.md
# Doc: https://docs.google.com/document/d/1mXyBfBUou_oYLp00B5ptHQjBuTqN8Fp8lQseFNhbrW4/edit

# 4. Activate environment
source .venv/bin/activate

# 5. Run the full pipeline
python pipeline.py
```

## Agent Skills Directory

| Agent | Skill File |
|-------|-----------|
| Project Manager | `.claude/skills/project-manager/SKILL.md` |
| Script Writer | `.claude/skills/script-writer/SKILL.md` |
| Scene Parser | `.claude/skills/scene-parser/SKILL.md` |
| Video Synthesizer | `.claude/skills/video-synthesizer/SKILL.md` |
| Voiceover Artist | `.claude/skills/voiceover-artist/SKILL.md` |
| Subtitle Encoder | `.claude/skills/subtitle-encoder/SKILL.md` |
| QA Reviewer | `.claude/skills/qa-reviewer/SKILL.md` |

## Architecture
See `docs/ARCHITECTURE.md` for full data flow diagrams and QA criteria.

## Outputs
All outputs land in `outputs/`. The final deliverable is `outputs/FINAL_VIDEO.mp4`.

## Prerequisites

| Requirement | Install |
|-------------|---------|
| FFmpeg | `brew install ffmpeg` |
| Python 3.9+ | Already available |
| GEMINI_API_KEY | [Google AI Studio](https://aistudio.google.com) |
| ELEVENLABS_API_KEY | [ElevenLabs](https://elevenlabs.io) (optional) |
