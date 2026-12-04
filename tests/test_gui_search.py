"""gui_search.py のテスト。"""
from __future__ import annotations

import csv
from tkinter import filedialog, messagebox

import pytest

from app import gui_common, gui_search, stock
from app.gui_search import SearchTab
from conftest import TODAY


# ===== 値を作る関数 =====

def test_結果の1行():
    row = {"ID": 5, "日付": "2026-12-01", "区分": "取消", "品目コード": "S-001", "品名": "部品",
           "単位": None, "ロット番号": "L1", "増減数": 3, "取消元ID": 2, "取消済み": 0,
           "担当者": "担当A", "備考": None, "登録日時": "2026-12-01 10:00:00"}
    assert gui_search.result_values(row) == (
        5, "2026-12-01", "取消", "S-001", "部品", "", "L1", 3, 2, "", "担当A", "", "2026-12-01 10:00:00"
    )
    row.update(取消元ID=None, 取消済み=1)
    values = gui_search.result_values(row)
    assert values[8] == "" and values[9] == "○"


def test_件数の表示():
    assert gui_search.count_text(42) == "42 件"
    assert gui_search.count_text(0) == "該当する行はありません"


# ===== タブを動かす =====

@pytest.fixture
def log(monkeypatch, tmp_path):
    data = {"info": [], "error": [], "path": tmp_path / "検索.csv"}
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **k: str(data["path"]))
    monkeypatch.setattr(messagebox, "showinfo", lambda t, m, **k: data["info"].append(m))
    monkeypatch.setattr(messagebox, "showerror", lambda t, m, **k: data["error"].append(m))
    monkeypatch.setattr(gui_common, "_last_csv_dir", None)
    return data


@pytest.fixture
def tab(root, conn, log):
    a = stock.add_item(conn, "S-001", "サンプル部品A", "個", 0)
    b = stock.add_item(conn, "S-002", "サンプル部品B", "箱", 0)
    first = stock.register_in(conn, "2026-11-01", a, "L1", 5, "担当A", today=TODAY)
    stock.register_in(conn, "2026-11-15", b, "L2", 3, "担当A", today=TODAY)
    stock.cancel(conn, first, "担当B", today=TODAY)
    t = SearchTab(root, conn)
    t.first_id = first
    t.item_b = b
    return t


def shown_ids(tab):
    return [int(tab.tree.item(i, "values")[0]) for i in tab.tree.get_children()]


def test_はじめは全件を出す(tab):
    assert len(shown_ids(tab)) == 3
    assert tab.count_var.get() == "3 件"


def test_取消済みの行は灰色(tab):
    tags = {int(tab.tree.item(i, "values")[0]): tab.tree.item(i, "tags") for i in tab.tree.get_children()}
    assert tags[tab.first_id] == ("cancelled",)


def test_条件で検索する(tab):
    tab.name_var.set("s-002")
    tab._search()
    assert tab.count_var.get() == "1 件"
    tab.name_var.set("")
    tab.kind_var.set("取消")
    tab._search()
    assert tab.count_var.get() == "1 件"
    tab.from_var.set("2027-01-01")
    tab._search()
    assert tab.count_var.get() == "該当する行はありません"


def test_条件の入力欄はすべてEnterキーで検索する(tab):
    # 表示していないウィンドウにはキー入力が届かないため、割り当てがあることを確かめる
    entries = [w for w in _all_widgets(tab) if w.winfo_class() == "TEntry"]
    assert len(entries) == 4
    assert all(e.bind("<Return>") for e in entries)


def _all_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from _all_widgets(child)


def test_条件が正しくなければエラーを出して結果を残す(tab, log):
    tab.from_var.set("2026.11.01")
    assert tab._search() is False
    assert "開始日" in log["error"][0]
    assert len(shown_ids(tab)) == 3


def test_条件クリアで全件に戻る(tab):
    tab.lot_var.set("L2")
    tab.kind_var.set("入庫")
    tab._search()
    tab._clear()
    assert (tab.lot_var.get(), tab.kind_var.get()) == ("", "すべて")
    assert tab.count_var.get() == "3 件"


def test_切り替えで今の条件で検索し直す(tab, conn):
    tab.name_var.set("S-002")
    tab._search()
    stock.register_in(conn, "2026-11-20", tab.item_b, "L3", 1, "担当A", today=TODAY)
    tab.refresh()
    assert tab.count_var.get() == "2 件"


def test_最後に検索した結果をCSVに書く(tab, log):
    tab.name_var.set("S-002")
    tab._search()
    tab.name_var.set("")  # 条件を変えても、検索し直すまでは前の結果を書く
    tab._export_csv()
    with log["path"].open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 2 and rows[1][3] == "S-002"
    assert log["info"] == [f"保存しました：\n{log['path']}"]


def test_0件でも見出しだけ書く(tab, log):
    tab.from_var.set("2027-01-01")
    tab._search()
    tab._export_csv()
    with log["path"].open(encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.reader(f))) == 1
