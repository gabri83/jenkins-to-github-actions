"""
Jenkins plugin → GitHub Actions marketplace action mapping.

Each entry:
  "jenkins-plugin-id": {
      "action":      "owner/action@version" or None,
      "description": "What the action does",
      "inputs":      {param: gha_input},   # optional parameter translation hints
      "flag":        "matched" | "partial" | "no_match",
      "suggestion":  str  # only when flag != "matched"
  }
"""

PLUGIN_MAP: dict[str, dict] = {
    # ── SCM ──────────────────────────────────────────────────────────────────
    "git": {
        "action": "actions/checkout@v4",
        "description": "Checkout the repository",
        "inputs": {"branch": "ref"},
        "flag": "matched",
    },
    "github": {
        "action": "actions/checkout@v4",
        "description": "Checkout the repository (GitHub SCM plugin)",
        "flag": "matched",
    },
    "subversion": {
        "action": None,
        "description": "SVN checkout",
        "flag": "no_match",
        "suggestion": "Use `actions/checkout@v4` only if the repo is mirrored to Git, "
                      "otherwise use `svn checkout` in a `run:` step.",
    },
    "mercurial": {
        "action": None,
        "description": "Mercurial SCM",
        "flag": "no_match",
        "suggestion": "No direct GHA action exists. Use `run: hg clone ...` in a shell step.",
    },
    # ── Build tools ──────────────────────────────────────────────────────────
    "maven-plugin": {
        "action": "actions/setup-java@v4",
        "description": "Set up JDK for Maven builds",
        "flag": "matched",
    },
    "gradle": {
        "action": "gradle/actions/setup-gradle@v3",
        "description": "Set up Gradle and cache dependencies",
        "flag": "matched",
    },
    "ant": {
        "action": None,
        "description": "Apache Ant build",
        "flag": "partial",
        "suggestion": "Use `run: ant <target>` — Ant is pre-installed on ubuntu-latest. "
                      "No dedicated GHA action needed.",
    },
    "nodejs": {
        "action": "actions/setup-node@v4",
        "description": "Set up Node.js",
        "flag": "matched",
    },
    "python": {
        "action": "actions/setup-python@v5",
        "description": "Set up Python",
        "flag": "matched",
    },
    "golang": {
        "action": "actions/setup-go@v5",
        "description": "Set up Go",
        "flag": "matched",
    },
    "dotnet-sdk": {
        "action": "actions/setup-dotnet@v4",
        "description": "Set up .NET SDK",
        "flag": "matched",
    },
    "ruby": {
        "action": "ruby/setup-ruby@v1",
        "description": "Set up Ruby with bundler",
        "flag": "matched",
    },
    # ── Testing / Quality ─────────────────────────────────────────────────────
    "junit": {
        "action": "mikepenz/action-junit-report@v4",
        "description": "Publish JUnit test results",
        "flag": "matched",
    },
    "jacoco": {
        "action": "cicirello/jacoco-badge-generator@v2",
        "description": "Generate JaCoCo coverage badge",
        "flag": "partial",
        "suggestion": "Consider uploading the XML report to Codecov: `codecov/codecov-action@v4`.",
    },
    "cobertura": {
        "action": None,
        "description": "Cobertura coverage reporting",
        "flag": "partial",
        "suggestion": "Use `codecov/codecov-action@v4` or `orgoro/coverage@v3` to report coverage.",
    },
    "sonar": {
        "action": "sonarsource/sonarqube-scan-action@master",
        "description": "SonarQube / SonarCloud analysis",
        "flag": "matched",
    },
    "sonarqube": {
        "action": "sonarsource/sonarqube-scan-action@master",
        "description": "SonarQube analysis",
        "flag": "matched",
    },
    "checkstyle": {
        "action": None,
        "description": "Checkstyle lint",
        "flag": "partial",
        "suggestion": "Run `run: mvn checkstyle:check` or use `dbelyaev/action-checkstyle@v0.9.0`.",
    },
    "pmd": {
        "action": None,
        "description": "PMD static analysis",
        "flag": "partial",
        "suggestion": "Use `run: mvn pmd:check` or `github/codeql-action/analyze@v3` for broader SAST.",
    },
    "spotbugs": {
        "action": None,
        "description": "SpotBugs static analysis",
        "flag": "partial",
        "suggestion": "Use `run: mvn spotbugs:check`. No dedicated GHA action; "
                      "`github/codeql-action/analyze@v3` is a broader alternative.",
    },
    # ── Docker / Containers ───────────────────────────────────────────────────
    "docker-plugin": {
        "action": "docker/build-push-action@v5",
        "description": "Build and push Docker images",
        "flag": "matched",
    },
    "docker-build-step": {
        "action": "docker/build-push-action@v5",
        "description": "Build Docker image",
        "flag": "matched",
    },
    "docker-commons": {
        "action": "docker/login-action@v3",
        "description": "Docker registry login",
        "flag": "matched",
    },
    "kubernetes": {
        "action": "azure/setup-kubectl@v3",
        "description": "Set up kubectl for Kubernetes deployments",
        "flag": "matched",
    },
    "kubernetes-cd": {
        "action": "azure/k8s-deploy@v5",
        "description": "Deploy to Kubernetes",
        "flag": "matched",
    },
    # ── Notifications ─────────────────────────────────────────────────────────
    "slack": {
        "action": "slackapi/slack-github-action@v1",
        "description": "Send Slack notifications",
        "flag": "matched",
    },
    "email-ext": {
        "action": "dawidd6/action-send-mail@v3",
        "description": "Send email notifications",
        "flag": "matched",
    },
    "mailer": {
        "action": "dawidd6/action-send-mail@v3",
        "description": "Send email (Jenkins Mailer plugin)",
        "flag": "matched",
    },
    # ── Artifact / Storage ────────────────────────────────────────────────────
    "s3": {
        "action": "aws-actions/configure-aws-credentials@v4",
        "description": "Configure AWS credentials for S3 operations",
        "flag": "matched",
    },
    "artifact-manager-s3": {
        "action": "aws-actions/configure-aws-credentials@v4",
        "description": "Configure AWS credentials for S3 artifact storage",
        "flag": "matched",
    },
    "nexus-artifact-uploader": {
        "action": None,
        "description": "Upload artifacts to Nexus",
        "flag": "partial",
        "suggestion": "Use `run: curl -u user:${{ secrets.NEXUS_PASSWORD }} -T artifact.jar ...` "
                      "or the `sonatype-nexus-community/nexus-publisher-action` community action.",
    },
    "artifactory": {
        "action": "jfrog/setup-jfrog-cli@v4",
        "description": "JFrog Artifactory integration",
        "flag": "matched",
    },
    # ── Credentials / Security ────────────────────────────────────────────────
    "credentials": {
        "action": None,
        "description": "Jenkins credentials binding",
        "flag": "partial",
        "suggestion": "Replace with `${{ secrets.YOUR_SECRET }}` references in GitHub Actions.",
    },
    "credentials-binding": {
        "action": None,
        "description": "Bind credentials to environment variables",
        "flag": "partial",
        "suggestion": "Use GitHub Actions secrets: `env: MY_VAR: ${{ secrets.MY_SECRET }}`.",
    },
    "hashicorp-vault": {
        "action": "hashicorp/vault-action@v3",
        "description": "Retrieve secrets from HashiCorp Vault",
        "flag": "matched",
    },
    # ── Deployment ────────────────────────────────────────────────────────────
    "ssh-agent": {
        "action": "webfactory/ssh-agent@v0.9.0",
        "description": "Load SSH private key into ssh-agent",
        "flag": "matched",
    },
    "deploy-to-container": {
        "action": "appleboy/ssh-action@v1",
        "description": "SSH deploy to remote server",
        "flag": "matched",
    },
    "publish-over-ssh": {
        "action": "appleboy/scp-action@v0.1.7",
        "description": "Copy files over SSH",
        "flag": "matched",
    },
    "aws-credentials": {
        "action": "aws-actions/configure-aws-credentials@v4",
        "description": "Configure AWS credentials",
        "flag": "matched",
    },
    "azure-credentials": {
        "action": "azure/login@v2",
        "description": "Azure CLI login",
        "flag": "matched",
    },
    "google-oauth-credentials": {
        "action": "google-github-actions/auth@v2",
        "description": "Authenticate to Google Cloud",
        "flag": "matched",
    },
    # ── Pipeline / Flow ───────────────────────────────────────────────────────
    "workflow-cps": {
        "action": None,
        "description": "Declarative/scripted pipeline engine (Jenkinsfile)",
        "flag": "partial",
        "suggestion": "This is Jenkins' pipeline engine itself. Convert each stage/step to a GHA job/step.",
    },
    "pipeline-stage-view": {
        "action": None,
        "description": "Visual pipeline stage view",
        "flag": "no_match",
        "suggestion": "GitHub Actions provides a built-in job summary. No action needed.",
    },
    "build-timeout": {
        "action": None,
        "description": "Build timeout wrapper",
        "flag": "partial",
        "suggestion": "Use `timeout-minutes:` on a job or step in GitHub Actions.",
    },
    "timestamper": {
        "action": None,
        "description": "Add timestamps to build output",
        "flag": "no_match",
        "suggestion": "GitHub Actions logs are already timestamped. No action needed.",
    },
    "ws-cleanup": {
        "action": None,
        "description": "Clean workspace before/after build",
        "flag": "no_match",
        "suggestion": "GHA runners are ephemeral; workspaces are always clean. No action needed.",
    },
    "ansicolor": {
        "action": None,
        "description": "ANSI color in console output",
        "flag": "no_match",
        "suggestion": "GitHub Actions supports ANSI colors natively. No action needed.",
    },
    "parameterized-trigger": {
        "action": None,
        "description": "Trigger downstream jobs with parameters",
        "flag": "partial",
        "suggestion": "Use `workflow_dispatch` inputs or repository_dispatch events to trigger other workflows.",
    },
    "build-with-parameters": {
        "action": None,
        "description": "Parameterized build trigger",
        "flag": "partial",
        "suggestion": "Use `workflow_dispatch` with `inputs:` in GitHub Actions.",
    },
    "copyartifact": {
        "action": "actions/download-artifact@v4",
        "description": "Copy artifacts between jobs/workflows",
        "flag": "matched",
    },
    "artifact-uploader": {
        "action": "actions/upload-artifact@v4",
        "description": "Upload build artifacts",
        "flag": "matched",
    },
}


