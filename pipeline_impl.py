#!/usr/bin/env python3
"""
CAR T-Cell Therapy Video — Full Agentic Pipeline (Real Implementation)
Replaces the stubs in pipeline.py with actual Gemini API calls.

Usage:
    python pipeline_impl.py [--max-revisions 3] [--skip-to PHASE]

Phases: style, script, scenes, video, audio, subtitles, qa
Use --skip-to to resume from a phase (earlier outputs must already exist).
"""
import argparse
import json
import logging
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

# ── Path setup ─────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

# Load .env
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from agents import (
    project_manager,
    script_writer,
    scene_parser,
    video_synthesizer,
    voiceover_artist,
    subtitle_encoder,
    qa_reviewer,
)

# ── Config ─────────────────────────────────────────────────────────────────────
REFERENCE_VIDEO   = str(PROJECT_ROOT / "inputs" / "reference_video.mp4")
CONTENT_BRIEF     = str(PROJECT_ROOT / "inputs" / "content_brief.md")
DRUG_IMAGERY      = str(PROJECT_ROOT / "inputs" / "drug_imagery")
OUTPUT_DIR        = str(PROJECT_ROOT / "outputs")

GEMINI_KEY        = os.environ.get("GEMINI_API_KEY", "")
MAX_REVISIONS     = 3

PHASES = ["style", "script", "scenes", "video", "audio", "subtitles", "qa"]

# ── Logging ────────────────────────────────────────────────────────────────────
Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(Path(OUTPUT_DIR) / "pipeline.log"), mode="a"),
    ]
)
log = logging.getLogger("pipeline")


def status_banner(phase: str, completed: str, in_progress: str,
                  loop: int, max_loops: int, blockers: str = "None"):
    log.info(f"""
╔══════════════════════════════════════════════════════════════
║  📹 PROJECT STATUS UPDATE
║  Phase:       {phase}
║  Completed:   {completed}
║  In Progress: {in_progress}
║  Blockers:    {blockers}
║  Revision:    {loop}/{max_loops}
╚══════════════════════════════════════════════════════════════
""")


# ── Gate checks ────────────────────────────────────────────────────────────────

def gate_script(script_path: str) -> tuple[bool, str]:
    p = Path(script_path)
    if not p.exists():
        return False, "SCRIPT.md not found"
    content = p.read_text()
    scene_count = content.count("## SCENE")
    if scene_count < 3:
        return False, f"Only {scene_count} scenes found (need ≥ 3)"
    return True, f"{scene_count} scenes found"


def gate_scenes(scenes_path: str) -> tuple[bool, str]:
    p = Path(scenes_path)
    if not p.exists():
        return False, "SCENES.json not found"
    manifest = json.loads(p.read_text())
    required = ["scene_number", "duration_seconds", "gemini_video_prompt", "narration_text"]
    for scene in manifest.get("scenes", []):
        missing = [k for k in required if k not in scene]
        if missing:
            return False, f"Scene {scene.get('scene_number')} missing: {missing}"
    total = sum(s["duration_seconds"] for s in manifest.get("scenes", []))
    if abs(total - 100) > 15:
        return False, f"Total duration {total}s is too far from 100s target"
    return True, f"{manifest['total_scenes']} scenes, {total}s total"


def gate_video(video_path: str) -> tuple[bool, str]:
    p = Path(video_path)
    if not p.exists():
        return False, f"{video_path} not found"
    size = p.stat().st_size
    if size < 50_000:
        return False, f"{video_path} suspiciously small ({size} bytes)"
    return True, f"{size/1024/1024:.1f} MB"


# ── Main pipeline ──────────────────────────────────────────────────────────────

