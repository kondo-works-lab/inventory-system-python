"""tools/make_shortcut.py のテスト。PowerShell は動かさず、渡す中身を確かめる。"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools import make_shortcut
from tools.make_shortcut import ShortcutError

PROJECT = Path(r"C:\作業\在庫's")  # 日本語と ' を含む架空のフォルダ


def test_ショートカットの中身():
    s = make_shortcut.shortcut_settings(PROJECT)
    assert s["path"] == str(PROJECT / "在庫管理.lnk")
    assert s["target"] == str(PROJECT / ".venv" / "Scripts" / "pythonw.exe")
    assert s["arguments"] == f'"{PROJECT / "main.py"}"'
    assert s["working_dir"] == str(PROJECT)
    assert s["icon"] == f"{PROJECT / 'assets' / 'icon.ico'},0"


def test_PowerShellの文():
    script = make_shortcut.powershell_script(make_shortcut.shortcut_settings(PROJECT))
    assert "WScript.Shell" in script
    assert r"$s.TargetPath = 'C:\作業\在庫''s\.venv\Scripts\pythonw.exe'" in script  # ' は '' にする
    assert "$s.Save()" in script


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".venv" / "Scripts").mkdir(parents=True)
    (tmp_path / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "icon.ico").write_bytes(b"")
    return tmp_path


def test_PowerShellに渡して作る(project, monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert make_shortcut.make_shortcut(project) == project / "在庫管理.lnk"
    assert calls[0][0] == "powershell" and "WScript.Shell" in calls[0][-1]


def test_PowerShellが失敗したらエラー(project, monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda args, **k: subprocess.CompletedProcess(args, 1, "", "失敗の理由")
    )
    with pytest.raises(ShortcutError, match="失敗の理由"):
        make_shortcut.make_shortcut(project)


def test_pythonwが無ければエラー(project):
    (project / ".venv" / "Scripts" / "pythonw.exe").unlink()
    with pytest.raises(ShortcutError, match="pythonw.exe"):
        make_shortcut.make_shortcut(project)


def test_アイコンが無ければエラー(project):
    (project / "assets" / "icon.ico").unlink()
    with pytest.raises(ShortcutError, match="アイコン"):
        make_shortcut.make_shortcut(project)
