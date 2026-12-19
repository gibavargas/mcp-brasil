"""Tests for constants.resolve_go_binary (ordem de resolução do motor Go)."""

import os
import stat
from pathlib import Path

import pytest

from mcp_brasil.data.transparencia_municipios import constants


def _make_executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sem env var, sem bin/ de dev e com PATH vazio (só tmp)."""
    monkeypatch.delenv(constants.GO_BINARY_ENV_VAR, raising=False)
    monkeypatch.setattr(constants, "PROJECT_ROOT", tmp_path / "proj")
    empty_path = tmp_path / "empty-path"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    return tmp_path


def test_env_var_tem_prioridade(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom = _make_executable(isolated / "custom" / "transparencia-go")
    _make_executable(isolated / "proj" / "bin" / "transparencia-go")
    monkeypatch.setenv(constants.GO_BINARY_ENV_VAR, str(custom))
    assert constants.resolve_go_binary() == custom


def test_env_var_respeitada_mesmo_sem_arquivo(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = isolated / "nao-existe" / "transparencia-go"
    monkeypatch.setenv(constants.GO_BINARY_ENV_VAR, str(missing))
    assert constants.resolve_go_binary() == missing


def test_bin_de_dev_antes_do_path(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dev = _make_executable(isolated / "proj" / "bin" / "transparencia-go")
    path_dir = isolated / "path-bin"
    _make_executable(path_dir / "transparencia-go")
    monkeypatch.setenv("PATH", str(path_dir) + os.pathsep + os.environ["PATH"])
    assert constants.resolve_go_binary() == dev


def test_fallback_para_path(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path_dir = isolated / "path-bin"
    on_path = _make_executable(path_dir / "transparencia-go")
    monkeypatch.setenv("PATH", str(path_dir))
    assert constants.resolve_go_binary() == on_path


def test_sem_binario_retorna_none(isolated: Path) -> None:
    assert constants.resolve_go_binary() is None
