"""テスト共通の準備。DB は一時フォルダに作る（本番の 在庫DB.db は使わない）。"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

# tests/ から app パッケージを読めるようにする
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, stock  # noqa: E402

TODAY = date(2026, 12, 2)  # テストで「今日」として使う日付


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """一時フォルダの DB ファイルの場所。"""
    return tmp_path / "テスト在庫.db"


@pytest.fixture
def conn(db_path: Path):
    """テーブルを作った一時 DB への接続。"""
    c = db.connect(db_path, create=True)
    db.init_db(c)
    yield c
    c.close()


@pytest.fixture
def root():
    """画面のテスト用の Tk（表示はしない）。"""
    import tkinter as tk

    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("画面を表示できない環境のため")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def item_id(conn) -> int:
    """架空の品目を1つ登録し、品目ID を返す（下限 10）。"""
    return stock.add_item(conn, "T-001", "テスト部品A", "個", 10)
