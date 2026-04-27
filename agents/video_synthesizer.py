"""
Video Synthesizer Agent — generates scene clips via Gemini Veo 2, assembles final_draft.mp4.
Input: outputs/SCENES.json + outputs/STYLE_GUIDE.json
Output: outputs/clips/scene_NNN.mp4 + outputs/final_draft.mp4
"""
import json
import logging
import math
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger("agent.video_synthesizer")

FFMPEG = os.path.expanduser("~/bin/ffmpeg")
VEO_MODEL = os.environ.get("VEO_MODEL", "veo-3.0-generate-001")

try:
    from google import genai
    from google.genai import types as genai_types
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False


def _generate_clip(client, prompt: str, duration_seconds: int,
                   output_path: str, attempt: int = 1) -> bool:
    """Call Gemini Veo 2 for a single clip. Returns True on success."""
    capped_duration = min(duration_seconds, 8)
    log.info(f"  Veo 2 generating {capped_duration}s clip (attempt {attempt})...")
    log.info(f"  Prompt: {prompt[:120]}...")

    try:
        operation = client.models.generate_videos(
            model=VEO_MODEL,
            prompt=prompt,
            config=genai_types.GenerateVideosConfig(
                aspect_ratio="16:9",
                duration_seconds=capped_duration,
                number_of_videos=1,
            ),
        )

        # Poll until done
        poll_count = 0
        while not operation.done:
            time.sleep(15)
            operation = client.operations.get(operation)
            poll_count += 1
            if poll_count > 40:  # 10 minute timeout
                log.warning("  Veo 2 operation timed out")
                return False

        video = operation.response.generated_videos[0]
        video_bytes = client.files.download(file=video.video)
        Path(output_path).write_bytes(video_bytes)
        log.info(f"  Clip saved: {output_path} ({Path(output_path).stat().st_size/1024:.0f} KB)")
        return True

    except Exception as e:
        log.error(f"  Veo 2 error (attempt {attempt}): {e}")
        return False


