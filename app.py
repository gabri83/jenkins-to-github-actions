"""
Flask web application — Jenkins to GitHub Actions converter.

Environment variables (never log these):
  OPENAI_API_KEY     : optional, enables AI step translation
  GH_TOKEN           : GitHub personal access token for PR creation
  SECRET_KEY         : Flask session secret (defaults to random bytes)
"""

from __future__ import annotations

import os
import sys
import json
from pathlib import Path

from flask import Flask, request, jsonify, render_template, abort

# Ensure src/ is importable
sys.path.insert(0, str(Path(__file__).parent))

from src.converter import convert, ConversionResult
from src.github_pr import open_pull_request, PRResult

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.environ.get("SECRET_KEY", os.urandom(32))


# ── Helper: serialise ConversionResult → JSON-safe dict ──────────────────────

def _result_to_dict(r: ConversionResult) -> dict:
    return {
        "yaml_text":        r.yaml_text,
        "input_type":       r.input_type,
        "readiness_score":  r.readiness_score,
        "actionlint_ok":    r.actionlint_ok,
        "actionlint_output": r.actionlint_output,
        "secrets_checklist": r.secrets_checklist,
        "steps": [
            {
                "name":       s.name,
                "confidence": s.confidence.value,
                "comment":    s.comment,
                "original":   s.original,
            }
            for s in r.steps
        ],
        "plugins": [
            {
                "plugin_id":   p.plugin_id,
                "action":      p.action,
                "description": p.description,
                "flag":        p.flag,
                "suggestion":  p.suggestion,
            }
            for p in r.plugins
        ],
        "secrets": [
            {
                "original":    s.original,
                "secret_name": s.secret_name,
                "secret_type": s.secret_type,
                "location":    s.location,
                "description": s.description,
            }
            for s in r.secrets
        ],
        "readiness_items": [
            {
                "label":  i.label,
                "status": i.status,
                "reason": i.reason,
            }
            for i in r.readiness_items
        ],
        "raw_input": r.raw_input,
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/convert", methods=["POST"])
def api_convert():
    data = request.get_json(force=True, silent=True) or {}
    source = data.get("source", "").strip()
    filename = data.get("filename", "")

    if not source:
        return jsonify({"error": "No source provided"}), 400

    try:
        result = convert(source, filename)
        return jsonify(_result_to_dict(result))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500


@app.route("/api/open_pr", methods=["POST"])
def api_open_pr():
    data = request.get_json(force=True, silent=True) or {}
    required = ("repo", "yaml_text", "branch", "readiness_report", "secrets_checklist")
    for field in required:
        if not data.get(field):
            return jsonify({"error": f"Missing field: {field}"}), 400

    # Token comes only from env — never from request body
    gh_token = os.environ.get("GH_TOKEN", "")
    if not gh_token:
        return jsonify({"error": "GH_TOKEN environment variable not set."}), 400

    try:
        pr_result = open_pull_request(
            token=gh_token,
            repo=data["repo"],
            branch=data["branch"],
            yaml_text=data["yaml_text"],
            workflow_name=data.get("workflow_name", "converted-workflow"),
            readiness_report=data["readiness_report"],
            secrets_checklist=data["secrets_checklist"],
        )
        return jsonify({
            "pr_url":    pr_result.pr_url,
            "pr_number": pr_result.pr_number,
            "branch":    pr_result.branch,
        })
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500


@app.route("/api/samples")
def api_samples():
    """Return the three demo samples."""
    samples_dir = Path(__file__).parent / "samples"
    samples = {}
    for path in sorted(samples_dir.glob("*.xml")) + sorted(samples_dir.glob("*.groovy")):
        samples[path.name] = path.read_text(encoding="utf-8")
    return jsonify(samples)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    app.run(debug=False, host="127.0.0.1", port=port)
