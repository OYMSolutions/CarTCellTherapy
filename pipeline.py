#!/usr/bin/env python3
"""
CAR T-Cell Therapy Animated Explainer — Agentic Pipeline Runner
Coordinates all agents through the full production workflow.

Usage:
    python pipeline.py \
        --reference inputs/reference_video.mp4 \
        --brief inputs/content_brief.md \
        --imagery inputs/drug_imagery/ \
        [--gemini-key YOUR_GEMINI_API_KEY] \
        [--max-revisions 3]
"""

import argparse
import json
import logging
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Configure logging
Path("outputs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("outputs/pipeline.log")
    ]
)
log = logging.getLogger("pipeline")


# ── Utilities ─────────────────────────────────────────────────────────────────

def status(phase: str, completed: str, in_progress: str, loop: int, max_loops: int, blockers: str = "None"):
    log.info(f"""
╔══════════════════════════════════════════════════════
║  📹 PROJECT STATUS UPDATE
║  Phase:       {phase}
║  Completed:   {completed}
║  In Progress: {in_progress}
║  Blockers:    {blockers}
║  Revision:    {loop}/{max_loops}
╚══════════════════════════════════════════════════════
""")


def ensure_outputs():
    Path("outputs/clips").mkdir(parents=True, exist_ok=True)


# ── Agent Stubs (replace with real agent calls in production) ─────────────────
# In a real deployment each of these would:
#   1. Instantiate the agent using the corresponding SKILL.md
#   2. Pass inputs and await async completion
#   3. Return structured output


def run_style_extraction(reference_video: str, gemini_key: str) -> dict:
    """Project Manager: extract style guide from reference video."""
    log.info("🎨 Extracting style fingerprint from reference video via Gemini...")
    # → calls .claude/skills/project-manager/SKILL.md Step 2
    # Returns outputs/STYLE_GUIDE.json
    return {"status": "completed", "output": "outputs/STYLE_GUIDE.json"}


def run_script_writer(content_brief: str, style_guide: str, correction: str = None) -> dict:
    """Script Writer agent."""
    log.info("✍️  Script Writer generating narration script...")
    # → calls .claude/skills/script-writer/SKILL.md
    return {"status": "completed", "output": "outputs/SCRIPT.md"}


def run_scene_parser(script: str, style_guide: str, correction: str = None) -> dict:
    """Scene Parser agent."""
    log.info("🎬 Scene Parser decomposing script into scene manifest...")
    # → calls .claude/skills/scene-parser/SKILL.md
    return {"status": "completed", "output": "outputs/SCENES.json"}


def run_video_synthesizer(scenes: str, style_guide: str, correction: str = None) -> dict:
    """Video Synthesizer agent — calls Gemini Veo 2."""
    log.info("🎥 Video Synthesizer generating animated clips via Gemini Veo 2...")
    # → calls .claude/skills/video-synthesizer/SKILL.md
    return {"status": "completed", "output": "outputs/final_draft.mp4"}


def run_voiceover_artist(scenes: str, style_guide: str) -> dict:
    """Voiceover Artist agent — calls Gemini TTS."""
    log.info("🎙️  Voiceover Artist synthesizing narration audio via Gemini TTS...")
    # → calls .claude/skills/voiceover-artist/SKILL.md
    return {
        "status": "completed",
        "audio": "outputs/narration.mp3",
        "timestamps": "outputs/NARRATION_TIMESTAMPS.json"
    }


def run_subtitle_encoder(video: str, audio: str, timestamps: str, scenes: str, style: str) -> dict:
    """Subtitle Encoder agent."""
    log.info("💬 Subtitle Encoder burning subtitles and muxing audio...")
    # → calls .claude/skills/subtitle-encoder/SKILL.md
    return {"status": "completed", "output": "outputs/final_with_subs.mp4"}


def run_qa_reviewer(produced_video: str, reference_video: str, scenes: str, script: str, brief: str) -> dict:
    """QA Reviewer agent — uses Gemini video understanding."""
    log.info("🔍 QA Reviewer evaluating video against all criteria...")
    # → calls .claude/skills/qa-reviewer/SKILL.md
    with open("outputs/QA_REPORT.json") as f:
        return json.load(f)


