# CAR T-Cell Therapy Animated Explainer — Project Context

## Project Brief
**Deliverable:** 1:40 (100 seconds) animated explainer video about CAR T-Cell Therapy
**Client:** On Your Mark Solutions
**Reference Video:** `inputs/reference_video.mp4` (50.9MB — visual style target)
**Content Brief:** `inputs/content_brief.md` (export from Google Doc ID: `1mXyBfBUou_oYLp00B5ptHQjBuTqN8Fp8lQseFNhbrW4`)
**Drug Imagery:** `inputs/drug_imagery/` (add any reference images here)

---

## Agent Team

| Agent | Role | Model | Skill |
|-------|------|-------|-------|
| **Project Manager** | Master orchestrator — ALWAYS start here | Claude Opus | `.claude/skills/project-manager/SKILL.md` |
| **Script Writer** | Content brief → scene-by-scene narration script | Claude Sonnet | `.claude/skills/script-writer/SKILL.md` |
| **Scene Parser** | Script → SCENES.json + Gemini Veo prompts | Claude Haiku | `.claude/skills/scene-parser/SKILL.md` |
| **Video Synthesizer** | SCENES.json → animated clips via Gemini Veo 2 | Gemini Veo 2 | `.claude/skills/video-synthesizer/SKILL.md` |
| **Voiceover Artist** | Script → narration audio via Gemini TTS | Gemini TTS | `.claude/skills/voiceover-artist/SKILL.md` |
| **Subtitle Encoder** | Mux audio + burn timed subtitles via FFmpeg | FFmpeg + Gemini | `.claude/skills/subtitle-encoder/SKILL.md` |
| **QA Reviewer** | 6-dimension quality check via Gemini video understanding | Gemini 1.5 Pro | `.claude/skills/qa-reviewer/SKILL.md` |

---

## How to Start the Pipeline

```bash
# 1. Activate environment
source .venv/bin/activate

# 2. Ensure API keys are set
export GEMINI_API_KEY="your_key"          # required
export ELEVENLABS_API_KEY="your_key"      # optional fallback TTS

# 3. Run the full pipeline
python pipeline.py \
  --reference inputs/reference_video.mp4 \
  --brief inputs/content_brief.md \
  --imagery inputs/drug_imagery/ \
  --max-revisions 3
```

**Or invoke skills directly** — always start with the `project-manager` skill.

---

## Pipeline Execution Order

```
1. Project Manager  → analyze reference video → outputs/STYLE_GUIDE.json
2. Script Writer    → write narration script  → outputs/SCRIPT.md
3. Scene Parser     → build scene manifest    → outputs/SCENES.json
4. Video Synthesizer } parallel               → outputs/final_draft.mp4
5. Voiceover Artist  }                        → outputs/narration.mp3
6. Subtitle Encoder → mux + burn subs         → outputs/final_with_subs.mp4
7. QA Reviewer      → 6-dimension check       → outputs/QA_REPORT.json
8. PM approval gate → if pass → FINAL_VIDEO.mp4, else loop (max 3x)
```

---

## Output Files

| File | Producer | Purpose |
|------|----------|---------|
| `outputs/STYLE_GUIDE.json` | Project Manager | Gemini-extracted visual fingerprint of reference video |
| `outputs/SCRIPT.md` | Script Writer | Scene-by-scene narration script |
| `outputs/SCENES.json` | Scene Parser | Machine manifest driving video + subtitle generation |
| `outputs/final_draft.mp4` | Video Synthesizer | Silent assembled video (all scenes) |
| `outputs/narration.mp3` | Voiceover Artist | Narration audio |
| `outputs/NARRATION_TIMESTAMPS.json` | Voiceover Artist | Word-level timing for subtitle alignment |
| `outputs/narration.srt` | Subtitle Encoder | SRT subtitle file |
| `outputs/final_with_subs.mp4` | Subtitle Encoder | Video + audio + burned subtitles |
| `outputs/QA_REPORT.json` | QA Reviewer | 6-dimension pass/fail report |
| `outputs/FINAL_VIDEO.mp4` | Project Manager | Approved deliverable |
| `outputs/DELIVERY_MANIFEST.json` | Project Manager | Final manifest with checksums |

---

## QA Pass Thresholds (enforced by QA Reviewer)

| Dimension | Threshold | Failing Agent |
|-----------|-----------|---------------|
| Style match score | ≥ 0.80 | Video Synthesizer |
| A/V sync drift | ≤ 200ms | Subtitle Encoder |
| Subtitle accuracy | ≥ 0.95 | Subtitle Encoder |
| Scene completeness | 0 missing scenes, ±5% duration | Video Synthesizer |
| Medical accuracy | No unsupported claims | Script Writer (full re-run) |
| Pacing | Within ±15% of target duration | Scene Parser |

---

## Gemini Integration Points

| Agent | Gemini Feature |
|-------|---------------|
| Project Manager | `gemini-1.5-pro` video understanding — style extraction |
| Video Synthesizer | `veo-2.0-generate-001` — video generation (max 8s/clip, chunk longer) |
| Voiceover Artist | `gemini-2.0-flash-preview-tts` — TTS with SSML; `gemini-1.5-pro` for word timestamps |
| QA Reviewer | `gemini-1.5-pro` — multi-video comparison, subtitle verification |

---

## API Keys Required

```bash
# Required
GEMINI_API_KEY=         # Google AI Studio: https://aistudio.google.com

# Optional (ElevenLabs fallback if Gemini TTS quality insufficient)
ELEVENLABS_API_KEY=
```

Copy `.env.example` → `.env` and fill in values. Load with: `source .venv/bin/activate`

---

## Prerequisites

- **FFmpeg:** `brew install ffmpeg`
- **Python 3.9+:** `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- **Content brief:** Export Google Doc → paste into `inputs/content_brief.md`
  - URL: `https://docs.google.com/document/d/1mXyBfBUou_oYLp00B5ptHQjBuTqN8Fp8lQseFNhbrW4/edit`

---

## Key Instructions for Claude

- When starting or resuming video work, **always invoke the project-manager skill first**
- The reference video `inputs/reference_video.mp4` must be analyzed via Gemini before scripting begins
- Target duration is exactly **100 seconds** (1:40) — scene durations in SCENES.json must sum to 100s ±5%
- All Gemini Veo clips max 8 seconds — scenes longer than 8s must be chunked and concatenated
- Never deliver `FINAL_VIDEO.mp4` without a passing `QA_REPORT.json`
- Use `outputs/clips/` for per-scene clip staging
- Reference the script and scene descriptions from `inputs/content_brief.md`
