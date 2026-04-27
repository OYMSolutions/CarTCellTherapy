# CAR T-Cell Therapy Explainer Video — Agentic Ecosystem Architecture

## Overview

This system produces a medically accurate, stylistically consistent animated explainer video
about how CAR T-Cell therapy works within the human body. The pipeline is fully agentic, driven
by a **Project Manager** (master orchestrator) that coordinates six specialist agents through
a closed-loop review cycle powered by Gemini.

**Target:** 1:40 (100 seconds) animated explainer video

---

## Agent Team

```
┌──────────────────────────────────────────────────────────────┐
│                    PROJECT MANAGER AGENT                      │
│   Orchestrates all work, gates approvals, loops on failure   │
└───────┬─────────┬──────────┬──────────┬──────────┬──────────┘
        │         │          │          │          │
        ▼         ▼          ▼          ▼          ▼
  SCRIPT      SCENE      VIDEO      VOICEOVER  SUBTITLE
  WRITER      PARSER   SYNTHESIZER   ARTIST    ENCODER
        │         │          │          │          │
        └─────────┴──────────┴──────────┴──────────┘
                              │
                              ▼
                       QA REVIEWER AGENT
                    (loops back to PM if fail)
```

---

## Agent Roster

| # | Agent | Primary Role | Key Tool |
|---|-------|-------------|----------|
| 1 | **Project Manager** | Master orchestrator, approval gating | Claude (Opus) |
| 2 | **Script Writer** | Creates scene-by-scene script from brief | Claude (Sonnet) |
| 3 | **Scene Parser** | Decomposes script into structured scene JSON | Claude (Haiku) |
| 4 | **Video Synthesizer** | Generates animated video frames/clips per scene | Gemini Veo 2 |
| 5 | **Voiceover Artist** | Converts script text to narration audio | Gemini TTS / ElevenLabs |
| 6 | **Subtitle Encoder** | Burns timed subtitles onto video | FFmpeg + Gemini |
| 7 | **QA Reviewer** | Validates style, sync, medical accuracy | Gemini 1.5 Pro (video understanding) |

---

## Data Flow

```
INPUT PACKAGE
  ├── inputs/reference_video.mp4       → Style analysis target (50.9MB)
  ├── inputs/content_brief.md          → Scene descriptions + medical content
  └── inputs/drug_imagery/             → Reference images for drug/body visuals

       │
       ▼
[1] PROJECT MANAGER
    - Ingests input package
    - Extracts style fingerprint from reference video (via Gemini)
    - Creates project brief + STYLE_GUIDE.json
    - Queues tasks for all downstream agents

       │
       ▼
[2] SCRIPT WRITER
    - Reads content_brief.md + STYLE_GUIDE.json
    - Writes full narration script with scene markers (~217 words, 100s)
    - Outputs: SCRIPT.md

       │
       ▼
[3] SCENE PARSER
    - Ingests SCRIPT.md
    - Outputs: SCENES.json (scene number, duration, visuals, narration text, mood)
    - Engineers Gemini Veo prompts per scene

       │
       ▼
[4] VIDEO SYNTHESIZER  ←─── STYLE_GUIDE.json + reference frames
    - For each scene in SCENES.json, calls Gemini Veo 2 to generate animation
    - Chunks scenes >8s into sub-clips, concatenates
    - Assembles scenes into final_draft.mp4 (silent, ~100s)
    - Outputs: final_draft.mp4

       │              ┌──────────────────────┐
       ├──────────────▶  [5] VOICEOVER ARTIST │
       │              │  Generates narration  │
       │              │  Outputs: narration.mp3│
       │              └──────────┬───────────┘
       │                         │
       ▼                         ▼
[6] SUBTITLE ENCODER
    - Aligns narration.mp3 timestamps with SCENES.json
    - Burns subtitles onto final_draft.mp4
    - Outputs: final_with_subs.mp4

       │
       ▼
[7] QA REVIEWER
    - Uploads final_with_subs.mp4 + reference_video.mp4 to Gemini
    - Runs style check, sync check, content check
    - Outputs: QA_REPORT.json

       │
       ▼
[1] PROJECT MANAGER (review gate)
    - If QA passes all criteria → deliver final video
    - If QA fails → identify failing agent, re-queue with correction brief
    - Max 3 revision loops before escalating to human
```

---

## Gemini Integration Points

| Agent | Gemini Feature Used |
|-------|---------------------|
| Project Manager | Video understanding (style extraction from reference) |
| Video Synthesizer | Veo 2 video generation API (veo-2.0-generate-001) |
| Voiceover Artist | Gemini TTS (gemini-2.0-flash-preview-tts) + 1.5 Pro for timestamps |
| QA Reviewer | Gemini 1.5 Pro video analysis (multi-frame understanding) |

---

## QA Criteria (enforced by QA Reviewer)

1. **Style Match Score ≥ 0.80** — Color palette, motion style, typography must resemble reference
2. **Audio-Visual Sync ≤ 200ms drift** — Narration must match scene transitions
3. **Subtitle Accuracy ≥ 95%** — Word-level match between narration audio and on-screen text
4. **Scene Completeness** — Every scene in SCENES.json must appear in final video
5. **Medical Content Accuracy** — All CAR T-Cell mechanism claims validated against content brief
6. **Pacing** — Total duration within ±15% of 100-second target

---

## File Naming Conventions

```
outputs/
├── STYLE_GUIDE.json        ← PM produces after reference video analysis
├── PROJECT_BRIEF.md        ← PM internal planning doc
├── SCRIPT.md               ← Script Writer output
├── SCENES.json             ← Scene Parser output
├── clips/                  ← Video Synthesizer per-scene clips
│   ├── scene_001.mp4
│   ├── scene_002.mp4
│   └── concat.txt
├── VIDEO_SYNTHESIS_LOG.json← Per-scene generation metadata
├── narration.wav           ← Voiceover Artist raw audio
├── narration.mp3           ← Voiceover Artist final audio
├── NARRATION_TIMESTAMPS.json← Word-level timing map
├── final_draft.mp4         ← Video Synthesizer output (no audio/subs)
├── narration.srt           ← Subtitle Encoder SRT file
├── final_with_subs.mp4     ← Subtitle Encoder output (with audio + burned subs)
├── final_with_subs_accessible.mp4 ← Soft subtitle track version
├── SUBTITLE_SYNC_REPORT.json
├── QA_REPORT.json          ← QA Reviewer output
├── QA_APPROVED.flag        ← Created when QA passes
├── FINAL_VIDEO.mp4         ← PM-approved deliverable
├── DELIVERY_MANIFEST.json  ← Final manifest with checksums
└── pipeline.log            ← Full pipeline run log
```