# ── Gate Checks ───────────────────────────────────────────────────────────────

def gate_script(script_path: str) -> bool:
    """Verify script has sufficient scene markers and narration."""
    if not Path(script_path).exists():
        return False
    content = Path(script_path).read_text()
    scene_count = content.count("## SCENE")
    log.info(f"Gate: Script has {scene_count} scenes")
    return scene_count >= 3


def gate_scenes(scenes_path: str) -> bool:
    """Verify all scenes have required fields and total ~100 seconds."""
    if not Path(scenes_path).exists():
        return False
    with open(scenes_path) as f:
        manifest = json.load(f)
    required = ["scene_number", "duration_seconds", "gemini_video_prompt", "narration_text"]
    total_dur = 0
    for scene in manifest.get("scenes", []):
        if not all(k in scene for k in required):
            log.error(f"Scene {scene.get('scene_number')} missing required fields")
            return False
        total_dur += scene["duration_seconds"]
    log.info(f"Gate: Total scene duration = {total_dur}s (target: 100s)")
    return abs(total_dur - 100) <= 10  # within 10s of 100s target


def gate_video(video_path: str) -> bool:
    return Path(video_path).exists() and Path(video_path).stat().st_size > 1000


def identify_failing_agents(qa_report: dict) -> list:
    """Map QA failures to responsible agents."""
    failing = []
    failures = qa_report.get("failures", {})
    if "video-synthesizer" in failures:
        failing.append("video-synthesizer")
    if "subtitle-encoder" in failures:
        failing.append("subtitle-encoder")
    if "scene-parser" in failures:
        failing.append("scene-parser")
    if "script-writer" in failures:
        failing.append("script-writer")
    return failing


# ── Main Pipeline ─────────────────────────────────────────────────────────────

