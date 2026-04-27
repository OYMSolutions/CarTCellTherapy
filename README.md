# CAR T-Cell Therapy — AI-Powered Medical Explainer Video Pipeline

> A fully agentic, multi-model pipeline that transforms a medical content brief into a polished 1:40 animated explainer video — autonomously, end-to-end.

**Client:** On Your Mark Solutions  
**Deliverable:** 100-second animated video explaining the αPD-L1-IL-12 CAR T-Cell therapy mechanism of action  
**Tech Stack:** Claude Opus/Sonnet/Haiku · Gemini Veo 2 · Gemini TTS · Gemini 1.5 Pro · FFmpeg

---

## What This Is

This project is a **7-agent agentic pipeline** built inside Claude Code. Each agent is a specialist — given a role, a model, and a SKILL.md that tells it exactly what to do. The Project Manager orchestrates all work, gates approvals, and loops failing agents back for revisions (up to 3 times) before escalating to a human.

The result: drop in a content brief, get back a medically accurate, stylistically consistent animated explainer video.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    PROJECT MANAGER AGENT                      │
│      Claude Opus · orchestrates · gates · revision loops     │
└───┬──────────┬──────────┬──────────┬──────────┬─────────────┘
    │          │          │          │          │
    ▼          ▼          ▼          ▼          ▼
SCRIPT     SCENE      VIDEO     VOICEOVER  SUBTITLE
WRITER     PARSER   SYNTHESIZER  ARTIST    ENCODER
Claude    Claude    Gemini     Gemini     FFmpeg +
Sonnet    Haiku     Veo 2      TTS        Gemini
    │          │          │          │          │
    └──────────┴──────────┴──────────┴──────────┘
                           │
                           ▼
                    QA REVIEWER AGENT
                  Gemini 1.5 Pro · 6 dimensions
                  (loops back to PM on failure)
```

---

## Pipeline Execution Order

| Step | Agent | Input | Output |
|------|-------|-------|--------|
| 1 | **Project Manager** | Reference video + content brief | `STYLE_GUIDE.json` |
| 2 | **Script Writer** | Style guide + brief | `SCRIPT.md` (~217 words, 100s) |
| 3 | **Scene Parser** | `SCRIPT.md` | `SCENES.json` + Veo 2 prompts |
| 4 *(parallel)* | **Video Synthesizer** | `SCENES.json` | `final_draft.mp4` (silent) |
| 4 *(parallel)* | **Voiceover Artist** | `SCRIPT.md` | `narration.mp3` + timestamps |
| 5 | **Subtitle Encoder** | Draft video + narration | `final_with_subs.mp4` |
| 6 | **QA Reviewer** | Final video + reference | `QA_REPORT.json` |
| 7 | **Project Manager gate** | QA report | `FINAL_VIDEO.mp4` or revision loop |

---

## Agent Skills

Each agent is defined by a `SKILL.md` — a structured prompt file Claude Code loads at invocation.

| Agent | Skill File | Model |
|-------|-----------|-------|
| Project Manager | [`.claude/skills/project-manager/SKILL.md`](.claude/skills/project-manager/SKILL.md) | Claude Opus |
| Script Writer | [`.claude/skills/script-writer/SKILL.md`](.claude/skills/script-writer/SKILL.md) | Claude Sonnet |
| Scene Parser | [`.claude/skills/scene-parser/SKILL.md`](.claude/skills/scene-parser/SKILL.md) | Claude Haiku |
| Video Synthesizer | [`.claude/skills/video-synthesizer/SKILL.md`](.claude/skills/video-synthesizer/SKILL.md) | Gemini Veo 2 |
| Voiceover Artist | [`.claude/skills/voiceover-artist/SKILL.md`](.claude/skills/voiceover-artist/SKILL.md) | Gemini TTS |
| Subtitle Encoder | [`.claude/skills/subtitle-encoder/SKILL.md`](.claude/skills/subtitle-encoder/SKILL.md) | FFmpeg + Gemini |
| QA Reviewer | [`.claude/skills/qa-reviewer/SKILL.md`](.claude/skills/qa-reviewer/SKILL.md) | Gemini 1.5 Pro |

---

## QA Pass Thresholds

The QA Reviewer enforces 6 dimensions. Failure routes back to the responsible agent, not a full restart.

| Dimension | Threshold | Failing Agent |
|-----------|-----------|---------------|
| Style match score | ≥ 0.80 | Video Synthesizer |
| A/V sync drift | ≤ 200ms | Subtitle Encoder |
| Subtitle accuracy | ≥ 0.95 | Subtitle Encoder |
| Scene completeness | 0 missing, ±5% duration | Video Synthesizer |
| Medical accuracy | No unsupported claims | Script Writer (full re-run) |
| Pacing | ±15% of 100s target | Scene Parser |

---

## Content: αPD-L1-IL-12 Mechanism of Action

The video explains a first-in-class bifunctional fusion protein that combines:
- **αPD-L1** checkpoint inhibition (anchors to PD-L1 on tumor cells)
- **IL-12** cytokine activation (delivered locally, avoiding systemic toxicity)

Integrated into CAR-T cells, it addresses three fundamental failures of first-gen CAR-T in solid tumors: infiltration/survival, immunosuppressive TME, and systemic toxicity.

Full scene breakdown: [`inputs/content_brief.md`](inputs/content_brief.md)  
Director's treatment: [`inputs/directors_treatment.md`](inputs/directors_treatment.md)

---

## Project Structure

```
.
├── agents/                     # Python agent implementations
│   ├── project_manager.py
│   ├── script_writer.py
│   ├── scene_parser.py
│   ├── video_synthesizer.py
│   ├── voiceover_artist.py
│   ├── subtitle_encoder.py
│   └── qa_reviewer.py
├── .claude/
│   ├── CLAUDE.md               # Project context for Claude Code
│   └── skills/                 # Agent SKILL.md definitions (7 agents)
├── inputs/
│   ├── content_brief.md        # Medical content + scene breakdown
│   └── directors_treatment.md  # Scene-by-scene visual direction
├── docs/
│   ├── ARCHITECTURE.md         # Full data flow + Gemini integration details
│   └── README.md               # Quick-start reference
├── pipeline.py                 # CLI entrypoint
├── pipeline_impl.py            # Core orchestration logic
├── pipeline_impl_cartcell.py   # Project-specific pipeline variant
├── status_server.py            # Real-time pipeline status HTTP server
├── requirements.txt
├── setup.sh
└── .env.example                # API key template
```

---

## Getting Started

### Prerequisites

| Tool | Install |
|------|---------|
| Python 3.9+ | Built-in or `pyenv` |
| FFmpeg | `brew install ffmpeg` |
| Gemini API key | [Google AI Studio](https://aistudio.google.com) |

### Setup

```bash
# 1. Clone
git clone https://github.com/OYMSolutions/CarTCellTherapy.git
cd CarTCellTherapy

