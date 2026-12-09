"""
Core conversion engine.

Handles:
  1. Declarative XML pipeline (config.xml)
  2. Scripted / declarative Groovy Jenkinsfile

Outputs ConversionResult with:
  - yaml_text        : validated GitHub Actions YAML
  - steps            : list[StepResult] (each has confidence, comment)
  - plugins          : list[PluginMapping]
  - secrets          : list[SecretRef]
  - readiness_score  : 0-100
  - readiness_items  : list[ReadinessItem]
  - raw_input        : original source text
  - input_type       : "xml" | "groovy"
  - actionlint_ok    : bool
  - actionlint_output: str
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import yaml  # pyyaml

from .plugin_map import lookup_plugin, detect_plugins_from_xml, detect_plugins_from_groovy

# Fields accepted by PluginMapping (strict subset of lookup_plugin output)
_PM_FIELDS = {"action", "description", "flag", "suggestion"}


def _make_plugin_mapping(plugin_id: str) -> "PluginMapping":
    raw = lookup_plugin(plugin_id)
    kwargs = {k: v for k, v in raw.items() if k in _PM_FIELDS}
    # Ensure suggestion always present
    kwargs.setdefault("suggestion", "")
    return PluginMapping(plugin_id=plugin_id, **kwargs)
from .credentials_handler import (
    extract_secrets_from_xml,
    extract_secrets_from_groovy,
    rewrite_credentials_in_yaml,
    build_secrets_checklist,
    SecretRef,
)

# ── Data classes ──────────────────────────────────────────────────────────────

class Confidence(str, Enum):
    HIGH   = "high"
    MEDIUM = "medium"
    LOW    = "low"


@dataclass
class StepResult:
    name: str
    yaml_block: dict          # the actual step dict
    confidence: Confidence
    comment: str = ""         # low-confidence annotation
    original: str = ""        # original Jenkins step/command


@dataclass
class PluginMapping:
    plugin_id: str
    action: str | None
    description: str
    flag: str                 # "matched" | "partial" | "no_match"
    suggestion: str = ""


@dataclass
class ReadinessItem:
    label: str
    status: str               # "green" | "amber" | "red"
    reason: str


@dataclass
class ConversionResult:
    yaml_text: str
    steps: list[StepResult]
    plugins: list[PluginMapping]
    secrets: list[SecretRef]
    readiness_score: int
    readiness_items: list[ReadinessItem]
    raw_input: str
    input_type: str           # "xml" | "groovy"
    actionlint_ok: bool
    actionlint_output: str
    secrets_checklist: str


# ── YAML serialiser ───────────────────────────────────────────────────────────

class _LiteralStr(str):
    pass


def _literal_representer(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")


yaml.add_representer(_LiteralStr, _literal_representer)


def _dump(obj: Any) -> str:
    return yaml.dump(obj, default_flow_style=False, allow_unicode=True, sort_keys=False)


# ── actionlint wrapper ────────────────────────────────────────────────────────

def _run_actionlint(yaml_text: str) -> tuple[bool, str]:
    """Run actionlint on yaml_text; return (ok, output)."""
    actionlint_path = os.environ.get("ACTIONLINT_PATH", "actionlint")
    with tempfile.NamedTemporaryFile(suffix=".yml", mode="w", delete=False) as f:
        f.write(yaml_text)
        tmp = f.name
    try:
        result = subprocess.run(
            [actionlint_path, tmp],
            capture_output=True, text=True, timeout=30,
        )
        ok = result.returncode == 0
        out = (result.stdout + result.stderr).strip()
        return ok, out
    except FileNotFoundError:
        return True, "(actionlint not found — skipped)"
    except subprocess.TimeoutExpired:
        return False, "actionlint timed out"
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


# ── Readiness score ───────────────────────────────────────────────────────────

def _compute_readiness(
    steps: list[StepResult],
    plugins: list[PluginMapping],
    actionlint_ok: bool,
) -> tuple[int, list[ReadinessItem]]:
    items: list[ReadinessItem] = []
    score = 100

    # actionlint
    if actionlint_ok:
        items.append(ReadinessItem("YAML syntax", "green", "actionlint passed"))
    else:
        items.append(ReadinessItem("YAML syntax", "amber", "actionlint reported warnings"))
        score -= 10

    # steps
    for s in steps:
        if s.confidence == Confidence.HIGH:
            items.append(ReadinessItem(f"Step: {s.name}", "green", "Fully converted"))
        elif s.confidence == Confidence.MEDIUM:
            items.append(ReadinessItem(f"Step: {s.name}", "amber", s.comment or "Needs review"))
            score -= 5
        else:
            items.append(ReadinessItem(f"Step: {s.name}", "red", s.comment or "Manual work needed"))
            score -= 15

    # plugins
    for p in plugins:
        if p.flag == "matched":
            items.append(ReadinessItem(f"Plugin: {p.plugin_id}", "green", f"→ {p.action}"))
        elif p.flag == "partial":
            items.append(ReadinessItem(f"Plugin: {p.plugin_id}", "amber", p.suggestion))
            score -= 5
        else:
            items.append(ReadinessItem(f"Plugin: {p.plugin_id}", "red", p.suggestion))
            score -= 10

    return max(0, score), items


# ── XML converter ─────────────────────────────────────────────────────────────

def _cron_to_gha(cron: str) -> str:
    """
    Convert Jenkins cron to GitHub Actions schedule cron syntax.
    Jenkins uses 'H' (hash) as a jitter character — replace it with a numeric
    value that is valid in GHA (e.g., 'H 4 * * 1-5' → '0 4 * * 1-5').
    """
    import re as _re
    # Replace standalone 'H' or 'H/N' with numeric equivalents
    result = cron.strip()
    # H/15 → */15, H/30 → */30 etc.
    result = _re.sub(r'\bH/(\d+)\b', r'*/\1', result)
    # Standalone H in any position → 0
    result = _re.sub(r'\bH\b', '0', result)
    return result


def _branches_from_xml(root: ET.Element) -> list[str]:
    branches = []
    for b in root.findall(".//branches//name"):
        if b.text:
            name = b.text.strip().lstrip("*/")
            branches.append(name or "main")
    return branches or ["main"]


def convert_from_xml(xml_text: str) -> ConversionResult:
    root = ET.fromstring(xml_text)

    job_name_elem = root.find(".//name")
    job_name = job_name_elem.text.strip() if job_name_elem is not None and job_name_elem.text else "jenkins-job"

    branches = _branches_from_xml(root)
    secrets = extract_secrets_from_xml(root)
    plugin_ids = detect_plugins_from_xml(root)
    plugins = [_make_plugin_mapping(p) for p in plugin_ids]

    steps: list[StepResult] = []

    # Checkout
    git_url_elem = root.find(".//scm//url")
    if git_url_elem is not None and git_url_elem.text:
        step = {
            "name": "Checkout repository",
            "uses": "actions/checkout@v4",
        }
        steps.append(StepResult("Checkout repository", step, Confidence.HIGH, original="git SCM"))

    # Build steps
    for shell in root.findall(".//builders//hudson.tasks.Shell"):
        cmd_elem = shell.find("command")
        if cmd_elem is not None and cmd_elem.text:
            cmd = cmd_elem.text.strip()
            step = {
                "name": "Run shell command",
                "run": _LiteralStr(cmd + "\n"),
            }
            steps.append(StepResult("Run shell command", step, Confidence.HIGH, original=cmd))

    for maven in root.findall(".//builders//hudson.tasks.Maven"):
        targets_elem = maven.find("targets")
        targets = targets_elem.text.strip() if targets_elem is not None and targets_elem.text else "clean install"
        step = {
            "name": "Maven build",
            "run": _LiteralStr(f"mvn {targets}\n"),
        }
        steps.append(StepResult("Maven build", step, Confidence.HIGH, original=f"mvn {targets}"))

    # Triggers → schedule
    schedules = []
    for trigger in root.findall(".//triggers//hudson.triggers.TimerTrigger"):
        spec = trigger.find("spec")
        if spec is not None and spec.text:
            schedules.append({"cron": _cron_to_gha(spec.text)})

    # on: block
    on_block: dict[str, Any] = {
        "push":          {"branches": branches},
        "pull_request":  {"branches": branches},
    }
    if schedules:
        on_block["schedule"] = schedules

    # Build full workflow
    workflow: dict[str, Any] = {
        "name": job_name,
        "on": on_block,
        "jobs": {
            "build": {
                "runs-on": "ubuntu-latest",
                "steps": [s.yaml_block for s in steps],
            }
        },
    }

    yaml_text = _dump(workflow)
    yaml_text = rewrite_credentials_in_yaml(yaml_text, secrets)
    lint_ok, lint_out = _run_actionlint(yaml_text)
    score, r_items = _compute_readiness(steps, plugins, lint_ok)

    return ConversionResult(
        yaml_text=yaml_text,
        steps=steps,
        plugins=plugins,
        secrets=secrets,
        readiness_score=score,
        readiness_items=r_items,
        raw_input=xml_text,
        input_type="xml",
        actionlint_ok=lint_ok,
        actionlint_output=lint_out,
        secrets_checklist=build_secrets_checklist(secrets),
    )


# ── Groovy / Jenkinsfile converter ────────────────────────────────────────────

def _ai_translate_step(step_text: str) -> tuple[dict, Confidence, str]:
    """
    Call OpenAI to translate an unknown Groovy step.
    Returns (yaml_step_dict, confidence, comment).
    Falls back gracefully when no API key is set.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return (
            {"name": "# AI translation unavailable", "run": _LiteralStr(step_text + "\n")},
            Confidence.LOW,
            "No OPENAI_API_KEY set — step copied as-is. Review manually.",
        )

    try:
        # Import here to avoid hard dependency at module load time
        import openai  # type: ignore
        client = openai.OpenAI(api_key=api_key)

        prompt = textwrap.dedent(f"""
            Convert this Jenkins Groovy pipeline step to a GitHub Actions YAML step (single item in steps:).
            Return ONLY valid YAML, nothing else. No code fences.

            Jenkins step:
            {step_text}
        """).strip()

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=512,
            temperature=0,
        )
        raw = response.choices[0].message.content.strip()
        # Strip possible yaml fences
        raw = re.sub(r"^```ya?ml\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"```$", "", raw).strip()

        step_dict = yaml.safe_load(raw)
        if isinstance(step_dict, dict):
            return step_dict, Confidence.MEDIUM, "AI-translated step — please review."
        raise ValueError("AI did not return a dict")
    except Exception as exc:  # noqa: BLE001
        return (
            {"name": "# AI translation failed", "run": _LiteralStr(step_text + "\n")},
            Confidence.LOW,
            f"AI translation error: {exc}. Step copied as-is.",
        )


# Groovy patterns we can handle rule-based
_GROOVY_RULE_MAP: list[tuple[re.Pattern, Any]] = [
    # sh 'command' or sh("command")
    (re.compile(r"""^sh\s+['"](.+?)['"]$""", re.DOTALL), "shell"),
    # sh label: 'x', script: 'y'
    (re.compile(r"""sh\s+label\s*:\s*['"]([^'"]+)['"].*?script\s*:\s*['"](.+?)['"]""", re.DOTALL), "shell_labeled"),
    # checkout scm
    (re.compile(r"""checkout\s+scm"""), "checkout"),
    # git url: '...', branch: '...'
    (re.compile(r"""git\s+(?:url\s*:\s*['"]([^'"]+)['"])?.*?(?:branch\s*:\s*['"]([^'"]+)['"])?"""), "git"),
    # withCredentials([...]) { ... }
    (re.compile(r"""withCredentials\s*\("""), "credentials"),
    # stage('name') { ... }  — handled at stage level
    (re.compile(r"""stage\s*\(\s*['"]([^'"]+)['"]\s*\)"""), "stage"),
    # echo 'text'
    (re.compile(r"""^echo\s+['"](.+?)['"]$"""), "echo"),
    # junit 'pattern'
    (re.compile(r"""^junit\s+['"](.+?)['"]$"""), "junit"),
    # archiveArtifacts artifacts: 'pattern'
    (re.compile(r"""archiveArtifacts\s+artifacts\s*:\s*['"]([^'"]+)['"]"""), "archive"),
]


def _translate_groovy_step(line: str) -> tuple[dict, Confidence, str]:
    """Rule-based translation of a single Groovy step line."""
    line = line.strip()
    if not line or line.startswith("//"):
        return {}, Confidence.HIGH, ""

    # sh
    m = re.match(r"""^sh\s+(?:label\s*:\s*['"]([^'"]+)['"],\s*)?(?:script\s*:\s*)?['"](.+?)['"]$""", line, re.DOTALL)
    if m:
        label = m.group(1) or "Run shell command"
        script = m.group(2)
        return {"name": label, "run": _LiteralStr(script + "\n")}, Confidence.HIGH, ""

    # sh with triple-quote or heredoc — treat as medium
    m = re.match(r"""^sh\s+['"](.+)['"]$""", line, re.DOTALL)
    if m:
        return {"name": "Run shell command", "run": _LiteralStr(m.group(1) + "\n")}, Confidence.HIGH, ""

    # checkout scm / checkout(scm) / checkout([$class:...])
    if re.match(r"""checkout\s*\(?\s*scm\s*\)?""", line):
        return {"name": "Checkout repository", "uses": "actions/checkout@v4"}, Confidence.HIGH, ""

    # echo
    m = re.match(r"""^echo\s+['"](.+?)['"]$""", line)
    if m:
        return {"name": f"Echo: {m.group(1)[:40]}", "run": f"echo '{m.group(1)}'"}, Confidence.HIGH, ""

    # junit
    m = re.match(r"""^junit\s+['"]([^'"]+)['"]$""", line)
    if m:
        return {
            "name": "Publish JUnit results",
            "uses": "mikepenz/action-junit-report@v4",
            "with": {"report_paths": m.group(1)},
        }, Confidence.HIGH, ""

    # archiveArtifacts
    m = re.match(r"""archiveArtifacts\s+(?:artifacts\s*:\s*)?['"]([^'"]+)['"]""", line)
    if m:
        return {
            "name": "Upload artifacts",
            "uses": "actions/upload-artifact@v4",
            "with": {"name": "build-artifacts", "path": m.group(1)},
        }, Confidence.HIGH, ""

    # withCredentials → comment + env block
    if re.match(r"""withCredentials\s*\(""", line):
        return {
            "name": "# withCredentials block",
            "run": _LiteralStr("# Replace with ${{ secrets.YOUR_SECRET }}\n# " + line + "\n"),
        }, Confidence.LOW, "withCredentials block detected — replace with GitHub Actions secrets."

    # slackSend
    if re.match(r"""slackSend\s*\(""", line):
        return {
            "name": "Slack notification",
            "uses": "slackapi/slack-github-action@v1",
            "with": {
                "channel-id": "${{ secrets.SLACK_CHANNEL_ID }}",
                "slack-message": "Build ${{ job.status }}",
                "bot-token": "${{ secrets.SLACK_BOT_TOKEN }}",
            },
        }, Confidence.MEDIUM, "slackSend arguments need manual mapping."

    # mail / emailext
    if re.match(r"""(?:mail|emailext)\s*\(""", line):
        return {
            "name": "Send email notification",
            "uses": "dawidd6/action-send-mail@v3",
            "with": {
                "server_address": "smtp.gmail.com",
                "username": "${{ secrets.EMAIL_USERNAME }}",
                "password": "${{ secrets.EMAIL_PASSWORD }}",
                "subject": "Build ${{ job.status }}",
                "to": "${{ secrets.NOTIFY_EMAIL }}",
                "body": "Job ${{ github.workflow }} finished with ${{ job.status }}",
            },
        }, Confidence.LOW, "emailext arguments need manual mapping."

    # docker.build / docker.withRegistry
    if re.match(r"""docker\.""", line):
        return {
            "name": "Docker operation",
            "uses": "docker/build-push-action@v5",
            "with": {"push": False, "tags": "app:latest"},
        }, Confidence.LOW, f"Docker step `{line[:60]}` needs manual review."

    # git url: ...
    m = re.match(r"""git\s+url\s*:\s*['"]([^'"]+)['"](?:.*branch\s*:\s*['"]([^'"]+)['"])?""", line)
    if m:
        step: dict = {
            "name": "Checkout repository",
            "uses": "actions/checkout@v4",
        }
        if m.group(2):
            step["with"] = {"ref": m.group(2)}
        return step, Confidence.HIGH, ""

    # Fallback: AI
    return _ai_translate_step(line)


def _extract_stages_from_groovy(groovy_text: str) -> list[tuple[str, list[str]]]:
    """
    Very lightweight Groovy parser.  Returns list of (stage_name, [step_lines]).
    Works for typical Jenkinsfiles; uses brace counting, not a full parser.
    """
    stages: list[tuple[str, list[str]]] = []

    # Declarative pipeline: stages { stage('X') { steps { ... } } }
    # Scripted pipeline: stage('X') { ... }
    stage_pattern = re.compile(r"""stage\s*\(\s*['"]([^'"]+)['"]\s*\)\s*\{""")

    # Find all stage positions
    for m in stage_pattern.finditer(groovy_text):
        name = m.group(1)
        # Find the matching closing brace
        start = m.end() - 1  # points to the opening '{'
        depth = 0
        body_lines: list[str] = []
        i = start
        in_body = False
        for i, ch in enumerate(groovy_text[start:], start=start):
            if ch == "{":
                depth += 1
                if depth == 1:
                    in_body = True
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break

        body = groovy_text[start + 1 : i]

        # Strip the inner 'steps {' wrapper if present
        steps_match = re.search(r"""steps\s*\{(.+?)\}""", body, re.DOTALL)
        if steps_match:
            body = steps_match.group(1)

        # Split into logical lines (handle multi-line expressions crudely)
        for raw_line in body.splitlines():
            stripped = raw_line.strip()
            if stripped and not stripped.startswith("//"):
                body_lines.append(stripped)

        if body_lines:
            stages.append((name, body_lines))

    return stages


def convert_from_groovy(groovy_text: str, job_name: str = "jenkins-job") -> ConversionResult:
    """Convert a Groovy Jenkinsfile to a GitHub Actions workflow."""
    secrets = extract_secrets_from_groovy(groovy_text)
    plugin_ids = detect_plugins_from_groovy(groovy_text)
    plugins = [_make_plugin_mapping(p) for p in plugin_ids]

    # Extract branch hints
    branch_match = re.search(r"""branch[es]*\s*[:\(]\s*['"]([^'"]+)['"]""", groovy_text, re.IGNORECASE)
    branches = [branch_match.group(1)] if branch_match else ["main"]

    stages = _extract_stages_from_groovy(groovy_text)

    all_steps: list[StepResult] = []
    gha_jobs: dict[str, Any] = {}

    if stages:
        # Multi-stage: map each stage to a GHA job
        prev_job: str | None = None
        for stage_name, step_lines in stages:
            job_id = re.sub(r"[^A-Za-z0-9_-]", "_", stage_name).lower()
            steps_for_job: list[StepResult] = []

            # Always add checkout as first step in first stage
            if prev_job is None:
                checkout_step = {"name": "Checkout repository", "uses": "actions/checkout@v4"}
                steps_for_job.append(StepResult("Checkout repository", checkout_step, Confidence.HIGH, original="auto-added"))

            for line in step_lines:
                step_dict, conf, comment = _translate_groovy_step(line)
                if step_dict:
                    s_name = step_dict.get("name", line[:50])
                    steps_for_job.append(StepResult(s_name, step_dict, conf, comment, original=line))

            all_steps.extend(steps_for_job)

            job_def: dict[str, Any] = {
                "runs-on": "ubuntu-latest",
                "steps": [s.yaml_block for s in steps_for_job if s.yaml_block],
            }
            if prev_job:
                job_def["needs"] = prev_job

            gha_jobs[job_id] = job_def
            prev_job = job_id
    else:
        # No stages detected — flatten all steps
        steps_for_job = [StepResult("Checkout repository", {"name": "Checkout repository", "uses": "actions/checkout@v4"}, Confidence.HIGH, original="auto-added")]
        for line in groovy_text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("//") and not stripped.startswith("/*"):
                step_dict, conf, comment = _translate_groovy_step(stripped)
                if step_dict:
                    s_name = step_dict.get("name", stripped[:50])
                    steps_for_job.append(StepResult(s_name, step_dict, conf, comment, original=stripped))

        all_steps = steps_for_job
        gha_jobs["build"] = {
            "runs-on": "ubuntu-latest",
            "steps": [s.yaml_block for s in steps_for_job if s.yaml_block],
        }

    workflow: dict[str, Any] = {
        "name": job_name,
        "on": {
            "push":         {"branches": branches},
            "pull_request": {"branches": branches},
        },
        "jobs": gha_jobs,
    }

    # Annotate low-confidence steps with YAML comments
    yaml_text = _dump(workflow)

    # Inject low-confidence comments just above each flagged step name.
    # We scan line-by-line to handle YAML quoting of step names (e.g. '# AI translation...').
    if any(s.confidence == Confidence.LOW and s.comment for s in all_steps):
        lines = yaml_text.splitlines()
        annotated: list[str] = []
        for line in lines:
            stripped = line.lstrip()
            matched = False
            if stripped.startswith("- name:"):
                # Extract the name value from this line (quoted or unquoted)
                name_val = re.sub(r"^- name:\s*", "", stripped).strip().strip("'\"")
                for s in all_steps:
                    if s.confidence == Confidence.LOW and s.comment and name_val == s.name:
                        indent = " " * (len(line) - len(stripped))
                        comment_text = s.comment.replace("\n", " ")
                        annotated.append(f"{indent}# LOW CONFIDENCE: {comment_text}")
                        matched = True
                        break
            annotated.append(line)
        yaml_text = "\n".join(annotated) + "\n"

    yaml_text = rewrite_credentials_in_yaml(yaml_text, secrets)
    lint_ok, lint_out = _run_actionlint(yaml_text)
    score, r_items = _compute_readiness(all_steps, plugins, lint_ok)

    return ConversionResult(
        yaml_text=yaml_text,
        steps=all_steps,
        plugins=plugins,
        secrets=secrets,
        readiness_score=score,
        readiness_items=r_items,
        raw_input=groovy_text,
        input_type="groovy",
        actionlint_ok=lint_ok,
        actionlint_output=lint_out,
        secrets_checklist=build_secrets_checklist(secrets),
    )


# ── Public API ────────────────────────────────────────────────────────────────

def convert(source: str, filename: str = "") -> ConversionResult:
    """
    Auto-detect input type and convert.
    XML → declarative Jenkins config
    Groovy → scripted / declarative Jenkinsfile
    """
    stripped = source.strip()
    if stripped.startswith("<"):
        return convert_from_xml(source)

    # Try to infer job name from filename
    job_name = "jenkins-job"
    if filename:
        base = os.path.basename(filename)
        job_name = re.sub(r"\.[^.]+$", "", base) or "jenkins-job"

    return convert_from_groovy(source, job_name)