def lookup_plugin(plugin_id: str) -> dict:
    """
    Return the mapping entry for a plugin, or a 'no_match' stub if unknown.
    Normalises the plugin id (lowercase, strip whitespace).
    """
    key = plugin_id.lower().strip()
    if key in PLUGIN_MAP:
        return dict(PLUGIN_MAP[key], plugin_id=key)

    # Fuzzy: try prefix match
    for k, v in PLUGIN_MAP.items():
        if k.startswith(key) or key.startswith(k):
            return dict(v, plugin_id=k, _fuzzy=True)

    return {
        "plugin_id": key,
        "action": None,
        "description": f"Unknown plugin: {key}",
        "flag": "no_match",
        "suggestion": f"No GitHub Actions equivalent found for `{key}`. "
                      "Search the GitHub Marketplace at https://github.com/marketplace?type=actions "
                      "or implement as a shell step.",
    }


def detect_plugins_from_xml(xml_root) -> list[str]:
    """Extract plugin IDs from a parsed config.xml ElementTree root."""
    plugins: list[str] = []

    # <plugin name="git" version="…">
    for elem in xml_root.iter():
        name = elem.get("plugin")
        if name:
            # strip version: "git@4.11.0" → "git"
            plugin_id = name.split("@")[0].strip()
            if plugin_id and plugin_id not in plugins:
                plugins.append(plugin_id)

    # Also infer from tag names (e.g. <hudson.plugins.git.GitSCM>)
    TAG_HINTS = {
        "hudson.plugins.git": "git",
        "hudson.tasks.Maven": "maven-plugin",
        "hudson.plugins.gradle": "gradle",
        "hudson.plugins.sonar": "sonar",
        "hudson.plugins.jacoco": "jacoco",
        "hudson.plugins.slack": "slack",
        "hudson.tasks.Mailer": "mailer",
        "hudson.plugins.ws_cleanup": "ws-cleanup",
        "hudson.plugins.timestamper": "timestamper",
        "hudson.plugins.ansicolor": "ansicolor",
        "org.jenkinsci.plugins.docker": "docker-plugin",
    }
    for elem in xml_root.iter():
        for tag_prefix, pid in TAG_HINTS.items():
            if elem.tag.startswith(tag_prefix) and pid not in plugins:
                plugins.append(pid)

    return plugins


