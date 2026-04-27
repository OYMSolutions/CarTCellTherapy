"""
QA Reviewer Agent — 6-dimension quality check using Gemini video understanding.
Input: final_with_subs.mp4 + reference_video.mp4 + STYLE_GUIDE.json + SCENES.json + SCRIPT.md
Output: outputs/QA_REPORT.json, outputs/QA_APPROVED.flag (if passing)
"""
import base64
import json
import logging
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("agent.qa_reviewer")

try:
    import google.generativeai as genai
    _HAS_GENAI = True
except ImportError:
    _HAS_GENAI = False

import os
FFPROBE = os.path.expanduser("~/bin/ffprobe")


def _upload_video(path: str) -> "genai.File":
    """Upload a video to the Files API and wait for processing."""
    log.info(f"  Uploading {Path(path).name} ({Path(path).stat().st_size/1024/1024:.1f} MB) via Files API...")
    f = genai.upload_file(path=path, mime_type="video/mp4")
    # Wait for ACTIVE state (may need processing time for long videos)
    for _ in range(30):
        if f.state.name == "ACTIVE":
            break
        if f.state.name == "FAILED":
            raise RuntimeError(f"File upload failed: {path}")
        time.sleep(3)
        f = genai.get_file(f.name)
    log.info(f"  Upload ready: {f.name}")
    return f


def get_duration(path: str) -> float:
    result = subprocess.run([
        FFPROBE, "-v", "quiet", "-print_format", "json", "-show_format", path
    ], capture_output=True, text=True, check=True)
    return float(json.loads(result.stdout)["format"]["duration"])


def _encode_video(path: str) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode()


# ── Individual QA checks ───────────────────────────────────────────────────────

def check_style_match(produced: str, reference: str, style_guide: dict,
                      model) -> dict:
    log.info("Check 1/6: Style match...")
    # Use Files API — inline base64 would exceed limits for large reference video
    ref_file  = _upload_video(reference)
    prod_file = _upload_video(produced)

    response = model.generate_content([
        ref_file,
        prod_file,
        f"""Compare these two videos. The first is the style reference; the second is the produced video.
Rate how well the produced video matches the reference style.
Expected style: {json.dumps(style_guide)}

Return ONLY valid JSON:
{{
  "overall_style_score": 0.0,
  "color_palette_match": 0.0,
  "animation_style_match": 0.0,
  "lighting_match": 0.0,
  "pacing_match": 0.0,
  "style_pass": false,
  "style_issues": []
}}
Pass threshold for overall_style_score: 0.80"""
    ])
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip())
    result = json.loads(raw)
    result["style_pass"] = result.get("overall_style_score", 0) >= 0.80
    log.info(f"  Style score: {result.get('overall_style_score'):.2f} "
             f"({'PASS' if result['style_pass'] else 'FAIL'})")
    return result


def check_av_sync(produced: str, model) -> dict:
    log.info("Check 2/6: A/V sync...")
    response = model.generate_content([
        {"inline_data": {"mime_type": "video/mp4", "data": _encode_video(produced)}},
        """Analyze audio-visual synchronization. Does the narration align with scene transitions?
Return ONLY valid JSON:
{
  "sync_pass": false,
  "estimated_max_drift_ms": 0,
  "sync_issues": [],
  "pacing_appropriate": true
}
Pass threshold: estimated_max_drift_ms ≤ 200"""
    ])
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip())
    result = json.loads(raw)
    result["sync_pass"] = result.get("estimated_max_drift_ms", 999) <= 200
    log.info(f"  Sync drift: {result.get('estimated_max_drift_ms')}ms "
             f"({'PASS' if result['sync_pass'] else 'FAIL'})")
    return result