def run_pipeline(max_revisions: int = MAX_REVISIONS, skip_to: str = None):
    if not GEMINI_KEY:
        log.error("❌ GEMINI_API_KEY not set — add it to .env")
        sys.exit(1)

    revision_loop = 0
    out = OUTPUT_DIR

    # ── Determine starting phase ───────────────────────────────────────────────
    start_phase_idx = 0
    if skip_to and skip_to in PHASES:
        start_phase_idx = PHASES.index(skip_to)
        log.info(f"Skipping to phase: {skip_to}")

    # ── Phase 1: Style extraction ──────────────────────────────────────────────
    if start_phase_idx <= PHASES.index("style"):
        status_banner("Style Extraction", "Inputs validated", "Reference video analysis",
                      revision_loop, max_revisions)
        pm_result = project_manager.run(REFERENCE_VIDEO, CONTENT_BRIEF, GEMINI_KEY, out)
        log.info(f"Style guide: {pm_result['style_summary']}")
    else:
        log.info("Skipping style extraction")

    style_guide_path = str(Path(out) / "STYLE_GUIDE.json")

    # ── Phase 2: Script writing ────────────────────────────────────────────────
    if start_phase_idx <= PHASES.index("script"):
        status_banner("Script Writing", "Style guide ready", "Generating narration script",
                      revision_loop, max_revisions)
        sw_result = script_writer.run(CONTENT_BRIEF, style_guide_path, GEMINI_KEY, out)
        ok, msg = gate_script(sw_result["output"])
        if not ok:
            log.error(f"❌ Script gate failed: {msg}")
            sys.exit(1)
        log.info(f"Script gate passed: {msg}")

    script_path = str(Path(out) / "SCRIPT.md")

    # ── Phase 3: Scene parsing ─────────────────────────────────────────────────
    if start_phase_idx <= PHASES.index("scenes"):
        status_banner("Scene Parsing", "Script approved", "Building SCENES.json",
                      revision_loop, max_revisions)
        sp_result = scene_parser.run(script_path, style_guide_path, GEMINI_KEY, out)
        ok, msg = gate_scenes(sp_result["output"])
        if not ok:
            log.error(f"❌ Scene gate failed: {msg}")
            sys.exit(1)
        log.info(f"Scene gate passed: {msg}")

    scenes_path = str(Path(out) / "SCENES.json")

    # ── Revision loop (phases 4–7) ─────────────────────────────────────────────
    video_result  = {"output": str(Path(out) / "final_draft.mp4")}
    audio_result  = {
        "audio": str(Path(out) / "narration.mp3"),
        "timestamps": str(Path(out) / "NARRATION_TIMESTAMPS.json")
    }
    sub_result    = {"output": str(Path(out) / "final_with_subs.mp4")}
    correction    = None

    while revision_loop <= max_revisions:
        # ── Phase 4+5: Video synthesis + Voiceover (parallel) ─────────────────
        if start_phase_idx <= PHASES.index("video") or revision_loop > 0:
            status_banner(
                "Production",
                "Scenes parsed",
                "Video synthesis + Voiceover (parallel)",
                revision_loop, max_revisions
            )

            def run_video():
                return video_synthesizer.run(scenes_path, style_guide_path,
                                             GEMINI_KEY, out, correction)
            def run_audio():
                return voiceover_artist.run(scenes_path, style_guide_path,
                                            GEMINI_KEY, out)

            with ThreadPoolExecutor(max_workers=2) as ex:
                vf = ex.submit(run_video)
                af = ex.submit(run_audio)
                video_result = vf.result()
                audio_result = af.result()

            ok, msg = gate_video(video_result["output"])
            if not ok:
                log.error(f"❌ Video gate failed: {msg}")
                break
            log.info(f"Video gate passed: {msg}")

        # ── Phase 6: Subtitle encoding ─────────────────────────────────────────
        if start_phase_idx <= PHASES.index("subtitles") or revision_loop > 0:
            status_banner("Post-Production", "Video + audio ready",
                          "Muxing audio + burning subtitles",
                          revision_loop, max_revisions)
            sub_result = subtitle_encoder.run(
                video_result["output"],
                audio_result["audio"],
                audio_result["timestamps"],
                scenes_path,
                style_guide_path,
                out
            )

        # ── Phase 7: QA review ─────────────────────────────────────────────────
        status_banner("QA Review", "Subtitles burned",
                      "Running 6-dimension quality check",
                      revision_loop, max_revisions)
        qa_report = qa_reviewer.run(
            sub_result["output"],
            REFERENCE_VIDEO,
            scenes_path,
            script_path,
            CONTENT_BRIEF,
            style_guide_path,
            GEMINI_KEY,
            out
        )

        # ── Approval gate ──────────────────────────────────────────────────────
        if qa_report["overall_pass"]:
            final_path = str(Path(out) / "FINAL_VIDEO.mp4")
            shutil.copy(sub_result["output"], final_path)
            _write_delivery_manifest(qa_report, revision_loop, out)
            status_banner("COMPLETE", "All QA checks passed",
                          "Delivering FINAL_VIDEO.mp4",
                          revision_loop, max_revisions)
            log.info(f"✅ FINAL VIDEO APPROVED: {final_path}")
            return final_path

        # ── QA failed — surgical re-run ────────────────────────────────────────
        revision_loop += 1
        if revision_loop > max_revisions:
            log.error(f"❌ Max revisions ({max_revisions}) exceeded.")
            log.error(f"Final QA report:\n{json.dumps(qa_report, indent=2)}")
            log.error("Human review required. See outputs/QA_REPORT.json")
            return None

        failing = list(qa_report.get("failures", {}).keys())
        log.info(f"🔄 Revision loop {revision_loop}/{max_revisions}: {failing}")

        # If script-writer fails, restart from scene parsing
        if "script-writer" in failing:
            correction = json.dumps(qa_report["failures"]["script-writer"])
            sw_result = script_writer.run(CONTENT_BRIEF, style_guide_path,
                                          GEMINI_KEY, out, correction)
            sp_result = scene_parser.run(script_path, style_guide_path, GEMINI_KEY, out)
        elif "scene-parser" in failing:
            correction = json.dumps(qa_report["failures"]["scene-parser"])
            sp_result = scene_parser.run(script_path, style_guide_path,
                                         GEMINI_KEY, out, correction)
        else:
            # Only re-run video/subtitles
            correction = json.dumps(qa_report.get("failures", {}))

        # Force re-run next loop
        start_phase_idx = PHASES.index("video")