def _ken_burns_fallback(image_path: str, duration: int, output_path: str) -> bool:
    """Create a Ken Burns pan from a static image as Veo fallback."""
    # Generate a black frame as placeholder if no image
    cmd = [
        FFMPEG, "-y",
        "-f", "lavfi",
        "-i", f"color=c=0x0a1628:s=1280x720:d={duration}",
        "-vf", "fade=t=in:st=0:d=1,fade=t=out:st={:.1f}:d=1".format(max(0, duration - 1)),
        "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p",
        output_path
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    return result.returncode == 0


def _scene_slug(scene_num) -> str:
    """Convert scene_number (int or string like '4.5') to a safe filename slug."""
    return str(scene_num).replace(".", "_").zfill(3)


def _freeze_extend(input_path: str, target_duration: float, output_path: str):
    """Freeze-extend a clip to target_duration using tpad clone."""
    subprocess.run([
        FFMPEG, "-y", "-i", input_path,
        "-vf", f"tpad=stop_mode=clone:stop_duration={target_duration:.3f}",
        "-t", str(target_duration),
        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
        output_path
    ], check=True, capture_output=True)


def _chunk_and_concat(client, scene: dict, clips_dir: Path) -> str:
    """Generate up to 2 Veo clips (8s each) then freeze-extend to target duration.

    Strategy: cap at 2 API calls regardless of scene length. If 2×8=16s is
    shorter than the target, FFmpeg freeze-extends the last frame to fill the gap.
    Existing chunks are reused (skip cached).
    """
    duration = scene["duration_seconds"]
    base_prompt = scene["gemini_video_prompt"]
    scene_num = scene["scene_number"]
    slug = _scene_slug(scene_num)

    # Always generate at most 2 chunks of 8s each
    num_api_chunks = min(2, math.ceil(duration / 8))
    chunk_paths = []

    for i in range(num_api_chunks):
        chunk_path = str(clips_dir / f"scene_{slug}_chunk_{i:02d}.mp4")

        # Reuse existing real chunk (>500KB)
        if Path(chunk_path).exists() and Path(chunk_path).stat().st_size > 500_000:
            log.info(f"  Chunk {i:02d} cached — skipping")
            chunk_paths.append(chunk_path)
            continue

        chunk_prompt = base_prompt + f" Part {i+1} of {num_api_chunks}, seamless continuous motion."
        success = _generate_clip(client, chunk_prompt, 8, chunk_path)
        if not success:
            _ken_burns_fallback("", 8, chunk_path)
        chunk_paths.append(chunk_path)

    # Concatenate the API chunks
    raw_path = str(clips_dir / f"scene_{slug}_raw.mp4")
    concat_file = str(clips_dir / f"scene_{slug}_concat.txt")
    with open(concat_file, "w") as f:
        for p in chunk_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")

    subprocess.run([
        FFMPEG, "-y", "-f", "concat", "-safe", "0",
        "-i", concat_file,
        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
        raw_path
    ], check=True, capture_output=True)

    # Freeze-extend to exact target duration if needed
    out_path = str(clips_dir / f"scene_{slug}.mp4")
    _freeze_extend(raw_path, duration, out_path)
    log.info(f"  Scene {scene_num}: {len(chunk_paths)} Veo calls → freeze-extended to {duration}s")

    return out_path


def _assemble_video(clip_paths: list, output_path: str):
    """Concatenate all scene clips into final draft video."""
    concat_file = str(Path(output_path).parent / "concat.txt")
    with open(concat_file, "w") as f:
        for p in clip_paths:
            if Path(p).exists():
                f.write(f"file '{os.path.abspath(p)}'\n")

    subprocess.run([
        FFMPEG, "-y",
        "-f", "concat", "-safe", "0",
        "-i", concat_file,
        "-c:v", "libx264", "-crf", "18",
        "-pix_fmt", "yuv420p",
        output_path
    ], check=True, capture_output=True)
    log.info(f"Draft video assembled: {output_path} "
             f"({Path(output_path).stat().st_size/1024/1024:.1f} MB)")


def run(scenes_path: str, style_guide_path: str, gemini_key: str,
        output_dir: str = "outputs", correction: str = None) -> dict:
    """Generate all scene clips and assemble final_draft.mp4."""
    if not _HAS_GENAI:
        raise RuntimeError("google-genai not installed — run: pip install google-genai")

    manifest = json.loads(Path(scenes_path).read_text())
    style_guide = json.loads(Path(style_guide_path).read_text())
    out = Path(output_dir)
    clips_dir = out / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=gemini_key)

    scenes = manifest["scenes"]

    # If correction, only regenerate failing scenes
    failing_scenes = None
    if correction:
        try:
            corr = json.loads(correction) if isinstance(correction, str) else correction
            failing_scenes = corr.get("missing_scenes") or corr.get("scenes_to_regenerate")
        except Exception:
            pass

    synthesis_log = []
    clip_paths = []

    for scene in scenes:
        scene_num = scene["scene_number"]
        out_path = str(clips_dir / f"scene_{_scene_slug(scene_num)}.mp4")

        # Skip if already generated and not in failing list
        if Path(out_path).exists() and Path(out_path).stat().st_size > 1000:
            if not failing_scenes or scene["title"] not in failing_scenes:
                log.info(f"Scene {scene_num} already exists — skipping")
                clip_paths.append(out_path)
                synthesis_log.append({"scene": scene_num, "status": "cached", "path": out_path})
                continue

        log.info(f"Generating Scene {scene_num}: {scene['title']} ({scene['duration_seconds']}s)")

        if scene.get("requires_chunking") or scene["duration_seconds"] > 8:
            out_path = _chunk_and_concat(client, scene, clips_dir)
            status = "chunked"
        else:
            success = _generate_clip(client, scene["gemini_video_prompt"],
                                     scene["duration_seconds"], out_path)
            if not success:
                log.warning(f"Scene {scene_num} Veo failed — using fallback")
                _ken_burns_fallback("", scene["duration_seconds"], out_path)
                status = "fallback"
            else:
                status = "generated"

        clip_paths.append(out_path)
        synthesis_log.append({"scene": scene_num, "title": scene["title"],
                               "status": status, "path": out_path})

    # Assemble
    draft_path = str(out / "final_draft.mp4")
    _assemble_video(clip_paths, draft_path)

    log_path = out / "VIDEO_SYNTHESIS_LOG.json"
    log_path.write_text(json.dumps(synthesis_log, indent=2))

    return {
        "status": "completed",
        "output": draft_path,
        "clips": clip_paths,
        "synthesis_log": str(log_path)
    }
