from __future__ import annotations

import os
from pathlib import Path

import pytest

from subnetbench.config import ConfigError, load_config, load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def test_shipped_configs_validate() -> None:
    for path in (ROOT / "configs").glob("*.toml"):
        cfg = load_config(path)
        for suite in cfg.suites:
            assert suite.tasks.is_file(), suite.tasks


def test_unknown_keys_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text("[run]\nrepeats = 3\ntypo = 1\n")
    with pytest.raises(ConfigError, match="typo"):
        load_config(path)


def test_bounds_are_enforced(tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text("[run]\nalpha = 2\n")
    with pytest.raises(ConfigError, match="alpha"):
        load_config(path)


def test_missing_file() -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(Path("/nonexistent/x.toml"))


def test_dotenv_does_not_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("# comment\nSB_TEST_A='one'\nexport SB_TEST_B=two\nSB_TEST_C=\nSB_TEST_D=kept\n")
    monkeypatch.setenv("SB_TEST_D", "original")
    monkeypatch.delenv("SB_TEST_A", raising=False)
    monkeypatch.delenv("SB_TEST_B", raising=False)
    loaded = load_dotenv(env)
    assert sorted(loaded) == ["SB_TEST_A", "SB_TEST_B"]
    assert os.environ["SB_TEST_A"] == "one"
    assert os.environ["SB_TEST_D"] == "original"
    assert "SB_TEST_C" not in os.environ
    monkeypatch.delenv("SB_TEST_A")
    monkeypatch.delenv("SB_TEST_B")


def test_paths_resolve_against_config_folder() -> None:
    cfg = load_config(ROOT / "configs" / "bench.toml")
    assert cfg.output_dir == ROOT / "reports" / "latest"
    assert cfg.suites[0].tasks == ROOT / "tasks" / "bittensor_rpc.toml"
