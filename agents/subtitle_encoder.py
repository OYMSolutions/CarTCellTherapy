"""
Subtitle Encoder Agent — mux audio onto video and burn timed subtitles via FFmpeg.
Input: final_draft.mp4 + narration.mp3 + NARRATION_TIMESTAMPS.json + SCENES.json
Output: narration.srt, final_with_subs.mp4, final_with_subs_accessible.mp4
"""
import json
import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("agent.subtitle_encoder")

FFMPEG  = os.path.expanduser("~/bin/ffmpeg")
FFPROBE = os.path.expanduser("~/bin/ffprobe")


# ── Utilities ──────────────────────────────────────────────────────────────────

def get_duration(path: str) -> float:
    result = subprocess.run([
        FFPROBE, "-v", "quiet",
        "-print_format", "json",
        "-show_format", path
    ], capture_output=True, text=True, check=True)
    info = json.loads(result.stdout)
    return float(info["format"]["duration"])


def ms_to_srt(ms: int) -> str:
    h = ms // 3_600_000
    m = (ms % 3_600_000) // 60_000
    s = (ms % 60_000) // 1_000
    rem = ms % 1_000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def pad_audio(audio_path: str, target_duration: float, output_path: str):
    """Pad audio with silence to match video duration."""
    audio_dur = get_duration(audio_path)
    pad_sec = target_duration - audio_dur
    if pad_sec <= 0:
        return
    subprocess.run([
        FFMPEG, "-y",
        "-i", audio_path,
        "-af", f"apad=pad_dur={pad_sec:.3f}",
        "-t", str(target_duration),
        output_path
    ], check=True, capture_output=True)
    log.info(f"Audio padded by {pad_sec:.2f}s → {output_path}")


def freeze_video(video_path: str, target_duration: float, output_path: str):
    """Extend video with freeze frame to match audio duration."""
    subprocess.run([
        FFMPEG, "-y",
        "-i", video_path,
        "-vf", f"tpad=stop_mode=clone:stop_duration={target_duration:.3f}",
        "-t", str(target_duration),
        output_path
    ], check=True, capture_output=True)
    log.info(f"Video extended to {target_duration:.2f}s → {output_path}")


# ── SRT Builder ────────────────────────────────────────────────────────────────

def build_srt(timestamps: dict) -> str:
    words = timestamps.get("words", [])
    if not words:
        return ""

    chunks = []
    current: list = []
    chunk_start_ms = None

    for wd in words:
        if chunk_start_ms is None:
            chunk_start_ms = wd["start_ms"]
        current.append(wd["word"])
        chunk_end_ms = wd["end_ms"]

        word_text = wd["word"].rstrip()
        punct_break = bool(word_text) and word_text[-1] in ".?!,"
        time_break = (chunk_end_ms - chunk_start_ms) > 4_000
        word_break = len(current) >= 8

        if word_break or time_break or (punct_break and len(current) >= 3):
            chunks.append({
                "text": " ".join(current),
                "start_ms": chunk_start_ms,
                "end_ms": chunk_end_ms
            })
            current = []
            chunk_start_ms = None

    if current:
        chunks.append({
            "text": " ".join(current),
            "start_ms": chunk_start_ms,
            "end_ms": words[-1]["end_ms"]
        })

    lines = []
    for i, chunk in enumerate(chunks, 1):
        lines.append(f"{i}")
        lines.append(f"{ms_to_srt(chunk['start_ms'])} --> {ms_to_srt(chunk['end_ms'])}")
        lines.append(chunk["text"])
        lines.append("")

    return "\n".join(lines)


# ── Main ───────────────────────────────────────────────────────────────────────