def _write_delivery_manifest(qa_report: dict, revision_count: int, output_dir: str):
    manifest = {
        "project": "αPD-L1-IL-12 Fusion Protein Animated Explainer",
        "target_duration_seconds": 100,
        "delivered_at": datetime.utcnow().isoformat(),
        "revision_loops": revision_count,
        "qa_scores": qa_report.get("scores", {}),
        "output_files": {
            "final_video":    f"{output_dir}/FINAL_VIDEO.mp4",
            "script":         f"{output_dir}/SCRIPT.md",
            "scenes":         f"{output_dir}/SCENES.json",
            "style_guide":    f"{output_dir}/STYLE_GUIDE.json",
            "narration_audio":f"{output_dir}/narration.mp3",
            "subtitles":      f"{output_dir}/narration.srt",
            "qa_report":      f"{output_dir}/QA_REPORT.json",
        }
    }
    path = Path(output_dir) / "DELIVERY_MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2))
    log.info(f"📦 Delivery manifest: {path}")


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="αPD-L1-IL-12 Video Pipeline — Full Implementation"
    )
    parser.add_argument("--max-revisions", type=int, default=3)
    parser.add_argument(
        "--skip-to",
        choices=PHASES,
        default=None,
        help="Resume pipeline from this phase (earlier outputs must exist)"
    )
    args = parser.parse_args()

    result = run_pipeline(
        max_revisions=args.max_revisions,
        skip_to=args.skip_to
    )
    sys.exit(0 if result else 1)
