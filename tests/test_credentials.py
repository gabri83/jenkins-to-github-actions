"""
Unit tests for src/credentials_handler.py
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import xml.etree.ElementTree as ET
import pytest

from src.credentials_handler import (
    extract_secrets_from_xml,
    extract_secrets_from_groovy,
    rewrite_credentials_in_yaml,
    build_secrets_checklist,
    SecretRef,
    _to_secret_name,
)


# ── _to_secret_name ───────────────────────────────────────────────────────

class TestToSecretName:

    def test_simple_id(self):
        assert _to_secret_name("my-token") == "MY_TOKEN"

    def test_already_upper(self):
        assert _to_secret_name("MY_TOKEN") == "MY_TOKEN"

    def test_special_chars_stripped(self):
        assert _to_secret_name("docker.hub/token") == "DOCKER_HUB_TOKEN"

    def test_dollar_brace_stripped(self):
        assert _to_secret_name("${MY_SECRET}") == "MY_SECRET"

    def test_empty_becomes_secret(self):
        assert _to_secret_name("") == "SECRET"

    def test_numeric_preserved(self):
        assert _to_secret_name("api-key-2") == "API_KEY_2"


# ── XML extraction ────────────────────────────────────────────────────────

class TestExtractSecretsFromXML:

    def _root(self, xml_str):
        return ET.fromstring(xml_str)

    def test_credentials_id_extracted(self):
        root = self._root("""
        <root>
          <credentialsId>my-git-cred</credentialsId>
        </root>
        """)
        refs = extract_secrets_from_xml(root)
        assert any(r.original == "my-git-cred" for r in refs)

    def test_secret_name_uppercased(self):
        root = self._root("<root><credentialsId>my-git-cred</credentialsId></root>")
        refs = extract_secrets_from_xml(root)
        assert all(r.secret_name == r.secret_name.upper() for r in refs)

    def test_location_xml_binding(self):
        root = self._root("<root><credentialsId>cred</credentialsId></root>")
        refs = extract_secrets_from_xml(root)
        assert refs[0].location == "xml_binding"

    def test_no_duplicates(self):
        root = self._root("""
        <root>
          <credentialsId>same-cred</credentialsId>
          <credentialsId>same-cred</credentialsId>
        </root>
        """)
        refs = extract_secrets_from_xml(root)
        originals = [r.original for r in refs]
        assert originals.count("same-cred") == 1

    def test_empty_root_no_crash(self):
        root = self._root("<root/>")
        refs = extract_secrets_from_xml(root)
        assert refs == []


# ── Groovy extraction ─────────────────────────────────────────────────────

class TestExtractSecretsFromGroovy:

    def test_username_password_detected(self):
        groovy = """
        withCredentials([
            usernamePassword(credentialsId: 'docker-hub', usernameVariable: 'U', passwordVariable: 'P')
        ])
        """
        refs = extract_secrets_from_groovy(groovy)
        assert any(r.original == "docker-hub" for r in refs)
        assert any(r.secret_type == "username_password" for r in refs)

    def test_string_cred_detected(self):
        groovy = "string(credentialsId: 'my-token', variable: 'TOKEN')"
        refs = extract_secrets_from_groovy(groovy)
        assert any(r.original == "my-token" for r in refs)
        assert any(r.secret_type == "string" for r in refs)

    def test_ssh_key_detected(self):
        groovy = "sshUserPrivateKey(credentialsId: 'deploy-key', keyFileVariable: 'KEY_FILE')"
        refs = extract_secrets_from_groovy(groovy)
        assert any(r.original == "deploy-key" for r in refs)
        assert any(r.secret_type == "ssh_key" for r in refs)

    def test_file_cred_detected(self):
        groovy = "file(credentialsId: 'kubeconfig', variable: 'KUBE_CONFIG')"
        refs = extract_secrets_from_groovy(groovy)
        assert any(r.original == "kubeconfig" for r in refs)
        assert any(r.secret_type == "file" for r in refs)

    def test_credentials_env_binding(self):
        groovy = "MY_VAR = credentials('my-secret-id')"
        refs = extract_secrets_from_groovy(groovy)
        assert any(r.original == "my-secret-id" for r in refs)

    def test_no_duplicates(self):
        groovy = """
        withCredentials([string(credentialsId: 'tok', variable: 'T')])
        withCredentials([string(credentialsId: 'tok', variable: 'T2')])
        """
        refs = extract_secrets_from_groovy(groovy)
        originals = [r.original for r in refs]
        assert originals.count("tok") == 1

    def test_empty_groovy_no_crash(self):
        refs = extract_secrets_from_groovy("")
        assert refs == []

    def test_secret_names_no_whitespace(self):
        groovy = "string(credentialsId: 'my token with spaces', variable: 'T')"
        refs = extract_secrets_from_groovy(groovy)
        for r in refs:
            assert " " not in r.secret_name


# ── Rewriting ─────────────────────────────────────────────────────────────

class TestRewriteCredentials:

    def _make_ref(self, original, name):
        return SecretRef(
            original=original,
            secret_name=name,
            secret_type="string",
            location="withCredentials",
        )

    def test_bare_reference_replaced(self):
        refs = [self._make_ref("my-cred", "MY_CRED")]
        result = rewrite_credentials_in_yaml("env:\n  TOKEN: my-cred\n", refs)
        assert "my-cred" not in result
        assert "secrets.MY_CRED" in result

    def test_dollar_brace_replaced(self):
        refs = [self._make_ref("MY_SECRET", "MY_SECRET")]
        result = rewrite_credentials_in_yaml("run: echo ${MY_SECRET}\n", refs)
        assert "${MY_SECRET}" not in result

    def test_quoted_replaced(self):
        refs = [self._make_ref("my-token", "MY_TOKEN")]
        result = rewrite_credentials_in_yaml('value: "my-token"', refs)
        assert '"my-token"' not in result

    def test_multiple_secrets_replaced(self):
        refs = [
            self._make_ref("tok-a", "TOK_A"),
            self._make_ref("tok-b", "TOK_B"),
        ]
        yaml_text = "a: tok-a\nb: tok-b\n"
        result = rewrite_credentials_in_yaml(yaml_text, refs)
        assert "tok-a" not in result
        assert "tok-b" not in result
        assert "secrets.TOK_A" in result
        assert "secrets.TOK_B" in result

    def test_no_secrets_no_change(self):
        yaml_text = "steps:\n  - run: echo hello\n"
        result = rewrite_credentials_in_yaml(yaml_text, [])
        assert result == yaml_text


# ── Checklist ─────────────────────────────────────────────────────────────

class TestBuildChecklist:

    def test_empty_returns_no_secrets_msg(self):
        result = build_secrets_checklist([])
        assert "No secrets" in result

    def test_checklist_contains_secret_names(self):
        refs = [
            SecretRef("my-token", "MY_TOKEN", "string", "withCredentials", "API token"),
        ]
        result = build_secrets_checklist(refs)
        assert "MY_TOKEN" in result

    def test_checklist_contains_type(self):
        refs = [
            SecretRef("my-key", "MY_KEY", "ssh_key", "withCredentials"),
        ]
        result = build_secrets_checklist(refs)
        assert "ssh_key" in result

    def test_multiple_secrets_all_listed(self):
        refs = [
            SecretRef("a", "SECRET_A", "string", "withCredentials"),
            SecretRef("b", "SECRET_B", "string", "withCredentials"),
        ]
        result = build_secrets_checklist(refs)
        assert "SECRET_A" in result
        assert "SECRET_B" in result