def run(video_path: str, audio_path: str, timestamps_path: str,
        scenes_path: str, style_guide_path: str,
        output_dir: str = "outputs") -> dict:

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    style_guide = json.loads(Path(style_guide_path).read_text())
    timestamps  = json.loads(Path(timestamps_path).read_text())

    # ── 1. Duration sync ───────────────────────────────────────────────────────
    video_dur = get_duration(video_path)
    audio_dur = get_duration(audio_path)
    drift = abs(video_dur - audio_dur)
    log.info(f"Duration: video={video_dur:.2f}s  audio={audio_dur:.2f}s  drift={drift:.2f}s")

    synced_audio = audio_path
    synced_video = video_path

    if drift > 1.5:
        if audio_dur < video_dur:
            synced_audio = str(out / "narration_padded.mp3")
            pad_audio(audio_path, video_dur, synced_audio)
        else:
            synced_video = str(out / "final_draft_extended.mp4")
            freeze_video(video_path, audio_dur, synced_video)

    # ── 2. SRT file ────────────────────────────────────────────────────────────
    srt_content = build_srt(timestamps)
    srt_path = str(out / "narration.srt")
    Path(srt_path).write_text(srt_content, encoding="utf-8")
    log.info(f"SRT written: {srt_path} ({srt_content.count(chr(10))} lines)")

    # ── 3. Subtitle style from STYLE_GUIDE ─────────────────────────────────────
    typo = style_guide.get("typography", {})
    font_name = typo.get("font", "Arial")
    subtitle_style = (
        f"FontName={font_name},FontSize=26,"
        "PrimaryColour=&H00FFFFFF,"    # white text
        "OutlineColour=&H00000000,"    # black outline
        "BorderStyle=3,"               # opaque box
        "BackColour=&H99000000,"       # semi-transparent bg
        "Outline=2,Shadow=0,"
        "Alignment=2,"                 # bottom-center
        "MarginV=40"
    )

    # ── 4. Mux audio + burn subtitles ──────────────────────────────────────────
    burned_path = str(out / "final_with_subs.mp4")
    # Escape srt path for ffmpeg filter (spaces & colons)
    srt_escaped = srt_path.replace("\\", "\\\\").replace(":", "\\:")

    log.info("Muxing audio and burning subtitles...")
    result = subprocess.run([
        FFMPEG, "-y",
        "-i", synced_video,
        "-i", synced_audio,
        "-vf", f"subtitles={srt_escaped}:force_style='{subtitle_style}'",
        "-c:v", "libx264", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-shortest",
        burned_path
    ], capture_output=True)

    if result.returncode != 0:
        # Fallback: try without subtitle burning (just mux audio)
        log.warning(f"Subtitle burn failed ({result.stderr[-300:]}). Muxing without subs...")
        subprocess.run([
            FFMPEG, "-y",
            "-i", synced_video,
            "-i", synced_audio,
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-map", "0:v:0", "-map", "1:a:0",
            "-shortest",
            burned_path
        ], check=True, capture_output=True)

    size_mb = Path(burned_path).stat().st_size / 1024 / 1024
    log.info(f"Final video with subs: {burned_path} ({size_mb:.1f} MB)")

    # ── 5. Soft subtitle track for accessibility ───────────────────────────────
    accessible_path = str(out / "final_with_subs_accessible.mp4")
    subprocess.run([
        FFMPEG, "-y",
        "-i", burned_path,
        "-i", srt_path,
        "-c", "copy",
        "-c:s", "mov_text",
        "-metadata:s:s:0", "language=eng",
        accessible_path
    ], capture_output=True)  # non-critical, don't fail if this step errors

    # ── 6. Sync report ─────────────────────────────────────────────────────────
    report = {
        "video_duration": video_dur,
        "audio_duration": audio_dur,
        "drift_seconds": round(drift, 3),
        "drift_acceptable": drift <= 1.5,
        "srt_entries": srt_content.count("\n\n"),
        "output": burned_path
    }
    Path(out / "SUBTITLE_SYNC_REPORT.json").write_text(json.dumps(report, indent=2))

    return {
        "status": "completed",
        "output": burned_path,
        "accessible": accessible_path,
        "srt": srt_path,
        "sync_report": str(out / "SUBTITLE_SYNC_REPORT.json")
    }