def check_subtitle_accuracy(produced: str, script_path: str, model) -> dict:
    log.info("Check 3/6: Subtitle accuracy...")
    approved = Path(script_path).read_text()[:3000]
    response = model.generate_content([
        {"inline_data": {"mime_type": "video/mp4", "data": _encode_video(produced)}},
        f"""Read all subtitle text visible in this video. Compare against the approved script.
Approved script (first 3000 chars):
{approved}

Return ONLY valid JSON:
{{
  "subtitle_accuracy_score": 0.0,
  "subtitle_pass": false,
  "missing_lines": [],
  "incorrect_text": [],
  "timing_issues": []
}}
Pass threshold: 0.95"""
    ])
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip())
    result = json.loads(raw)
    result["subtitle_pass"] = result.get("subtitle_accuracy_score", 0) >= 0.95
    log.info(f"  Subtitle accuracy: {result.get('subtitle_accuracy_score'):.2f} "
             f"({'PASS' if result['subtitle_pass'] else 'FAIL'})")
    return result


def check_scene_completeness(produced: str, scenes_path: str, model) -> dict:
    log.info("Check 4/6: Scene completeness...")
    manifest = json.loads(Path(scenes_path).read_text())
    expected = [s["title"] for s in manifest["scenes"]]
    expected_dur = manifest["total_duration_seconds"]
    actual_dur = get_duration(produced)

    response = model.generate_content([
        {"inline_data": {"mime_type": "video/mp4", "data": _encode_video(produced)}},
        f"""This video should contain {len(expected)} scenes.
Expected scene titles: {json.dumps(expected)}
Expected duration: {expected_dur}s  Actual: {actual_dur:.1f}s

Return ONLY valid JSON:
{{
  "scenes_found": [],
  "scenes_missing": [],
  "completeness_pass": false,
  "duration_delta_seconds": 0
}}"""
    ])
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip())
    result = json.loads(raw)
    result["completeness_pass"] = (
        len(result.get("scenes_missing", [])) == 0 and
        abs(result.get("duration_delta_seconds", 999)) <= expected_dur * 0.05
    )
    log.info(f"  Completeness: missing={result.get('scenes_missing')} "
             f"({'PASS' if result['completeness_pass'] else 'FAIL'})")
    return result


def check_medical_accuracy(produced: str, content_brief_path: str, model) -> dict:
    log.info("Check 5/6: Medical accuracy...")
    brief = Path(content_brief_path).read_text()[:2000]
    response = model.generate_content([
        {"inline_data": {"mime_type": "video/mp4", "data": _encode_video(produced)}},
        f"""Review this αPD-L1-IL-12 fusion protein explainer for medical accuracy.
Content requirements: {brief}

Flag: unsupported claims, missing mechanism steps, visual inaccuracies, misleading language.

Return ONLY valid JSON:
{{
  "medical_accuracy_pass": false,
  "unsupported_claims": [],
  "missing_mechanisms": [],
  "visual_inaccuracies": [],
  "severity": "none"
}}
Pass: severity == "none" OR (severity == "minor" AND unsupported_claims == [])"""
    ])
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip())
    result = json.loads(raw)
    sev = result.get("severity", "major")
    result["medical_accuracy_pass"] = (
        sev == "none" or (sev == "minor" and not result.get("unsupported_claims"))
    )
    log.info(f"  Medical: severity={sev} "
             f"({'PASS' if result['medical_accuracy_pass'] else 'FAIL'})")
    return result


def check_pacing(produced: str, scenes_path: str) -> dict:
    log.info("Check 6/6: Pacing...")
    manifest = json.loads(Path(scenes_path).read_text())
    expected = sum(s["duration_seconds"] for s in manifest["scenes"])
    actual = get_duration(produced)
    delta = (actual - expected) / expected * 100
    passing = abs(delta) <= 15
    log.info(f"  Pacing: actual={actual:.1f}s expected={expected}s "
             f"delta={delta:.1f}% ({'PASS' if passing else 'FAIL'})")
    return {
        "pacing_pass": passing,
        "actual_duration": round(actual, 2),
        "expected_duration": expected,
        "delta_percent": round(delta, 2)
    }


# ── Compile report ─────────────────────────────────────────────────────────────

