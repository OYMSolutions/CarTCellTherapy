"""
Scene Parser Agent — converts SCRIPT.md into SCENES.json with Gemini Veo prompts.
Input: outputs/SCRIPT.md + outputs/STYLE_GUIDE.json
Output: outputs/SCENES.json
"""
import json
import logging
import re
from pathlib import Path

log = logging.getLogger("agent.scene_parser")

try:
    import google.generativeai as genai
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False


PARSE_PROMPT = """Parse this video script into a structured JSON scene manifest.

SCRIPT:
{script}

STYLE GUIDE:
{style_guide}

Return ONLY valid JSON — no markdown, no explanation — in this exact format:

{{
  "project_title": "αPD-L1-IL-12 Fusion Protein Mechanism of Action",
  "total_duration_seconds": 100,
  "total_scenes": <N>,
  "style_guide_ref": "outputs/STYLE_GUIDE.json",
  "scenes": [
    {{
      "scene_number": 1,
      "title": "Scene title",
      "duration_seconds": 20,
      "cumulative_start_seconds": 0,
      "mood": "precise",
      "narration_text": "Exact narration words from script",
      "on_screen_text": "Label text or empty string",
      "gemini_video_prompt": "Full engineered Gemini Veo prompt (see rules below)",
      "reference_images": [],
      "requires_chunking": false,
      "subtitle_start_ms": 0,
      "subtitle_end_ms": 20000,
      "subtitle_chunks": [
        {{"text": "First subtitle chunk", "start_ms": 0, "end_ms": 3000, "timing": "estimated"}},
        {{"text": "next chunk", "start_ms": 3000, "end_ms": 6000, "timing": "estimated"}}
      ]
    }}
  ]
}}

GEMINI VEO PROMPT ENGINEERING RULES:
For each scene's gemini_video_prompt:
1. Start with the Visual Direction from the script (verbatim or paraphrased precisely)
2. Add style from the style guide: "Style: {animation_style} animation, {lighting} lighting, {color_palette_str} color palette."
3. Add camera: "Camera: {camera_motion}."
4. Add duration: "Duration: <N> seconds."
5. Add mood: "Mood: <mood>."
6. Add medical quality tags: "Medical textbook illustration quality. Photorealistic 3D rendering of biological structures. No text overlays. No watermarks."
7. For scenes with IL-12 activation: add "Teal bioluminescent glow on IL-12 cytokine domain."
8. For tumor destruction scenes: add "Non-graphic cell death, graceful particle dissolution."
9. For cold-to-hot TME scenes: add "Color temperature shifts from cold blue to warm red/orange."
10. Set "requires_chunking": true if duration_seconds > 8

SUBTITLE CHUNK RULES:
- Split narration into chunks of ≤8 words each
- Distribute timing evenly across scene duration
- Mark all "timing": "estimated" (will be refined against actual audio)
- Never split drug name "αPD-L1-IL-12" across chunks

VALIDATION:
- Sum of all duration_seconds MUST equal 100 (±2 seconds acceptable)
- Every scene MUST have gemini_video_prompt (non-empty)
- cumulative_start_seconds must be correct running total"""


def _split_subtitle_chunks(narration: str, start_ms: int, end_ms: int) -> list:
    """Split narration text into ≤8-word subtitle chunks with estimated timing."""
    words = narration.split()
    if not words:
        return []

    chunks = []
    current_chunk = []
    total_ms = end_ms - start_ms
    ms_per_word = total_ms / max(len(words), 1)
    word_idx = 0

    for word in words:
        current_chunk.append(word)
        word_idx += 1

        punct_break = word.rstrip()[-1] in ".?!," if word.rstrip() else False
        if len(current_chunk) >= 8 or (punct_break and len(current_chunk) >= 3):
            chunk_start = start_ms + int((word_idx - len(current_chunk)) * ms_per_word)
            chunk_end = start_ms + int(word_idx * ms_per_word)
            chunks.append({
                "text": " ".join(current_chunk),
                "start_ms": chunk_start,
                "end_ms": chunk_end,
                "timing": "estimated"
            })
            current_chunk = []

    if current_chunk:
        chunk_start = start_ms + int((word_idx - len(current_chunk)) * ms_per_word)
        chunks.append({
            "text": " ".join(current_chunk),
            "start_ms": chunk_start,
            "end_ms": end_ms,
            "timing": "estimated"
        })

    return chunks


def run(script_path: str, style_guide_path: str, gemini_key: str,
        output_dir: str = "outputs", correction: str = None) -> dict:
    """Parse script into SCENES.json with Gemini Veo prompts."""
    if not _HAS_GENAI:
        raise RuntimeError("google-generativeai not installed")

    script = Path(script_path).read_text()
    style_guide = json.loads(Path(style_guide_path).read_text())
    out = Path(output_dir)

    # Build style summary for prompt
    palette = style_guide.get("color_palette", ["#0a1628", "#1e4d8c", "#00d4ff"])
    palette_str = ", ".join(palette[:4])

    prompt = PARSE_PROMPT.format(
        script=script,
        style_guide=json.dumps(style_guide, indent=2),
        animation_style=style_guide.get("animation_style", "smooth morph"),
        lighting=style_guide.get("lighting", "bioluminescent"),
        color_palette_str=palette_str,
        camera_motion=style_guide.get("camera_motion", "slow zoom")
    )

    if correction:
        prompt += f"\n\nCORRECTION REQUIRED:\n{correction}"

    log.info("Scene Parser calling Gemini 1.5 Pro...")
    genai.configure(api_key=gemini_key)
    model = genai.GenerativeModel("gemini-2.5-flash")
    response = model.generate_content(prompt)

    raw = response.text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    manifest = json.loads(raw)

    # Post-process: add subtitle chunks if missing, fix cumulative timestamps
    cumulative = 0
    for scene in manifest.get("scenes", []):
        scene["cumulative_start_seconds"] = cumulative
        dur = scene.get("duration_seconds", 10)
        scene["subtitle_start_ms"] = cumulative * 1000
        scene["subtitle_end_ms"] = (cumulative + dur) * 1000
        scene["requires_chunking"] = dur > 8

        if not scene.get("subtitle_chunks"):
            scene["subtitle_chunks"] = _split_subtitle_chunks(
                scene.get("narration_text", ""),
                scene["subtitle_start_ms"],
                scene["subtitle_end_ms"]
            )
        cumulative += dur

    manifest["total_duration_seconds"] = cumulative
    manifest["total_scenes"] = len(manifest.get("scenes", []))

    scenes_path = out / "SCENES.json"
    scenes_path.write_text(json.dumps(manifest, indent=2))

    log.info(f"SCENES.json written: {manifest['total_scenes']} scenes, "
             f"{manifest['total_duration_seconds']}s total → {scenes_path}")

    return {
        "status": "completed",
        "output": str(scenes_path),
        "total_scenes": manifest["total_scenes"],
        "total_duration_seconds": manifest["total_duration_seconds"]
    }
