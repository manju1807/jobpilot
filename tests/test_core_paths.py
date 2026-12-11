"""paths.py: workspace and state-dir resolution order (architecture.md section 4)."""

from __future__ import annotations

import json

import pytest

from jobpilot import paths
from jobpilot.output import ValidationError


@pytest.fixture(autouse=True)
def _reset_override():
    paths.set_workspace_override(None)
    yield
    paths.set_workspace_override(None)


def test_state_dir_uses_env(jp_env):
    assert paths.state_dir() == jp_env.state.resolve()


def test_state_dir_defaults_to_home(jp_env, monkeypatch):
    monkeypatch.delenv("JOBPILOT_STATE")
    assert paths.state_dir() == jp_env.home / ".jobpilot"


def test_workspace_default_is_home_jobpilot(jp_env, monkeypatch):
    monkeypatch.delenv("JOBPILOT_HOME")
    assert paths.workspace_dir() == jp_env.home / "JobPilot"
    assert paths.workspace_source() == "default"


def test_workspace_from_config(jp_env, monkeypatch, tmp_path):
    monkeypatch.delenv("JOBPILOT_HOME")
    configured = tmp_path / "from-config"
    paths.save_config({"workspace": str(configured)})
    assert paths.workspace_dir() == configured.resolve()
    assert paths.workspace_source() == "config"


def test_env_beats_config(jp_env, tmp_path):
    paths.save_config({"workspace": str(tmp_path / "from-config")})
    assert paths.workspace_dir() == jp_env.workspace.resolve()
    assert paths.workspace_source() == "env"


def test_flag_beats_env_and_config(jp_env, tmp_path):
    paths.save_config({"workspace": str(tmp_path / "from-config")})
    paths.set_workspace_override(tmp_path / "from-flag")
    assert paths.workspace_dir() == (tmp_path / "from-flag").resolve()
    assert paths.workspace_source() == "flag"


def test_explicit_argument_beats_everything(jp_env, tmp_path):
    paths.set_workspace_override(tmp_path / "from-flag")
    assert paths.workspace_dir(tmp_path / "explicit") == (tmp_path / "explicit").resolve()


def test_tilde_is_expanded(jp_env, monkeypatch):
    monkeypatch.setenv("JOBPILOT_HOME", "~/custom-ws")
    assert paths.workspace_dir() == (jp_env.home / "custom-ws").resolve()


def test_blank_env_is_ignored(jp_env, monkeypatch):
    monkeypatch.setenv("JOBPILOT_HOME", "   ")
    assert paths.workspace_dir() == jp_env.home / "JobPilot"


def test_db_and_audit_paths(jp_env):
    assert paths.db_path() == jp_env.workspace.resolve() / "jobpilot.db"
    assert paths.audit_log_path() == jp_env.workspace.resolve() / "audit" / "audit.jsonl"


def test_load_config_merges_defaults(jp_env):
    paths.save_config({"region": "india"})
    config = paths.load_config()
    assert config["region"] == "india"
    assert config["currency"] == "USD"
    assert config["daily_caps"] == {"naukri": 10, "linkedin": 5, "ats": 15}
    assert config["fit_threshold"] == 4.0
    assert config["apply_mode"] == "plan"
    assert config["browser_backend"] == "playwright"
    assert config["extension_path"] is None


def test_load_config_returns_independent_copy(jp_env):
    first = paths.load_config()
    first["daily_caps"]["naukri"] = 99
    assert paths.load_config()["daily_caps"]["naukri"] == 10


def test_save_config_is_valid_json(jp_env):
    path = paths.save_config({"region": "global"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"region": "global"}
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".config-")]


def test_broken_config_raises_validation_error(jp_env):
    jp_env.state.mkdir(parents=True)
    (jp_env.state / "config.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError):
        paths.load_config()


def test_non_object_config_raises(jp_env):
    jp_env.state.mkdir(parents=True)
    (jp_env.state / "config.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValidationError):
        paths.read_config_file()


def test_plugin_root_contains_scripts():
    assert (paths.plugin_root() / "scripts" / "jobpilot.py").is_file()
