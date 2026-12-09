"""
Unit tests for src/converter.py

Run with:
  source venv/bin/activate
  pytest tests/test_converter.py -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest
import yaml

from src.converter import (
    convert_from_xml,
    convert_from_groovy,
    convert,
    Confidence,
    ConversionResult,
)


# ── Fixtures ──────────────────────────────────────────────────────────────

SIMPLE_XML = """<?xml version='1.1' encoding='UTF-8'?>
<flow-definition>
  <name>my-maven-app</name>
  <scm class="hudson.plugins.git.GitSCM" plugin="git@4.11.0">
    <userRemoteConfigs>
      <hudson.plugins.git.UserRemoteConfig>
        <url>https://github.com/example/repo.git</url>
      </hudson.plugins.git.UserRemoteConfig>
    </userRemoteConfigs>
    <branches>
      <hudson.plugins.git.BranchSpec>
        <name>*/main</name>
      </hudson.plugins.git.BranchSpec>
    </branches>
  </scm>
  <builders>
    <hudson.tasks.Shell>
      <command>mvn clean install</command>
    </hudson.tasks.Shell>
  </builders>
  <triggers>
    <hudson.triggers.TimerTrigger>
      <spec>H 4 * * 1-5</spec>
    </hudson.triggers.TimerTrigger>
  </triggers>