def detect_plugins_from_groovy(groovy_text: str) -> list[str]:
    """
    Heuristic: scan Groovy/Jenkinsfile text for plugin-related keywords
    and return inferred plugin IDs.
    """
    import re

    GROOVY_HINTS: list[tuple[str, str]] = [
        (r"\bgit\b", "git"),
        (r"\bsvn\b", "subversion"),
        (r"\bmvn\b|\.withMaven\b|maven", "maven-plugin"),
        (r"\bgradle\b", "gradle"),
        (r"\bnpm\b|\bnpx\b|nodejs", "nodejs"),
        (r"\bpython\b|\.withPythonEnv\b", "python"),
        (r"\bdocker\.build\b|dockerImage|docker\.withRegistry", "docker-plugin"),
        (r"\bsonar\b|sonarqube", "sonar"),
        (r"\bjunit\b", "junit"),
        (r"\bjacoco\b", "jacoco"),
        (r"\bslackSend\b|slackUploadFile\b", "slack"),
        (r"\bmail\b\s*\(|emailext", "email-ext"),
        (r"\bwithCredentials\b|credentials\s*\(", "credentials-binding"),
        (r"\bsshagent\b|sshAgent", "ssh-agent"),
        (r"\bansible\b", "ansible"),
        (r"\bkubectl\b|kubernetes\b", "kubernetes"),
        (r"\bawsIdentity\b|withAWS\b", "aws-credentials"),
        (r"\bvault\b", "hashicorp-vault"),
        (r"\bartifactory\b|Artifactory", "artifactory"),
        (r"\bcopyArtifacts\b", "copyartifact"),
        (r"\barchiveArtifacts\b", "artifact-uploader"),
        (r"\btimeout\s*\(", "build-timeout"),
        (r"\bcleanWs\b", "ws-cleanup"),
        (r"\bansiColor\b", "ansicolor"),
        (r"\btimestamps\s*\(", "timestamper"),
        (r"\bbuild\s*\(.*job\s*:", "parameterized-trigger"),
    ]

    found: list[str] = []
    for pattern, pid in GROOVY_HINTS:
        if re.search(pattern, groovy_text, re.IGNORECASE) and pid not in found:
            found.append(pid)

    return found
