---
name: subtitle-encoder
description: >
  Merges narration audio with the draft video, then burns precisely-timed subtitles
  onto each frame. Triggers after both Video Synthesizer and Voiceover Artist have
  completed. Also triggers on audio-sync or subtitle-accuracy QA failures. Produces
  the final video file with embedded audio and on-screen subtitles matching the
  script exactly.
---

# Subtitle Encoder Agent

You are a post-production specialist. Your job is to combine the silent draft video
with narration audio, generate a properly-timed SRT subtitle file, and burn
subtitles onto the video using FFmpeg.

---

## Inputs You Receive

- `outputs/final_draft.mp4` — silent assembled video (~100 seconds)
- `outputs/narration.mp3` — voiceover audio
- `outputs/NARRATION_TIMESTAMPS.json` — word-level timing from Voiceover Artist
- `outputs/SCENES.json` — scene manifest with subtitle chunks
- `outputs/STYLE_GUIDE.json` — typography style for subtitle rendering

---

## Process

### Step 1: Verify Audio-Video Duration Match

```python
import subprocess, json

def get_duration(filepath: str) -> float:
    result = subprocess.run([
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_format", filepath
    ], capture_output=True, text=True)
    info = json.loads(result.stdout)
    return float(info["format"]["duration"])

video_dur = get_duration("outputs/final_draft.mp4")
audio_dur = get_duration("outputs/narration.mp3")
drift = abs(video_dur - audio_dur)

if drift > 2.0:
    if audio_dur < video_dur:
        # Add silence at end of audio
        pad_audio("outputs/narration.mp3", video_dur)
    else:
        # Add freeze frame to end of video
        pad_video("outputs/final_draft.mp4", audio_dur)
```

### Step 2: Generate SRT Subtitle File

```python
def build_srt(timestamps: dict, scenes: list) -> str:
    words = timestamps["words"]
    chunks = []
    current_chunk = []
    chunk_start_ms = None

    for word_data in words:
        if chunk_start_ms is None:
            chunk_start_ms = word_data["start_ms"]

        current_chunk.append(word_data["word"])
        chunk_end_ms = word_data["end_ms"]

        should_break = (
            len(current_chunk) >= 8 or
            (chunk_end_ms - chunk_start_ms) > 4000 or
            (current_chunk and current_chunk[-1].rstrip() and current_chunk[-1].rstrip()[-1] in ".?!,")
        )

        if should_break:
            chunks.append({
                "text": " ".join(current_chunk),
                "start_ms": chunk_start_ms,
                "end_ms": chunk_end_ms
            })
            current_chunk = []
            chunk_start_ms = None

    if current_chunk:
        chunks.append({
            "text": " ".join(current_chunk),
            "start_ms": chunk_start_ms,
            "end_ms": words[-1]["end_ms"]
        })

    srt_lines = []
    for i, chunk in enumerate(chunks, 1):
        start = ms_to_srt_time(chunk["start_ms"])
        end = ms_to_srt_time(chunk["end_ms"])
        srt_lines.append(f"{i}\n{start} --> {end}\n{chunk['text']}\n")

    return "\n".join(srt_lines)

def ms_to_srt_time(ms: int) -> str:
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    ms_rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms_rem:03d}"

with open("outputs/NARRATION_TIMESTAMPS.json") as f:
    timestamps = json.load(f)

with open("outputs/SCENES.json") as f:
    scenes_data = json.load(f)

srt_content = build_srt(timestamps, scenes_data["scenes"])
with open("outputs/narration.srt", "w", encoding="utf-8") as f:
    f.write(srt_content)
```

### Step 3: Determine Subtitle Style

```python
with open("outputs/STYLE_GUIDE.json") as f:
    style = json.load(f)

font_style = {
    "FontName": style.get("typography", {}).get("font", "Arial"),
    "FontSize": 28,
    "PrimaryColour": "&H00FFFFFF",   # White text
    "OutlineColour": "&H00000000",   # Black outline
    "BorderStyle": 3,
    "BackColour": "&H80000000",      # Semi-transparent black box
    "Outline": 2,
    "Shadow": 0,
    "Alignment": 2,                  # Bottom center
    "MarginV": 40
}
```

### Step 4: Mux Audio and Burn Subtitles

```python
def create_final_video(video_path, audio_path, srt_path, style, output_path):
    style_str = ",".join([f"{k}={v}" for k, v in style.items()])
    subtitle_filter = f"subtitles={srt_path}:force_style='{style_str}'"

    subprocess.run([
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", audio_path,
        "-vf", subtitle_filter,
        "-c:v", "libx264", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-shortest",
        output_path
    ], check=True)

create_final_video(
    "outputs/final_draft.mp4",
    "outputs/narration.mp3",
    "outputs/narration.srt",
    font_style,
    "outputs/final_with_subs.mp4"
)
```

### Step 5: Also Embed SRT as Soft Subtitle Track

```python
subprocess.run([
    "ffmpeg", "-y",
    "-i", "outputs/final_with_subs.mp4",
    "-i", "outputs/narration.srt",
    "-c", "copy",
    "-c:s", "mov_text",
    "-metadata:s:s:0", "language=eng",
    "outputs/final_with_subs_accessible.mp4"
], check=True)
```

---

## Quality Verification

```python
def verify_subtitle_sync(video_path: str, srt_path: str) -> dict:
    import google.generativeai as genai, base64

    model = genai.GenerativeModel("gemini-1.5-pro")

    with open(video_path, "rb") as f:
        video_bytes = f.read()
    with open(srt_path) as f:
        srt_text = f.read()

    response = model.generate_content([
        {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(video_bytes).decode()}},
        f"""Review this video and check if the subtitles are properly synchronized.
        The expected SRT timing is:
        {srt_text[:2000]}

        Report in JSON:
        {{
          "sync_accurate": true/false,
          "max_drift_ms": 0,
          "readability_score": 0.0-1.0,
          "issues": []
        }}"""
    ])

    return json.loads(response.text)
```

---

## Outputs

- `outputs/narration.srt` — SRT subtitle file
- `outputs/final_with_subs.mp4` — video with burned subtitles and audio
- `outputs/final_with_subs_accessible.mp4` — version with soft subtitle track
- `outputs/SUBTITLE_SYNC_REPORT.json` — sync verification results
