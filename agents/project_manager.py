"""
Project Manager Agent — Style extraction from reference video via Gemini.
Produces outputs/STYLE_GUIDE.json and outputs/PROJECT_BRIEF.md.
"""
import base64
import json
import logging
import re
import sys
from pathlib import Path

log = logging.getLogger("agent.project_manager")

# ── Gemini ─────────────────────────────────────────────────────────────────────
try:
    import google.generativeai as genai
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False


STYLE_EXTRACTION_PROMPT = """Analyze this reference video and extract a detailed visual style guide.
Return ONLY valid JSON — no markdown, no explanation — with exactly these keys:

{
  "color_palette": ["#hex1", "#hex2", "#hex3", "#hex4", "#hex5"],
  "animation_style": "description (e.g. smooth morph, particle, cut, fade)",
  "camera_motion": "description (e.g. slow zoom, static, dolly, pan)",
  "typography": {
    "font": "font family or style description",
    "weight": "bold/regular/light",
    "placement": "bottom-third/center/lower-left",
    "style": "sans-serif/serif/monospace"
  },
  "pacing": {
    "average_scene_duration_seconds": 12,
    "cuts_per_minute": 5,
    "overall_tempo": "slow/medium/fast"
  },
  "mood": "clinical/warm/dramatic/educational/inspirational",
  "visual_metaphors": ["metaphor1", "metaphor2"],
  "lighting": "description (e.g. soft diffuse, bioluminescent, high contrast)",
  "render_style": "description (e.g. photorealistic 3D, flat illustration, cel-shaded)",
  "background": "description (e.g. dark gradient, abstract particles, deep space blue)",
  "notes": "any other notable stylistic observations"
}"""


def extract_style_guide(reference_video_path: str, gemini_key: str) -> dict:
    """Analyze reference video with Gemini 1.5 Pro and extract style guide."""
    if not _HAS_GENAI:
        raise RuntimeError("google-generativeai not installed")

    log.info(f"Reading reference video: {reference_video_path}")
    video_path = Path(reference_video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"Reference video not found: {reference_video_path}")

    video_bytes = video_path.read_bytes()
    video_b64 = base64.b64encode(video_bytes).decode()
    log.info(f"Video size: {len(video_bytes)/1024/1024:.1f} MB — uploading to Gemini...")

    genai.configure(api_key=gemini_key)
    model = genai.GenerativeModel("gemini-2.5-flash")

    response = model.generate_content([
        {
            "inline_data": {
                "mime_type": "video/mp4",
                "data": video_b64
            }
        },
        STYLE_EXTRACTION_PROMPT
    ])

    raw = response.text.strip()
    # Strip markdown fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    style_guide = json.loads(raw)
    log.info(f"Style guide extracted: mood={style_guide.get('mood')}, "
             f"animation={style_guide.get('animation_style')}")
    return style_guide


def write_project_brief(style_guide: dict, content_brief_path: str,
                        output_dir: Path, target_duration: int = 100) -> str:
    """Create PROJECT_BRIEF.md combining style guide + content brief summary."""
    brief_text = Path(content_brief_path).read_text()[:500]  # first 500 chars for summary

    brief_md = f"""# CAR T-Cell Therapy Video — Project Brief

## Target
- Duration: {target_duration} seconds (1:40)
- Narration budget: ~{round(target_duration * 130 / 60)} words at 130 wpm
- Scene count: 5–6 scenes

## Style Reference (extracted from reference video)
- **Mood:** {style_guide.get('mood')}
- **Animation:** {style_guide.get('animation_style')}
- **Camera:** {style_guide.get('camera_motion')}
- **Lighting:** {style_guide.get('lighting')}
- **Render style:** {style_guide.get('render_style')}
- **Color palette:** {', '.join(style_guide.get('color_palette', []))}
- **Pacing:** {style_guide.get('pacing', {}).get('average_scene_duration_seconds')}s avg scene

## Content Summary
{brief_text}...

## Revision Budget
Max 3 QA revision loops before escalating to human.
"""
    out_path = output_dir / "PROJECT_BRIEF.md"
    out_path.write_text(brief_md)
    log.info(f"Project brief written: {out_path}")
    return str(out_path)


def run(reference_video: str, content_brief: str, gemini_key: str,
        output_dir: str = "outputs") -> dict:
    """Full project manager startup sequence."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    style_guide_path = out / "STYLE_GUIDE.json"

    # If already extracted, skip
    if style_guide_path.exists():
        log.info("STYLE_GUIDE.json already exists — skipping extraction")
        style_guide = json.loads(style_guide_path.read_text())
    else:
        style_guide = extract_style_guide(reference_video, gemini_key)
        style_guide_path.write_text(json.dumps(style_guide, indent=2))
        log.info(f"Style guide saved: {style_guide_path}")

    brief_path = write_project_brief(style_guide, content_brief, out)

    return {
        "status": "completed",
        "style_guide": str(style_guide_path),
        "project_brief": brief_path,
        "style_summary": {
            "mood": style_guide.get("mood"),
            "animation": style_guide.get("animation_style"),
            "color_palette": style_guide.get("color_palette", [])[:3]
        }
    }
