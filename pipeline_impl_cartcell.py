#!/usr/bin/env python3
"""
CAR T-Cell Therapy — Scene-targeted pipeline runner.

Phases:
  video     — Veo generation for a specific scene or all scenes + assemble final_draft.mp4
  audio     — Gemini TTS narration + word timestamps (regenerates if narration.mp3 missing)
  subtitles — Mux narration.mp3 onto final_draft.mp4 + burn timed subtitles

Usage:
    python pipeline_impl_cartcell.py --skip-to video --scene 1   # regenerate Scene 1 only
    python pipeline_impl_cartcell.py --skip-to video             # all scenes (skips cached)
    python pipeline_impl_cartcell.py --skip-to audio             # regen narration + timestamps
    python pipeline_impl_cartcell.py --skip-to subtitles         # burn subs onto final_draft
    python pipeline_impl_cartcell.py --skip-to audio --force     # force regen even if cached
"""
import argparse
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

# ── Environment ─────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

GEMINI_KEY  = os.environ.get("GEMINI_API_KEY", "")
OUTPUT_DIR  = PROJECT_ROOT / "outputs"
CLIPS_DIR   = OUTPUT_DIR / "clips"
SCENES_PATH = OUTPUT_DIR / "SCENES.json"
STYLE_PATH  = OUTPUT_DIR / "STYLE_GUIDE.json"
FFMPEG      = os.path.expanduser("~/bin/ffmpeg")

PHASES = ["video", "audio", "subtitles"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(OUTPUT_DIR / "pipeline.log"), mode="a"),
    ]
)
log = logging.getLogger("cartcell")


# ── Helpers ──────────────────────────────────────────────────────────────────

def assemble_final_draft(clip_paths: list) -> str:
    """Concatenate scene clips into final_draft.mp4."""
    concat_file = OUTPUT_DIR / "concat.txt"
    valid_clips = [p for p in clip_paths if Path(p).exists() and Path(p).stat().st_size > 1000]
    with open(concat_file, "w") as f:
        for p in valid_clips:
            f.write(f"file '{os.path.abspath(p)}'\n")

    out_path = str(OUTPUT_DIR / "final_draft.mp4")
    result = subprocess.run([
        FFMPEG, "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_file),
        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
        out_path
    ], capture_output=True)

    if result.returncode != 0:
        log.error(f"FFmpeg assembly failed:\n{result.stderr.decode()[-500:]}")
    else:
        size_mb = Path(out_path).stat().st_size / 1024 / 1024
        log.info(f"Draft assembled: {out_path} ({size_mb:.1f} MB)")
    return out_path


# ── Phase runners ────────────────────────────────────────────────────────────

def run_video(args):
    from agents import video_synthesizer

    if args.scene:
        # Single-scene mode
        log.info(f"=== Regenerating Scene {args.scene} only ===")
        manifest = json.loads(SCENES_PATH.read_text())
        target = next(
            (s for s in manifest["scenes"] if s["scene_number"] == args.scene),
            None
        )
        if target is None:
            log.error(f"Scene {args.scene} not found in SCENES.json")
            sys.exit(1)

        log.info(f"Scene {args.scene}: {target['title']} ({target['duration_seconds']}s)")
        log.info(f"Prompt: {target['gemini_video_prompt'][:140]}...")

        try:
            from google import genai
        except ImportError:
            log.error("google-genai not installed — run: pip install google-genai")
            sys.exit(1)

        client = genai.Client(api_key=GEMINI_KEY)

        if target.get("requires_chunking") or target["duration_seconds"] > 8:
            out_path = video_synthesizer._chunk_and_concat(client, target, CLIPS_DIR)
        else:
            slug = str(args.scene).zfill(3)
            out_path = str(CLIPS_DIR / f"scene_{slug}.mp4")
            success = video_synthesizer._generate_clip(
                client, target["gemini_video_prompt"],
                target["duration_seconds"], out_path
            )
            if not success:
                log.warning("Veo generation failed — using black-frame fallback")
                video_synthesizer._ken_burns_fallback("", target["duration_seconds"], out_path)

        log.info(f"Scene {args.scene} clip ready: {out_path}")

        all_scenes = sorted(manifest["scenes"], key=lambda s: float(str(s["scene_number"])))
        clip_paths = [
            str(CLIPS_DIR / f"scene_{str(s['scene_number']).replace('.', '_').zfill(3)}.mp4")
            for s in all_scenes
        ]
        assemble_final_draft(clip_paths)

    else:
        # All scenes (skip cached)
        log.info("=== Running video synthesis for all scenes ===")
        result = video_synthesizer.run(
            scenes_path=str(SCENES_PATH),
            style_guide_path=str(STYLE_PATH),
            gemini_key=GEMINI_KEY,
            output_dir=str(OUTPUT_DIR),
            correction=None,
        )
        log.info(f"Video synthesis complete: {result['output']}")


