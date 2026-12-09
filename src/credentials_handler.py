"""
Finds every credential/secret reference in a Jenkins config (XML or Groovy)
and rewrites it as a GitHub Actions ${{ secrets.NAME }} reference.

Returns:
  - rewritten text
  - list of SecretRef(original, secret_name, type, location)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class SecretRef:
    original: str          # the raw Jenkins reference found in source
    secret_name: str       # suggested GitHub secret name (UPPER_SNAKE)
    secret_type: str       # "username_password" | "string" | "file" | "ssh_key" | "unknown"
    location: str          # "withCredentials" | "environment" | "credentials()" | "xml_binding"
    description: str = ""  # human-readable note

    def checklist_line(self) -> str:
        return (
            f"- [ ] **{self.secret_name}** ({self.secret_type}): "
            f"originally `{self.original}` in `{self.location}`. {self.description}"
        )


# ── helpers ───────────────────────────────────────────────────────────────────

def _to_secret_name(raw: str) -> str:
    """Convert any credential id to UPPER_SNAKE_CASE."""
    # strip common wrappers like ${...}, $(...), etc.
    raw = re.sub(r"[\$\{\}\(\)]", "", raw)
    raw = re.sub(r"[^A-Za-z0-9]+", "_", raw)
    return raw.upper().strip("_") or "SECRET"


# ── XML-based detection ───────────────────────────────────────────────────────

def extract_secrets_from_xml(xml_root) -> list[SecretRef]:
    """Walk a parsed config.xml and return all credential references."""
    refs: list[SecretRef] = []

    # <credentialsId>my-cred-id</credentialsId> pattern
    for elem in xml_root.iter("credentialsId"):
        if elem.text:
            cred_id = elem.text.strip()
            refs.append(SecretRef(
                original=cred_id,
                secret_name=_to_secret_name(cred_id),
                secret_type="unknown",
                location="xml_binding",
                description="Credential bound via XML credentialsId element.",
            ))

    # hudson.plugins.git.UserRemoteConfig → credentialsId
    for elem in xml_root.iter():
        if elem.tag.endswith("credentialId") and elem.text:
            cred_id = elem.text.strip()
            refs.append(SecretRef(
                original=cred_id,
                secret_name=_to_secret_name(cred_id),
                secret_type="unknown",
                location="xml_binding",
                description="Git SCM credential reference.",
            ))

    # <environment> blocks with ${credentials(...)}
    for elem in xml_root.iter("environment"):
        if elem.text:
            for m in re.finditer(r"\$\{credentials\((['\"]?)([^'\")\s]+)\1\)\}", elem.text):
                cred_id = m.group(2)
                refs.append(SecretRef(
                    original=m.group(0),
                    secret_name=_to_secret_name(cred_id),
                    secret_type="string",
                    location="environment",
                    description="Credential injected via environment block.",
                ))

    # dedup by original
    seen: set[str] = set()
    deduped: list[SecretRef] = []
    for r in refs:
        if r.original not in seen:
            seen.add(r.original)
            deduped.append(r)
    return deduped


# ── Groovy-based detection ────────────────────────────────────────────────────

# Patterns for Groovy Jenkinsfile credential references
_GROOVY_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    # usernamePassword(credentialsId: 'my-id', usernameVariable: 'U', passwordVariable: 'P')
    (
        re.compile(
            r"usernamePassword\s*\(\s*credentialsId\s*:\s*['\"]([^'\"]+)['\"]"
            r".*?usernameVariable\s*:\s*['\"]([^'\"]+)['\"]"
            r".*?passwordVariable\s*:\s*['\"]([^'\"]+)['\"]",
            re.DOTALL,
        ),
        "username_password",
        "withCredentials",
    ),
    # string(credentialsId: 'my-id', variable: 'MY_VAR')
    (
        re.compile(r"string\s*\(\s*credentialsId\s*:\s*['\"]([^'\"]+)['\"].*?variable\s*:\s*['\"]([^'\"]+)['\"]", re.DOTALL),
        "string",
        "withCredentials",
    ),
    # sshUserPrivateKey(credentialsId: 'my-id', keyFileVariable: 'KEY')
    (
        re.compile(r"sshUserPrivateKey\s*\(\s*credentialsId\s*:\s*['\"]([^'\"]+)['\"].*?keyFileVariable\s*:\s*['\"]([^'\"]+)['\"]", re.DOTALL),
        "ssh_key",
        "withCredentials",
    ),
    # file(credentialsId: 'my-id', variable: 'MY_FILE')
    (
        re.compile(r"\bfile\s*\(\s*credentialsId\s*:\s*['\"]([^'\"]+)['\"].*?variable\s*:\s*['\"]([^'\"]+)['\"]", re.DOTALL),
        "file",
        "withCredentials",
    ),
    # credentials('my-id') in environment block
    (
        re.compile(r"credentials\s*\(\s*['\"]([^'\"]+)['\"]\s*\)"),
        "string",
        "credentials()",
    ),
    # withCredentials([...]) bare credentialsId
    (
        re.compile(r"credentialsId\s*:\s*['\"]([^'\"]+)['\"]"),
        "unknown",
        "withCredentials",
    ),
]


def extract_secrets_from_groovy(groovy_text: str) -> list[SecretRef]:
    """Parse a Jenkinsfile (Groovy) and return all credential references."""
    refs: list[SecretRef] = []
    seen_ids: set[str] = set()

    for pattern, secret_type, location in _GROOVY_PATTERNS:
        for m in pattern.finditer(groovy_text):
            cred_id = m.group(1)
            if cred_id in seen_ids:
                continue
            seen_ids.add(cred_id)

            # Try to pick up variable name for description
            var_name = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
            desc = f"Bound to `{var_name}`." if var_name else ""

            refs.append(SecretRef(
                original=cred_id,
                secret_name=_to_secret_name(cred_id),
                secret_type=secret_type,
                location=location,
                description=desc,
            ))

    return refs


# ── Text rewriting ────────────────────────────────────────────────────────────

def rewrite_credentials_in_yaml(yaml_text: str, secrets: list[SecretRef]) -> str:
    """
    Replace all bare credential id references in generated YAML with
    ${{ secrets.SECRET_NAME }}.  Operates on the string level so it
    works both on XML-sourced and Groovy-sourced output.
    """
    result = yaml_text
    for ref in secrets:
        replacement = f"${{{{ secrets.{ref.secret_name} }}}}"
        # 1. ${CRED_ID} and $CRED_ID style
        result = re.sub(
            r"\$\{?" + re.escape(ref.original) + r"\}?",
            replacement,
            result,
        )
        # 2. Double-quoted: "cred-id"
        result = result.replace(
            f'"{ref.original}"',
            f'"{replacement}"',
        )
        # 3. Single-quoted: 'cred-id'
        result = result.replace(
            f"'{ref.original}'",
            f"'{replacement}'",
        )
        # 4. Bare YAML value on its own line, e.g. "  value: cred-id"
        # Match only when the credential id appears as a whole value token
        result = re.sub(
            r"(:\s+)" + re.escape(ref.original) + r"(\s*(?:#.*)?$)",
            r"\g<1>" + replacement + r"\2",
            result,
            flags=re.MULTILINE,
        )
    return result


def build_secrets_checklist(secrets: list[SecretRef]) -> str:
    """Return a markdown checklist of secrets the user must create in GitHub."""
    if not secrets:
        return "_No secrets detected._"
    lines = ["### Secrets checklist\n",
             "Create these secrets in your repository at **Settings → Secrets and variables → Actions**:\n"]
    for ref in secrets:
        lines.append(ref.checklist_line())
    return "\n".join(lines)
