#!/usr/bin/env python3
"""
Pipeline Status Monitor — serves a live dashboard at http://localhost:7777
Shows pipeline progress, logs, and output files in real time.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 7777
# Absolute path — works regardless of sandbox CWD
_PROJECT = Path("/Users/OYMSolutions/Library/CloudStorage/GoogleDrive-mhernandez@onyourmarksolutions.com/My Drive/On Your Mark Solutions/Production (Shared)/Clients Projects/Car T Cell Therapy")
OUTPUTS = _PROJECT / "outputs"

HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>CAR T-Cell Video Pipeline — Status</title>
<meta http-equiv="refresh" content="5">
<style>
  body {{ font-family: 'SF Mono', monospace; background: #0a0a1a; color: #e0e0ff; margin: 0; padding: 24px; }}
  h1 {{ color: #7eb8f7; font-size: 1.2em; margin-bottom: 4px; }}
  h2 {{ color: #aaddff; font-size: 0.95em; margin: 20px 0 6px; border-bottom: 1px solid #223; padding-bottom: 4px; }}
  .badge {{ display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 0.8em; font-weight: bold; }}
  .pass {{ background: #1a3d1a; color: #4eff9e; }}
  .fail {{ background: #3d1a1a; color: #ff6060; }}
  .pending {{ background: #1a2a3d; color: #7eb8f7; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 0.85em; }}
  th {{ text-align: left; padding: 4px 10px; color: #7eb8f7; background: #111; }}
  td {{ padding: 3px 10px; border-bottom: 1px solid #1a1a2e; }}
  .log {{ background: #060612; padding: 12px; border-radius: 6px; font-size: 0.78em; max-height: 300px; overflow-y: auto; white-space: pre-wrap; color: #a0c8ff; }}
  .subtitle {{ color: #556; font-size: 0.8em; }}
</style>
</head>
<body>
<h1>CAR T-Cell Therapy Video Pipeline</h1>
<p class="subtitle">Auto-refreshes every 5 seconds &nbsp;|&nbsp; Target: 1:40 (100s) animated explainer</p>

{outputs_section}

{qa_section}

{log_section}
</body>
</html>
"""

def file_status(path: Path) -> str:
    if path.exists() and path.stat().st_size > 0:
        size = path.stat().st_size
        sz = f"{size/1024/1024:.1f} MB" if size > 1024*1024 else f"{size/1024:.0f} KB"
        return f'<span class="badge pass">✓ {sz}</span>'
    return '<span class="badge pending">pending</span>'

def build_page():
    files = [
        ("STYLE_GUIDE.json", "Style fingerprint from reference video"),
        ("SCRIPT.md", "Narration script (scene-by-scene)"),
        ("SCENES.json", "Machine scene manifest + Veo prompts"),
        ("final_draft.mp4", "Silent assembled video"),
        ("narration.mp3", "TTS narration audio"),
        ("NARRATION_TIMESTAMPS.json", "Word-level timing map"),
        ("narration.srt", "SRT subtitle file"),
        ("final_with_subs.mp4", "Video + audio + subtitles"),
        ("QA_REPORT.json", "QA review report"),
        ("FINAL_VIDEO.mp4", "APPROVED deliverable"),
    ]

    rows = ""
    for fname, desc in files:
        p = OUTPUTS / fname
        rows += f"<tr><td>{fname}</td><td>{desc}</td><td>{file_status(p)}</td></tr>"

    outputs_section = f"""
<h2>Output Files</h2>
<table>
<tr><th>File</th><th>Description</th><th>Status</th></tr>
{rows}
</table>"""

    # QA Report
    qa_path = OUTPUTS / "QA_REPORT.json"
    if qa_path.exists():
        try:
            qa = json.loads(qa_path.read_text())
            overall = qa.get("overall_pass", False)
            badge_class = "pass" if overall else "fail"
            badge_text = "APPROVED" if overall else "NEEDS REVISION"
            scores = qa.get("scores", {})
            score_rows = "".join(
                f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in scores.items()
            )
            qa_section = f"""
<h2>QA Report <span class="badge {badge_class}">{badge_text}</span></h2>
<table><tr><th>Dimension</th><th>Score</th></tr>{score_rows}</table>"""
        except Exception:
            qa_section = "<h2>QA Report</h2><p>Parsing error.</p>"
    else:
        qa_section = ""

    # Pipeline log (last 50 lines)
    log_path = OUTPUTS / "pipeline.log"
    if log_path.exists():
        lines = log_path.read_text().splitlines()
        tail = "\n".join(lines[-50:])
        log_section = f'<h2>Pipeline Log (last 50 lines)</h2><div class="log">{tail}</div>'
    else:
        log_section = '<h2>Pipeline Log</h2><p style="color:#556">No log yet. Run pipeline.py to start.</p>'

    return HTML.format(
        outputs_section=outputs_section,
        qa_section=qa_section,
        log_section=log_section
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        content = build_page().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass  # suppress request logs


if __name__ == "__main__":
    OUTPUTS.mkdir(exist_ok=True)
    print(f"📊 Status dashboard running at http://localhost:{PORT}")
    print("   Auto-refreshes every 5 seconds. Ctrl+C to stop.")
    HTTPServer(("localhost", PORT), Handler).serve_forever()