def compile_report(checks: dict, style_guide: dict) -> dict:
    all_pass = all([
        checks["style"]["style_pass"],
        checks["sync"]["sync_pass"],
        checks["subtitles"]["subtitle_pass"],
        checks["completeness"]["completeness_pass"],
        checks["medical"]["medical_accuracy_pass"],
        checks["pacing"]["pacing_pass"],
    ])

    failures = {}
    if not checks["style"]["style_pass"]:
        failures["video-synthesizer"] = {
            "issue": "style_mismatch",
            "details": checks["style"].get("style_issues", []),
            "correction": (f"Regenerate failing scenes with stronger adherence to "
                          f"color palette {style_guide.get('color_palette')} and "
                          f"animation style '{style_guide.get('animation_style')}'")
        }
    if not checks["sync"]["sync_pass"] or not checks["subtitles"]["subtitle_pass"]:
        failures["subtitle-encoder"] = {
            "issue": "sync_or_subtitle_failure",
            "drift_ms": checks["sync"].get("estimated_max_drift_ms"),
            "accuracy": checks["subtitles"].get("subtitle_accuracy_score"),
            "details": (checks["sync"].get("sync_issues", []) +
                       checks["subtitles"].get("timing_issues", []))
        }
    if not checks["completeness"]["completeness_pass"]:
        failures.setdefault("video-synthesizer", {})
        failures["video-synthesizer"]["missing_scenes"] = (
            checks["completeness"].get("scenes_missing", [])
        )
    if not checks["medical"]["medical_accuracy_pass"]:
        failures["script-writer"] = {
            "issue": "medical_inaccuracy",
            "severity": checks["medical"].get("severity"),
            "unsupported_claims": checks["medical"].get("unsupported_claims", []),
            "correction": "Revise script — remove unsupported claims, add missing mechanisms"
        }
    if not checks["pacing"]["pacing_pass"]:
        failures["scene-parser"] = {
            "issue": "pacing_off",
            "delta_percent": checks["pacing"].get("delta_percent"),
            "correction": "Rebalance scene durations to sum to 100 seconds ±5%"
        }

    return {
        "overall_pass": all_pass,
        "review_timestamp": datetime.utcnow().isoformat(),
        "scores": {
            "style_match": checks["style"].get("overall_style_score"),
            "av_sync_drift_ms": checks["sync"].get("estimated_max_drift_ms"),
            "subtitle_accuracy": checks["subtitles"].get("subtitle_accuracy_score"),
            "scenes_complete": len(checks["completeness"].get("scenes_missing", [])) == 0,
            "medical_severity": checks["medical"].get("severity"),
            "pacing_delta_pct": checks["pacing"].get("delta_percent"),
        },
        "failures": failures,
        "recommendation": "APPROVE" if all_pass else "REVISE"
    }


# ── Entry point ────────────────────────────────────────────────────────────────

def run(produced_video: str, reference_video: str, scenes_path: str,
        script_path: str, content_brief_path: str, style_guide_path: str,
        gemini_key: str, output_dir: str = "outputs") -> dict:

    if not _HAS_GENAI:
        raise RuntimeError("google-generativeai not installed")

    out = Path(output_dir)
    style_guide = json.loads(Path(style_guide_path).read_text())

    genai.configure(api_key=gemini_key)
    model = genai.GenerativeModel("gemini-2.5-flash")

    log.info("=== QA Review starting ===")
    checks = {
        "style":        check_style_match(produced_video, reference_video, style_guide, model),
        "sync":         check_av_sync(produced_video, model),
        "subtitles":    check_subtitle_accuracy(produced_video, script_path, model),
        "completeness": check_scene_completeness(produced_video, scenes_path, model),
        "medical":      check_medical_accuracy(produced_video, content_brief_path, model),
        "pacing":       check_pacing(produced_video, scenes_path),
    }

    report = compile_report(checks, style_guide)

    report_path = out / "QA_REPORT.json"
    report_path.write_text(json.dumps(report, indent=2))

    if report["overall_pass"]:
        (out / "QA_APPROVED.flag").touch()
        log.info("=== QA PASSED — video approved ✅ ===")
    else:
        failing = list(report["failures"].keys())
        log.info(f"=== QA FAILED — failing agents: {failing} ===")

    return report