# 2. Bootstrap environment
bash setup.sh

# 3. Configure API keys
cp .env.example .env
nano .env   # fill in GEMINI_API_KEY

# 4. Add your reference video (style target)
# Place your reference MP4 at: inputs/reference_video.mp4

# 5. Activate and run
source .venv/bin/activate
python pipeline.py
```

### Skip to a specific stage

```bash
python pipeline_impl.py --skip-to script     # skip style extraction
python pipeline_impl.py --skip-to scenes     # skip scripting
python pipeline_impl.py --skip-to video      # skip scene parsing
python pipeline_impl.py --max-revisions 0    # disable QA revision loop
```

### Monitor live progress

```bash
python status_server.py   # starts HTTP server at localhost:8080
```

---

## Output Files

| File | Producer |
|------|----------|
| `outputs/STYLE_GUIDE.json` | Project Manager |
| `outputs/SCRIPT.md` | Script Writer |
| `outputs/SCENES.json` | Scene Parser |
| `outputs/final_draft.mp4` | Video Synthesizer |
| `outputs/narration.mp3` | Voiceover Artist |
| `outputs/NARRATION_TIMESTAMPS.json` | Voiceover Artist |
| `outputs/narration.srt` | Subtitle Encoder |
| `outputs/final_with_subs.mp4` | Subtitle Encoder |
| `outputs/QA_REPORT.json` | QA Reviewer |
| `outputs/FINAL_VIDEO.mp4` | Project Manager (approved) |

---

## Gemini Integration

| Agent | API Used |
|-------|---------|
| Project Manager | `gemini-1.5-pro` — video understanding, style fingerprinting |
| Video Synthesizer | `veo-2.0-generate-001` — animated clip generation (max 8s/clip) |
| Voiceover Artist | `gemini-2.0-flash-preview-tts` — narration synthesis |
| Voiceover Artist | `gemini-1.5-pro` — word-level timestamp extraction |
| QA Reviewer | `gemini-1.5-pro` — multi-video comparison, subtitle verification |

---

## Architecture Deep Dive

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full data flow, Gemini integration details, file naming conventions, and QA criteria.

---

*Built by [On Your Mark Solutions](https://onyourmarksolutions.com)*
