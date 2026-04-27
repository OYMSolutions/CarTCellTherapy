"""
Script Writer Agent — generates scene-by-scene narration script via Gemini.
Input: content_brief.md + STYLE_GUIDE.json
Output: outputs/SCRIPT.md
"""
import json
import logging
import re
from pathlib import Path

log = logging.getLogger("agent.script_writer")

try:
    import google.generativeai as genai
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False


SCRIPT_PROMPT = """You are a medical science communicator producing a scene-by-scene narration script
for a 1:40 (100 second) animated explainer video about a cancer drug mechanism.

CONTENT BRIEF:
{brief}

VISUAL STYLE GUIDE:
{style_guide}

INSTRUCTIONS:
- Total narration: approximately 217 words (130 wpm × 100s ÷ 60)
- Create exactly 5–6 scenes matching the timestamps in the brief (0:00, 0:20, 0:40, 1:00, 1:20)
- Include a brief Scene 4.5 (bonus immune cascade scene, ~5s) between Scene 4 and Scene 5
- Match the mood: {mood}
- Animation style: {animation_style}
- Color tone: progresses from cool/blue (immunosuppressed) to warm/red (activated)

For EACH scene, use EXACTLY this format:

## SCENE [N] | [TITLE] | [DURATION]s

**Visual Direction:**
[2-3 sentences. Be specific about 3D structures, camera motion, colors, and what is labeled/highlighted.
Describe the visual metaphors from the brief. Reference bioluminescent teal for IL-12 glow.
Always end with: "No text overlays. No watermarks. Medical illustration quality."]

**Narration:**
[Exact voiceover words. Active voice. Short sentences. ~130 wpm pace.
Use the provided script text from the brief, refined for ear not eye.]

**On-Screen Text:**
[≤5 words label or callout, or "None"]

**Mood/Tone:**
[One word]

---

IMPORTANT:
- Keep the narration text VERY CLOSE to the provided script in the brief — do not invent new medical claims
- Scenes 1-5 durations must sum to exactly 100 seconds (Scene 4.5 is ~5s extra if included)
- Visual directions must describe 3D bioluminescent cellular animation, NOT live action
- Never suggest using real patient imagery or licensed footage"""


def run(content_brief_path: str, style_guide_path: str, gemini_key: str,
        output_dir: str = "outputs", correction: str = None) -> dict:
    """Generate narration script from content brief and style guide."""
    if not _HAS_GENAI:
        raise RuntimeError("google-generativeai not installed")

    brief = Path(content_brief_path).read_text()
    style_guide = json.loads(Path(style_guide_path).read_text())
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    mood = style_guide.get("mood", "clinical and precise")
    animation = style_guide.get("animation_style", "smooth morph 3D")

    prompt = SCRIPT_PROMPT.format(
        brief=brief,
        style_guide=json.dumps(style_guide, indent=2),
        mood=mood,
        animation_style=animation
    )

    if correction:
        prompt += f"\n\nCORRECTION REQUIRED:\n{correction}\nFix the above issues in this revision."

    log.info("Script Writer calling Gemini 1.5 Pro...")
    genai.configure(api_key=gemini_key)
    model = genai.GenerativeModel("gemini-2.5-flash")
    response = model.generate_content(prompt)

    script_text = response.text.strip()

    # Build header
    scene_count = script_text.count("## SCENE")
    header = f"""# αPD-L1-IL-12 Fusion Protein Explainer Video — Script
**Version:** 1.0
**Total Scenes:** {scene_count}
**Estimated Duration:** 1:40 (100s)
**Audience:** Medical/scientific stakeholders
**Style Reference:** inputs/reference_video.mp4

---

"""
    full_script = header + script_text

    script_path = out / "SCRIPT.md"
    script_path.write_text(full_script)

    # Quick validation
    word_count = sum(
        len(re.findall(r'\*\*Narration:\*\*\s*(.*?)(?=\*\*|---|\Z)', s, re.DOTALL))
        for s in [script_text]
    )
    log.info(f"Script written: {scene_count} scenes → {script_path}")

    return {
        "status": "completed",
        "output": str(script_path),
        "scene_count": scene_count
    }
