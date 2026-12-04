"""gui_stock.py と gui_common.py（CSV の保存）のテスト。"""
from __future__ import annotations

import csv
from tkinter import filedialog, messagebox

import pytest

from app import gui_common, gui_stock, stock
from app.gui_stock import StockTab
from conftest import TODAY

DAY = "2026-12-01"


def make_row(**values):
    row = {"品目コード": "S-001", "品名": "部品", "単位": None, "ロット番号": "L1",
           "在庫数": 3, "下限": 5, "品目合計": 3, "使用停止": 0, "下限割れ": False}
    row.update(values)
    return row


# ===== 値を作る関数 =====

def test_状態と色分け():
    normal = make_row()
    below = make_row(下限割れ=True)
    stopped = make_row(使用停止=1, 下限割れ=False)
    assert (gui_stock.status_text(normal), gui_stock.row_tags(normal)) == ("", ())
    assert (gui_stock.status_text(below), gui_stock.row_tags(below)) == ("下限割れ", ("below",))
    assert (gui_stock.status_text(stopped), gui_stock.row_tags(stopped)) == ("使用停止", ("stopped",))


def test_一覧の1行():
    assert gui_stock.stock_values(make_row(下限割れ=True)) == ("S-001", "部品", "", "L1", 3, 5, 3, "下限割れ")


def test_下限割れの数の表示():
    assert gui_stock.below_count_text(2) == "下限割れ：2 品目"
    assert gui_stock.below_count_text(0) == "下限割れの品目はありません"


# ===== タブを動かす =====

@pytest.fixture
def dialogs(monkeypatch, tmp_path):
    """保存ダイアログとメッセージ画面を置き換える。保存先は tmp_path の中。"""
    log = {"save": [], "info": [], "error": [], "answer": tmp_path / "出力.csv"}

    def ask(**kwargs):
        log["save"].append(kwargs)
        return "" if log["answer"] is None else str(log["answer"])

    monkeypatch.setattr(filedialog, "asksaveasfilename", ask)
    monkeypatch.setattr(messagebox, "showinfo", lambda t, m, **k: log["info"].append(m))
    monkeypatch.setattr(messagebox, "showerror", lambda t, m, **k: log["error"].append(m))
    monkeypatch.setattr(gui_common, "_last_csv_dir", None)
    return log


@pytest.fixture
def tab(root, conn):
    """3品目：A は下限割れ（ロット2つ、1つは在庫 0）、B は普通、C は使用停止。"""
    a = stock.add_item(conn, "S-001", "サンプル部品A", "個", 100)
    b = stock.add_item(conn, "S-002", "サンプル部品B", "箱", 0)
    c = stock.add_item(conn, "S-003", "サンプル部品C", None, 100)
    stock.register_in(conn, DAY, a, "L1", 5, "担当A", today=TODAY)
    stock.register_in(conn, DAY, a, "L2", 2, "担当A", today=TODAY)
    stock.register_out(conn, DAY, a, "L2", 2, "担当A", today=TODAY)
    stock.register_in(conn, DAY, b, "L9", 7, "担当A", today=TODAY)
    stock.register_in(conn, DAY, c, "L5", 1, "担当A", today=TODAY)
    stock.stop_item(conn, c)
    return StockTab(root, conn)


def shown(tab):
    return [(tab.tree.item(i, "values")[3], tab.tree.item(i, "tags")) for i in tab.tree.get_children()]


def test_在庫0のロットは初めは出さない(tab):
    assert [lot for lot, _ in shown(tab)] == ["L1", "L9", "L5"]


def test_チェックで在庫0のロットも出す(tab):
    tab.include_zero_var.set(True)
    tab.refresh()
    assert [lot for lot, _ in shown(tab)] == ["L1", "L2", "L9", "L5"]


def test_下限割れは赤_使用停止は灰色(tab):
    tags = dict(shown(tab))
    assert tags["L1"] == ("below",)
    assert tags["L9"] == ""
    assert tags["L5"] == ("stopped",)
    assert tab.summary_var.get() == "下限割れ：1 品目"


def test_表示中の行をCSVに書く(tab, dialogs):
    tab._export_csv()
    path = dialogs["answer"]
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert [r[3] for r in rows[1:]] == ["L1", "L9", "L5"]  # 在庫 0 の L2 は入らない
    assert dialogs["info"] == [f"保存しました：\n{path}"]
    assert dialogs["save"][0]["initialfile"].startswith("在庫一覧_")
    # 次は前回保存したフォルダを開く
    tab._export_csv()
    assert dialogs["save"][1]["initialdir"] == str(path.parent)


def test_保存をやめたら書かない(tab, dialogs):
    dialogs["answer"] = None
    tab._export_csv()
    assert dialogs["info"] == [] and dialogs["error"] == []


def test_書けないときはエラーを出す(tab, dialogs, tmp_path):
    folder = tmp_path / "フォルダ"
    folder.mkdir()
    dialogs["answer"] = folder  # フォルダには書けない
    tab._export_csv()
    assert dialogs["info"] == []
    assert "CSV を書き出せません" in dialogs["error"][0]