def run_pipeline(args):
    ensure_outputs()
    revision_loop = 0
    max_revisions = args.max_revisions

    # ── Phase 1: Setup ─────────────────────────────────────────────────────
    status("Setup", "Input validation", "Style extraction", revision_loop, max_revisions)

    # Validate inputs
    if not Path(args.reference).exists():
        log.error(f"❌ Reference video not found: {args.reference}")
        sys.exit(1)
    if not Path(args.brief).exists():
        log.error(f"❌ Content brief not found: {args.brief}")
        sys.exit(1)

    run_style_extraction(args.reference, args.gemini_key)

    # ── Phase 2: Script ────────────────────────────────────────────────────
    status("Scripting", "Style guide ready", "Script writing", revision_loop, max_revisions)
    script_result = run_script_writer(args.brief, "outputs/STYLE_GUIDE.json")

    if not gate_script(script_result["output"]):
        log.error("❌ Script gate failed — insufficient scene structure")
        sys.exit(1)

    # ── Phase 3: Scene Parsing ─────────────────────────────────────────────
    status("Scene Parsing", "Script approved", "Scene decomposition", revision_loop, max_revisions)
    scene_result = run_scene_parser(script_result["output"], "outputs/STYLE_GUIDE.json")

    if not gate_scenes(scene_result["output"]):
        log.error("❌ Scene gate failed — missing required fields or duration mismatch")
        sys.exit(1)

    # ── Revision Loop ──────────────────────────────────────────────────────
    while revision_loop <= max_revisions:
        status(
            "Production",
            "Scenes parsed",
            "Video synthesis + Voiceover (parallel)",
            revision_loop,
            max_revisions
        )

        # Phase 4a + 4b: Video + Voiceover (parallel)
        video_result = run_video_synthesizer(scene_result["output"], "outputs/STYLE_GUIDE.json")
        audio_result = run_voiceover_artist(scene_result["output"], "outputs/STYLE_GUIDE.json")

        if not gate_video(video_result["output"]):
            log.error("❌ Video gate failed — output missing or empty")
            break

        # Phase 5: Subtitle Encoding
        status("Post-Production", "Video + audio ready", "Subtitle encoding", revision_loop, max_revisions)
        sub_result = run_subtitle_encoder(
            video_result["output"],
            audio_result["audio"],
            audio_result["timestamps"],
            scene_result["output"],
            "outputs/STYLE_GUIDE.json"
        )

        # Phase 6: QA Review
        status("QA Review", "Subtitle encoding done", "Quality review", revision_loop, max_revisions)
        qa_report = run_qa_reviewer(
            sub_result["output"],
            args.reference,
            scene_result["output"],
            script_result["output"],
            args.brief
        )

        if qa_report.get("overall_pass"):
            # ✅ Approved
            shutil.copy(sub_result["output"], "outputs/FINAL_VIDEO.mp4")
            status("COMPLETE", "All checks passed", "Delivering final video", revision_loop, max_revisions)
            log.info("✅ FINAL VIDEO APPROVED: outputs/FINAL_VIDEO.mp4")
            write_delivery_manifest(qa_report, revision_loop)
            return

        # ❌ QA failed — determine what to re-run
        revision_loop += 1
        if revision_loop > max_revisions:
            log.error(f"❌ Max revisions ({max_revisions}) exceeded. Escalating to human.")
            log.error(f"QA Report:\n{json.dumps(qa_report, indent=2)}")
            break

        failing_agents = identify_failing_agents(qa_report)
        log.info(f"🔄 Revision loop {revision_loop}: re-running agents: {failing_agents}")

        for agent in failing_agents:
            correction = json.dumps(qa_report["failures"].get(agent, {}))
            if agent == "script-writer":
                script_result = run_script_writer(args.brief, "outputs/STYLE_GUIDE.json", correction)
                scene_result = run_scene_parser(script_result["output"], "outputs/STYLE_GUIDE.json")
            elif agent == "scene-parser":
                scene_result = run_scene_parser(script_result["output"], "outputs/STYLE_GUIDE.json", correction)
            elif agent == "video-synthesizer":
                video_result = run_video_synthesizer(scene_result["output"], "outputs/STYLE_GUIDE.json", correction)
            # subtitle-encoder re-runs in next loop iteration


def write_delivery_manifest(qa_report: dict, revision_count: int):
    manifest = {
        "project": "CAR T-Cell Therapy Animated Explainer",
        "target_duration_seconds": 100,
        "delivered_at": datetime.utcnow().isoformat(),
        "revision_loops": revision_count,
        "qa_scores": qa_report.get("scores", {}),
        "output_files": {
            "final_video": "outputs/FINAL_VIDEO.mp4",
            "script": "outputs/SCRIPT.md",
            "scenes": "outputs/SCENES.json",
            "style_guide": "outputs/STYLE_GUIDE.json",
            "narration_audio": "outputs/narration.mp3",
            "subtitles": "outputs/narration.srt",
            "qa_report": "outputs/QA_REPORT.json"
        }
    }
    with open("outputs/DELIVERY_MANIFEST.json", "w") as f:
        json.dump(manifest, f, indent=2)
    log.info("📦 Delivery manifest written to outputs/DELIVERY_MANIFEST.json")


# ── Entry Point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CAR T-Cell Therapy Video Pipeline")
    parser.add_argument("--reference", default="inputs/reference_video.mp4", help="Path to reference style video (.mp4)")
    parser.add_argument("--brief", default="inputs/content_brief.md", help="Path to content brief (.md)")
    parser.add_argument("--imagery", default="inputs/drug_imagery/", help="Directory of reference images")
    parser.add_argument("--gemini-key", default=os.environ.get("GEMINI_API_KEY"), help="Gemini API key")
    parser.add_argument("--max-revisions", type=int, default=3, help="Max QA revision loops")
    args = parser.parse_args()

    if not args.gemini_key:
        log.error("❌ GEMINI_API_KEY not set. Use --gemini-key or set in .env file.")
        sys.exit(1)

    run_pipeline(args)
