"""
Voiceover Artist Agent — Gemini TTS narration with word-level timestamps.
Input: outputs/SCENES.json + outputs/STYLE_GUIDE.json
Output: outputs/narration.wav, outputs/narration.mp3, outputs/NARRATION_TIMESTAMPS.json
"""
import base64
import json
import logging
import os
import re
import struct
import subprocess
import wave
from pathlib import Path

log = logging.getLogger("agent.voiceover_artist")

FFMPEG = os.path.expanduser("~/bin/ffmpeg")

try:
    from google import genai
    from google.genai import types as genai_types
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False

# Voice character map by mood
VOICE_MAP = {
    "clinical":      "Charon",   # Deep, authoritative
    "precise":       "Charon",
    "educational":   "Kore",     # Clear, friendly
    "warm":          "Aoede",    # Warm baritone
    "hopeful":       "Aoede",
    "dramatic":      "Fenrir",   # Strong, direct
    "urgent":        "Fenrir",
    "inspirational": "Aoede",
}
DEFAULT_VOICE = "Charon"

TIMESTAMP_PROMPT = """Transcribe this narration audio with precise word-level timestamps in milliseconds.
Return ONLY valid JSON — no markdown — in exactly this format:
{{
  "words": [
    {{"word": "first", "start_ms": 0, "end_ms": 280}},
    {{"word": "word", "start_ms": 290, "end_ms": 560}}
  ],
  "total_duration_ms": 0,
  "speaker_pace_wpm": 130
}}
Include every word. Timestamps must be monotonically increasing."""


def _save_wav(pcm_bytes: bytes, path: str, sample_rate: int = 24000):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)


def _wav_to_mp3(wav_path: str, mp3_path: str):
    subprocess.run([
        FFMPEG, "-y",
        "-i", wav_path,
        "-codec:a", "libmp3lame", "-qscale:a", "2",
        mp3_path
    ], check=True, capture_output=True)


def _pick_voice(style_guide: dict) -> str:
    mood = style_guide.get("mood", "").lower()
    for key, voice in VOICE_MAP.items():
        if key in mood:
            return voice
    return DEFAULT_VOICE


def synthesize(scenes: list, style_guide: dict, gemini_key: str) -> bytes:
    """Generate full narration PCM audio via Gemini TTS."""
    client = genai.Client(api_key=gemini_key)

    voice = _pick_voice(style_guide)
    log.info(f"Voice selected: {voice} (mood: {style_guide.get('mood')})")

    # Build SSML with scene break pauses
    ssml_parts = ["<speak>"]
    for scene in scenes:
        text = scene.get("narration_text", "").strip()
        if text:
            ssml_parts.append(f"<p>{text}</p>")
            ssml_parts.append('<break time="500ms"/>')
    ssml_parts.append("</speak>")
    full_ssml = "\n".join(ssml_parts)

    log.info("Calling Gemini TTS...")
    response = client.models.generate_content(
        model="gemini-2.5-flash-preview-tts",
        contents=full_ssml,
        config=genai_types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=genai_types.SpeechConfig(
                voice_config=genai_types.VoiceConfig(
                    prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(
                        voice_name=voice
                    )
                )
            ),
        ),
    )

    audio_data = response.candidates[0].content.parts[0].inline_data.data
    if isinstance(audio_data, str):
        audio_data = base64.b64decode(audio_data)
    return audio_data


def get_timestamps(mp3_path: str, gemini_key: str) -> dict:
    """Upload audio to Gemini and get word-level timestamps."""
    client = genai.Client(api_key=gemini_key)

    audio_b64 = base64.b64encode(Path(mp3_path).read_bytes()).decode()
    log.info("Requesting word-level timestamps from Gemini...")

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[
            {"inline_data": {"mime_type": "audio/mpeg", "data": audio_b64}},
            TIMESTAMP_PROMPT
        ]
    )

    raw = response.text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    timestamps = json.loads(raw)
    word_count = len(timestamps.get("words", []))
    total_ms = timestamps.get("total_duration_ms", 0)
    if not total_ms and timestamps["words"]:
        total_ms = timestamps["words"][-1]["end_ms"]
        timestamps["total_duration_ms"] = total_ms

    log.info(f"Timestamps: {word_count} words, {total_ms/1000:.1f}s total")
    return timestamps


def run(scenes_path: str, style_guide_path: str, gemini_key: str,
        output_dir: str = "outputs") -> dict:
    """Generate narration audio and word-level timestamp map."""
    if not _HAS_GENAI:
        raise RuntimeError("google-genai not installed — run: pip install google-genai")

    manifest = json.loads(Path(scenes_path).read_text())
    style_guide = json.loads(Path(style_guide_path).read_text())
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    wav_path = str(out / "narration.wav")
    mp3_path = str(out / "narration.mp3")
    ts_path = str(out / "NARRATION_TIMESTAMPS.json")

    scenes_with_narration = [
        s for s in manifest["scenes"] if s.get("narration_text", "").strip()
    ]

    # Generate audio
    if Path(mp3_path).exists() and Path(mp3_path).stat().st_size > 10000:
        log.info("narration.mp3 already exists — skipping synthesis")
    else:
        pcm_bytes = synthesize(scenes_with_narration, style_guide, gemini_key)
        _save_wav(pcm_bytes, wav_path)
        _wav_to_mp3(wav_path, mp3_path)
        log.info(f"Audio saved: {mp3_path} ({Path(mp3_path).stat().st_size/1024:.0f} KB)")

    # Get timestamps
    if Path(ts_path).exists():
        log.info("NARRATION_TIMESTAMPS.json already exists — skipping")
        timestamps = json.loads(Path(ts_path).read_text())
    else:
        timestamps = get_timestamps(mp3_path, gemini_key)
        Path(ts_path).write_text(json.dumps(timestamps, indent=2))

    return {
        "status": "completed",
        "audio": mp3_path,
        "audio_wav": wav_path,
        "timestamps": ts_path,
        "duration_ms": timestamps.get("total_duration_ms", 0),
        "word_count": len(timestamps.get("words", []))
    }
