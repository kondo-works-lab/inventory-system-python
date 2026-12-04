"""config.py のテスト。"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.config import ConfigError, load_db_path


def write_ini(folder: Path, text: str, encoding: str = "utf-8") -> Path:
    path = folder / "config.ini"
    path.write_text(text, encoding=encoding)
    return path


def test_絶対パスをそのまま返す(tmp_path):
    target = tmp_path / "共有" / "在庫DB.db"
    ini = write_ini(tmp_path, f"[DB]\npath = {target}\n")
    assert load_db_path(ini) == target


def test_相対パスはconfigのフォルダから見た位置(tmp_path):
    ini = write_ini(tmp_path, "[DB]\npath = data/在庫DB.db\n")
    assert load_db_path(ini) == tmp_path / "data" / "在庫DB.db"


def test_BOM付きのファイルも読める(tmp_path):
    ini = write_ini(tmp_path, "[DB]\npath = 在庫DB.db\n", encoding="utf-8-sig")
    assert load_db_path(ini) == tmp_path / "在庫DB.db"


def test_UNCパスを読める(tmp_path):
    ini = write_ini(tmp_path, "[DB]\npath = \\\\server\\share\\在庫DB.db\n")
    assert load_db_path(ini) == Path("\\\\server\\share\\在庫DB.db")


def test_ファイルが無いとエラー(tmp_path):
    with pytest.raises(ConfigError, match="設定ファイルがありません"):
        load_db_path(tmp_path / "config.ini")


def test_セクションが無いとエラー(tmp_path):
    ini = write_ini(tmp_path, "[OTHER]\npath = a.db\n")
    with pytest.raises(ConfigError, match=r"\[DB\]"):
        load_db_path(ini)


@pytest.mark.parametrize("body", ["[DB]\n", "[DB]\npath =\n", "[DB]\npath =   \n"])
def test_pathが無いか空だとエラー(tmp_path, body):
    ini = write_ini(tmp_path, body)
    with pytest.raises(ConfigError, match="path"):
        load_db_path(ini)


def test_書き方が違うとエラー(tmp_path):
    ini = write_ini(tmp_path, "path = a.db\n")  # セクションの行が無い
    with pytest.raises(ConfigError, match="書き方"):
        load_db_path(ini)