def run_audio(args):
    from agents import voiceover_artist

    mp3_path  = OUTPUT_DIR / "narration.mp3"
    wav_path  = OUTPUT_DIR / "narration.wav"
    ts_path   = OUTPUT_DIR / "NARRATION_TIMESTAMPS.json"

    # Force regeneration if requested or files missing
    if args.force:
        for p in [mp3_path, wav_path, ts_path]:
            p.unlink(missing_ok=True)
        log.info("Force flag set — cleared cached narration files")

    log.info("=== Running voiceover artist ===")
    result = voiceover_artist.run(
        scenes_path=str(SCENES_PATH),
        style_guide_path=str(STYLE_PATH),
        gemini_key=GEMINI_KEY,
        output_dir=str(OUTPUT_DIR),
    )
    log.info(f"Narration: {result['audio']} | {result['word_count']} words | "
             f"{result['duration_ms']/1000:.1f}s")
    return result


def run_subtitles(_args):
    from agents import subtitle_encoder

    draft_path = str(OUTPUT_DIR / "final_draft.mp4")
    audio_path = str(OUTPUT_DIR / "narration.mp3")
    ts_path    = str(OUTPUT_DIR / "NARRATION_TIMESTAMPS.json")

    if not Path(draft_path).exists():
        log.error(f"final_draft.mp4 not found — run --skip-to video first")
        sys.exit(1)
    if not Path(audio_path).exists():
        log.error(f"narration.mp3 not found — run --skip-to audio first")
        sys.exit(1)
    if not Path(ts_path).exists():
        log.error(f"NARRATION_TIMESTAMPS.json not found — run --skip-to audio first")
        sys.exit(1)

    log.info("=== Running subtitle encoder ===")
    result = subtitle_encoder.run(
        video_path=draft_path,
        audio_path=audio_path,
        timestamps_path=ts_path,
        scenes_path=str(SCENES_PATH),
        style_guide_path=str(STYLE_PATH),
        output_dir=str(OUTPUT_DIR),
    )
    log.info(f"Final video with subtitles: {result['output']}")
    return result


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="CAR T-Cell pipeline runner")
    parser.add_argument("--skip-to", default="video", choices=PHASES,
                        help="Phase to start from (runs all subsequent phases too)")
    parser.add_argument("--max-revisions", type=int, default=1)
    parser.add_argument("--scene", type=int, default=None,
                        help="(video phase only) Regenerate a single scene number")
    parser.add_argument("--force", action="store_true",
                        help="Force regeneration even if output files already exist")
    parser.add_argument("--video-only", action="store_true",
                        help="Stop after video phase (don't run audio/subtitles)")
    args = parser.parse_args()

    if not GEMINI_KEY:
        log.error("GEMINI_API_KEY not set — add it to .env")
        sys.exit(1)
    if not SCENES_PATH.exists():
        log.error(f"SCENES.json not found at {SCENES_PATH}")
        sys.exit(1)

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    start_idx = PHASES.index(args.skip_to)

    if start_idx <= PHASES.index("video"):
        run_video(args)
        if args.video_only:
            log.info("--video-only set, stopping after video phase.")
            return

    if start_idx <= PHASES.index("audio"):
        run_audio(args)

    if start_idx <= PHASES.index("subtitles"):
        result = run_subtitles(args)
        log.info(f"Opening preview: {result['output']}")
        subprocess.Popen(["open", result["output"]])

    log.info("Pipeline complete.")


if __name__ == "__main__":
    main()
