def test_generate_yaml_with_multiple_build_steps(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".github" / "workflows").mkdir(parents=True)

    from SCM_extractor import generate_github_actions_yaml

    result = generate_github_actions_yaml({
        "job_name": "example",
        "branch_names": ["main"],
        "build_steps": ["echo first", "echo second"],
        "triggers": [],
        "post_build_actions": [],
    })

    assert "run: |\n        echo first\n        echo second" in result