</flow-definition>"""

DECLARATIVE_GROOVY = """
pipeline {
    agent any
    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }
        stage('Build') {
            steps {
                sh 'mvn clean package'
            }
        }
        stage('Test') {
            steps {
                sh 'mvn test'
                junit '**/surefire-reports/*.xml'
            }
        }
    }
}
"""

CREDENTIALS_GROOVY = """
pipeline {
    agent any
    environment {
        MY_TOKEN = credentials('my-api-token')
        DB_CREDS = credentials('database-credentials')
    }
    stages {
        stage('Deploy') {
            steps {
                withCredentials([
                    usernamePassword(credentialsId: 'docker-hub',
                                     usernameVariable: 'DOCKER_USER',
                                     passwordVariable: 'DOCKER_PASS'),
                    string(credentialsId: 'slack-token', variable: 'SLACK_BOT')
                ]) {
                    sh 'docker login -u $DOCKER_USER -p $DOCKER_PASS'
                    sh 'echo "deploy done"'
                }
            }
        }
    }
}
"""

SCRIPTED_GROOVY = """
node {
    stage('Checkout') {
        checkout scm
    }
    stage('Build') {
        sh 'npm install'
        sh 'npm run build'
    }
    stage('Test') {
        sh 'npm test'
        junit 'test-results.xml'
    }
    stage('Docker') {
        sh 'docker build -t myapp:latest .'
    }
}
"""


# ── XML conversion ────────────────────────────────────────────────────────

class TestXMLConversion:

    def test_returns_conversion_result(self):
        result = convert_from_xml(SIMPLE_XML)
        assert isinstance(result, ConversionResult)

    def test_input_type_is_xml(self):
        result = convert_from_xml(SIMPLE_XML)
        assert result.input_type == "xml"

    def test_yaml_is_valid(self):
        result = convert_from_xml(SIMPLE_XML)
        parsed = yaml.safe_load(result.yaml_text)
        assert isinstance(parsed, dict)

    def test_workflow_name_extracted(self):
        result = convert_from_xml(SIMPLE_XML)
        parsed = yaml.safe_load(result.yaml_text)
        assert parsed.get("name") == "my-maven-app"

    def test_on_push_trigger_present(self):
        result = convert_from_xml(SIMPLE_XML)
        parsed = yaml.safe_load(result.yaml_text)
        assert "push" in parsed["on"]

    def test_schedule_trigger_converted(self):
        result = convert_from_xml(SIMPLE_XML)
        parsed = yaml.safe_load(result.yaml_text)
        assert "schedule" in parsed["on"]
        # Jenkins "H 4 * * 1-5" → GHA "0 4 * * 1-5"
        assert parsed["on"]["schedule"][0]["cron"] == "0 4 * * 1-5"

    def test_checkout_step_added(self):
        result = convert_from_xml(SIMPLE_XML)
        steps = result.steps
        names = [s.name for s in steps]
        assert "Checkout repository" in names

    def test_shell_step_converted(self):
        result = convert_from_xml(SIMPLE_XML)
        steps = result.steps
        run_steps = [s for s in steps if "mvn" in s.original]
        assert len(run_steps) >= 1

    def test_plugin_git_detected(self):
        result = convert_from_xml(SIMPLE_XML)
        plugin_ids = [p.plugin_id for p in result.plugins]
        assert "git" in plugin_ids

    def test_git_plugin_mapped(self):
        result = convert_from_xml(SIMPLE_XML)
        git_plugin = next(p for p in result.plugins if p.plugin_id == "git")
        assert git_plugin.flag == "matched"
        assert "actions/checkout" in git_plugin.action

    def test_readiness_score_in_range(self):
        result = convert_from_xml(SIMPLE_XML)
        assert 0 <= result.readiness_score <= 100

    def test_readiness_items_present(self):
        result = convert_from_xml(SIMPLE_XML)
        assert len(result.readiness_items) > 0

    def test_raw_input_preserved(self):
        result = convert_from_xml(SIMPLE_XML)
        assert "my-maven-app" in result.raw_input

    def test_no_secrets_in_simple(self):
        result = convert_from_xml(SIMPLE_XML)
        assert len(result.secrets) == 0


# ── Groovy conversion ─────────────────────────────────────────────────────

class TestGroovyConversion:

    def test_returns_conversion_result(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        assert isinstance(result, ConversionResult)

    def test_input_type_is_groovy(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        assert result.input_type == "groovy"

    def test_yaml_is_valid(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        parsed = yaml.safe_load(result.yaml_text)
        assert isinstance(parsed, dict)

    def test_stages_become_jobs(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        parsed = yaml.safe_load(result.yaml_text)
        jobs = parsed.get("jobs", {})
        # Should have at least one job
        assert len(jobs) >= 1

    def test_sh_steps_translated(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        all_steps = result.steps
        run_steps = [s for s in all_steps if s.yaml_block.get("run")]
        assert len(run_steps) >= 1

    def test_junit_step_mapped(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        junit_steps = [s for s in result.steps
                       if "mikepenz/action-junit-report" in s.yaml_block.get("uses", "")]
        assert len(junit_steps) >= 1

    def test_checkout_step_high_confidence(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "my-app")
        checkout_steps = [s for s in result.steps if "Checkout" in s.name]
        assert all(s.confidence == Confidence.HIGH for s in checkout_steps)

    def test_scripted_pipeline_no_crash(self):
        result = convert_from_groovy(SCRIPTED_GROOVY, "scripted-job")
        assert result.yaml_text
        parsed = yaml.safe_load(result.yaml_text)
        assert "jobs" in parsed


# ── Credentials handling ─────────────────────────────────────────────────

class TestCredentials:

    def test_credentials_detected(self):
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        assert len(result.secrets) > 0

    def test_credentials_names_uppercased(self):
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        for s in result.secrets:
            assert s.secret_name == s.secret_name.upper()

    def test_no_secret_values_in_yaml(self):
        """Secret values must never appear in YAML output."""
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        # None of the original credential IDs should appear verbatim as values
        for secret in result.secrets:
            # They should be replaced with ${{ secrets.NAME }}
            assert f"secrets.{secret.secret_name}" in result.yaml_text or \
                   secret.original not in result.yaml_text

    def test_secrets_checklist_not_empty(self):
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        assert result.secrets_checklist
        assert "No secrets detected" not in result.secrets_checklist

    def test_username_password_type_detected(self):
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        up_secrets = [s for s in result.secrets if s.secret_type == "username_password"]
        assert len(up_secrets) >= 1

    def test_string_type_detected(self):
        result = convert_from_groovy(CREDENTIALS_GROOVY, "creds-job")
        str_secrets = [s for s in result.secrets if s.secret_type == "string"]
        assert len(str_secrets) >= 1


# ── Auto-detect ───────────────────────────────────────────────────────────

class TestAutoDetect:

    def test_xml_detected(self):
        result = convert(SIMPLE_XML)
        assert result.input_type == "xml"

    def test_groovy_detected(self):
        result = convert(DECLARATIVE_GROOVY)
        assert result.input_type == "groovy"

    def test_yaml_always_valid(self):
        for src in [SIMPLE_XML, DECLARATIVE_GROOVY, SCRIPTED_GROOVY, CREDENTIALS_GROOVY]:
            result = convert(src)
            assert yaml.safe_load(result.yaml_text) is not None, \
                f"Invalid YAML for input starting with: {src[:40]!r}"

    def test_readiness_always_in_range(self):
        for src in [SIMPLE_XML, DECLARATIVE_GROOVY, SCRIPTED_GROOVY, CREDENTIALS_GROOVY]:
            result = convert(src)
            assert 0 <= result.readiness_score <= 100

    def test_no_token_in_yaml(self):
        """Environment tokens must never leak into YAML."""
        import os
        os.environ["OPENAI_API_KEY"] = "sk-test-should-not-appear"
        result = convert(DECLARATIVE_GROOVY)
        assert "sk-test-should-not-appear" not in result.yaml_text
        del os.environ["OPENAI_API_KEY"]


# ── Confidence scoring ────────────────────────────────────────────────────

class TestConfidenceScoring:

    def test_shell_steps_are_high_confidence(self):
        result = convert_from_groovy(DECLARATIVE_GROOVY, "test")
        sh_steps = [s for s in result.steps if s.yaml_block.get("run") and "mvn" in str(s.yaml_block.get("run", ""))]
        for s in sh_steps:
            assert s.confidence == Confidence.HIGH

    def test_low_confidence_steps_have_comment(self):
        """Every low-confidence step must carry an explanation."""
        for src in [CREDENTIALS_GROOVY, SCRIPTED_GROOVY]:
            result = convert(src)
            for step in result.steps:
                if step.confidence == Confidence.LOW:
                    assert step.comment, f"Low-confidence step '{step.name}' has no comment"

    def test_low_confidence_comment_in_yaml(self):
        """Low-confidence comments should appear in YAML text as # LOW CONFIDENCE."""
        result = convert_from_groovy(CREDENTIALS_GROOVY, "test")
        low_steps = [s for s in result.steps if s.confidence == Confidence.LOW]
        if low_steps:
            assert "LOW CONFIDENCE" in result.yaml_text
