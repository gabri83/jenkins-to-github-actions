"""
Unit tests for src/plugin_map.py
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import xml.etree.ElementTree as ET
import pytest

from src.plugin_map import (
    lookup_plugin,
    detect_plugins_from_xml,
    detect_plugins_from_groovy,
    PLUGIN_MAP,
)


class TestLookupPlugin:

    def test_known_plugin_returns_matched(self):
        result = lookup_plugin("git")
        assert result["flag"] == "matched"
        assert result["action"] is not None

    def test_unknown_plugin_returns_no_match(self):
        result = lookup_plugin("obscure-nonexistent-plugin-xyz")
        assert result["flag"] == "no_match"
        assert result["action"] is None

    def test_no_match_has_suggestion(self):
        result = lookup_plugin("obscure-nonexistent-plugin-xyz")
        assert result["suggestion"]

    def test_case_insensitive(self):
        result = lookup_plugin("GIT")
        assert result["flag"] == "matched"

    def test_plugin_id_in_result(self):
        result = lookup_plugin("git")
        assert result["plugin_id"] == "git"

    def test_maven_mapped(self):
        result = lookup_plugin("maven-plugin")
        assert result["flag"] == "matched"
        assert "setup-java" in result["action"]

    def test_gradle_mapped(self):
        result = lookup_plugin("gradle")
        assert result["flag"] == "matched"
        assert "gradle" in result["action"].lower()

    def test_sonar_mapped(self):
        result = lookup_plugin("sonar")
        assert result["flag"] == "matched"
        assert "sonar" in result["action"].lower()

    def test_credentials_binding_flagged_partial(self):
        result = lookup_plugin("credentials-binding")
        assert result["flag"] in ("partial", "no_match")
        assert result["suggestion"]

    def test_all_matched_have_actions(self):
        """Every 'matched' entry in PLUGIN_MAP must have a non-None action."""
        for pid, entry in PLUGIN_MAP.items():
            if entry["flag"] == "matched":
                assert entry["action"] is not None, \
                    f"Plugin {pid!r} is 'matched' but action is None"

    def test_all_no_match_have_suggestions(self):
        """Every 'no_match' and 'partial' entry must have a suggestion."""
        for pid, entry in PLUGIN_MAP.items():
            if entry["flag"] in ("no_match", "partial"):
                assert entry.get("suggestion"), \
                    f"Plugin {pid!r} has flag={entry['flag']} but no suggestion"

    def test_slack_mapped(self):
        result = lookup_plugin("slack")
        assert result["flag"] == "matched"
        assert "slack" in result["action"].lower()

    def test_docker_mapped(self):
        result = lookup_plugin("docker-plugin")
        assert result["flag"] == "matched"


class TestDetectPluginsFromXML:

    def _make_xml(self, xml_str: str):
        return ET.fromstring(xml_str)

    def test_plugin_attr_detected(self):
        root = self._make_xml("""
        <root>
          <scm plugin="git@4.11.0"/>
        </root>
        """)
        plugins = detect_plugins_from_xml(root)
        assert "git" in plugins

    def test_version_stripped(self):
        root = self._make_xml("""
        <root>
          <foo plugin="maven-plugin@3.1"/>
        </root>
        """)
        plugins = detect_plugins_from_xml(root)
        assert "maven-plugin" in plugins
        assert "maven-plugin@3.1" not in plugins

    def test_no_duplicates(self):
        root = self._make_xml("""
        <root>
          <a plugin="git@1"/>
          <b plugin="git@2"/>
        </root>
        """)
        plugins = detect_plugins_from_xml(root)
        assert plugins.count("git") == 1

    def test_tag_hint_maven(self):
        root = self._make_xml("""
        <root>
          <hudson.tasks.Maven>
            <targets>clean install</targets>
          </hudson.tasks.Maven>
        </root>
        """)
        plugins = detect_plugins_from_xml(root)
        assert "maven-plugin" in plugins

    def test_empty_xml_no_crash(self):
        root = self._make_xml("<root/>")
        plugins = detect_plugins_from_xml(root)
        assert isinstance(plugins, list)


class TestDetectPluginsFromGroovy:

    def test_git_detected(self):
        plugins = detect_plugins_from_groovy("git url: 'https://github.com/x/y.git'")
        assert "git" in plugins

    def test_docker_detected(self):
        plugins = detect_plugins_from_groovy("docker.build('myapp:latest')")
        assert "docker-plugin" in plugins

    def test_slack_detected(self):
        plugins = detect_plugins_from_groovy("slackSend channel: '#builds', message: 'done'")
        assert "slack" in plugins

    def test_maven_detected(self):
        plugins = detect_plugins_from_groovy("sh 'mvn clean install'")
        assert "maven-plugin" in plugins

    def test_credentials_binding_detected(self):
        plugins = detect_plugins_from_groovy("withCredentials([string(...)])")
        assert "credentials-binding" in plugins

    def test_junit_detected(self):
        plugins = detect_plugins_from_groovy("junit '**/surefire-reports/*.xml'")
        assert "junit" in plugins

    def test_no_duplicates(self):
        groovy = "slackSend message: 'a'\nslackSend message: 'b'"
        plugins = detect_plugins_from_groovy(groovy)
        assert plugins.count("slack") == 1

    def test_empty_groovy_no_crash(self):
        plugins = detect_plugins_from_groovy("")
        assert isinstance(plugins, list)
