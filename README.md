# Jenkins → GitHub Actions Converter

A web app that converts Jenkins job configurations (`config.xml`) and Groovy Jenkinsfiles into GitHub Actions workflow YAML — with plugin mapping, secrets detection, a migration readiness score, and one-click PR creation.

![screenshot](static/screenshot.png)

## Features

### 1. Scripted pipeline support
Accepts both declarative XML (`config.xml`) and scripted/declarative Groovy Jenkinsfiles. A rule-based converter handles common patterns (stages, `sh`, `checkout`, `junit`, `archiveArtifacts`, `slackSend`, …). Anything it can't map falls back to AI translation via OpenAI when `OPENAI_API_KEY` is set. Every generated step carries a confidence score (`high`, `medium`, `low`), and low-confidence steps get a `# LOW CONFIDENCE: …` comment in the YAML.

### 2. Plugin mapping
Detects every Jenkins plugin the job uses — from `plugin="…"` XML attributes, tag-name hints, and Groovy keyword heuristics. Maps each one to a [GitHub Marketplace](https://github.com/marketplace?type=actions) action where one exists. Unmapped plugins are flagged with the closest alternative or a suggested shell-step workaround.

### 3. Secrets and credentials
Finds every credential reference (`withCredentials`, `credentials()`, environment blocks, XML `credentialsId`). Rewrites each one as `${{ secrets.NAME }}` in the generated YAML. Produces a checklist of secrets to create in GitHub (**Settings → Secrets and variables → Actions**). Secret values are never printed or logged.

### 4. Migration readiness report
A score out of 100 with a colour-coded table: **green** (converted), **amber** (needs review), **red** (manual work needed), plus an `actionlint` pass/fail badge on the generated YAML.

### 5. Side-by-side view
Original Jenkins source and generated workflow shown next to each other. Steps are colour-coded by confidence (green/amber/red border). Click any step to highlight it; hover for the confidence detail tooltip.

### 6. Open a Pull Request
Commits the generated workflow to `.github/workflows/` on a new branch in any repo you own and opens a PR. The PR description includes the readiness report and the secrets checklist. Requires `GH_TOKEN` in the environment.

---

## Quick start

```bash
git clone https://github.com/gabri83/jenkins-to-github-actions.git
cd jenkins-to-github-actions

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

python app.py                     # serves on http://127.0.0.1:5001
```

Open [http://127.0.0.1:5001](http://127.0.0.1:5001) in your browser. Use the **Sample** buttons to load one of the three demo inputs, then click **Convert →**.

### Optional environment variables

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Enables AI fallback translation for unrecognised Groovy steps |
| `GH_TOKEN` | GitHub personal access token — enables the **Open PR** button |
| `PORT` | Override the default port `5001` |
| `ACTIONLINT_PATH` | Path to `actionlint` binary if not on `$PATH` |

Tokens are read **only** from environment variables. They are never logged, displayed, or accepted from request bodies.

---

## Demo samples

Three samples ship in `/samples/`:

| File | What it exercises |
|---|---|
| `01_simple_declarative.xml` | Simple Maven build from `config.xml` — clean conversion, high score |
| `02_messy_scripted.groovy` | Multi-stage scripted pipeline with Docker, SonarQube, SSH deploy, Slack — exercises AI fallback and plugin mapping |
| `03_credentials_heavy.groovy` | Five credential types (`usernamePassword`, `string`, `sshUserPrivateKey`, `file`, env-block `credentials()`) — exercises secrets rewriting and checklist |

---

## Project structure

```
app.py                      Flask web app + API routes
src/
  converter.py              Core conversion engine (XML + Groovy)
  plugin_map.py             Jenkins plugin → GHA action database (50+ plugins)
  credentials_handler.py    Secret detection and rewriting
  github_pr.py              GitHub REST API — branch, commit, PR
templates/
  index.html                Single-page app
static/
  css/app.css
  js/app.js
samples/                    Three demo inputs
tests/
  test_converter.py         90 unit tests (converter, plugin map, credentials)
  test_plugin_map.py
  test_credentials.py
```

---

## Running the tests

```bash
source venv/bin/activate
pytest tests/ -v
```

All 90 tests pass with no external dependencies (no API key required).

---

## Installing actionlint

The app validates generated YAML with [actionlint](https://github.com/rhysd/actionlint) before showing it. Install it once:

```bash
# macOS
brew install actionlint

# Linux
bash <(curl https://raw.githubusercontent.com/rhysd/actionlint/main/scripts/download-actionlint.bash)

# Go
go install github.com/rhysd/actionlint/cmd/actionlint@latest
```

If `actionlint` is not on `$PATH`, set `ACTIONLINT_PATH=/path/to/actionlint` before starting the app. Without it, validation is skipped and the badge shows "skipped".

---

## Plugin coverage

The mapper covers 50+ common plugins across these categories:

- **SCM** — git, GitHub, Subversion, Mercurial
- **Build tools** — Maven, Gradle, Ant, Node.js, Python, Go, .NET, Ruby
- **Testing/quality** — JUnit, JaCoCo, Cobertura, SonarQube, Checkstyle, PMD, SpotBugs
- **Docker/containers** — docker-plugin, docker-build-step, Kubernetes CD
- **Notifications** — Slack, email-ext, Mailer
- **Artifact/storage** — S3, Artifactory, Nexus, upload/download
- **Credentials/security** — credentials-binding, HashiCorp Vault
- **Deployment** — SSH agent, publish-over-ssh, AWS, Azure, GCP
- **Pipeline/flow** — build-timeout, ws-cleanup, copyartifact, parameterized-trigger

Unknown plugins get a `no_match` flag with a link to the GitHub Marketplace and a suggestion.

---

## Contributing

Pull requests are welcome. Keep sensitive information out of commits — use environment variables for all credentials.

## License

MIT — see `LICENSE`.
