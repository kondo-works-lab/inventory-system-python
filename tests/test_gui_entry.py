"""gui_entry.py のテスト。文字を作る関数と、タブを動かす簡単なテスト。"""
from __future__ import annotations

from tkinter import messagebox

import pytest

from app import db, gui_entry, search, stock
from app.gui_entry import EntryTab
from conftest import TODAY

DAY = "2026-12-01"


# ===== 文字を作る関数 =====

def test_item_label():
    assert gui_entry.item_label({"品目コード": "S-001", "品名": "サンプル部品A"}) == "S-001　サンプル部品A"


def test_stock_text():
    assert gui_entry.stock_text(12, "個") == "今の在庫：12 個"
    assert gui_entry.stock_text(0, None) == "今の在庫：0"


def test_確認の文_入庫():
    text = gui_entry.confirm_text("入庫", DAY, "S-001　部品", " L1 ", " 5 ", "担当A", "", 0)
    assert "区分：入庫" in text and "ロット番号：L1" in text and "数量：5" in text
    assert "備考：（なし）" in text
    assert "今の在庫" not in text


def test_確認の文_出庫は今の在庫を出す():
    text = gui_entry.confirm_text("出庫", DAY, "S-001　部品", "L1", "3", "担当A", "メモ", 10)
    assert "数量：3" in text and "今の在庫：10" in text and "備考：メモ" in text


def test_確認の文_棚卸は差を出す():
    text = gui_entry.confirm_text("棚卸調整", DAY, "S-001　部品", "L1", "7", "担当A", "", 10)
    assert "数えた数：7" in text and "今の在庫：10（差 -3）" in text
    text = gui_entry.confirm_text("棚卸調整", DAY, "S-001　部品", "L1", "abc", "担当A", "", 10)
    assert "今の在庫：10" in text and "差" not in text


def test_履歴の1行():
    row = {"ID": 3, "日付": DAY, "区分": "出庫", "品目コード": "S-001", "品名": "部品",
           "ロット番号": "L1", "増減数": -2, "取消済み": 1, "担当者": "担当A", "備考": None}
    assert gui_entry.history_values(row) == (3, DAY, "出庫", "S-001", "部品", "L1", -2, "○", "担当A", "")


def test_取消する行の表示():
    row = {"ID": 3, "日付": DAY, "区分": "出庫", "品目コード": "S-001", "品名": "部品",
           "ロット番号": "L1", "増減数": -2}
    text = gui_entry.cancel_target_text(row)
    assert "ID 3" in text and "ロット L1" in text and "増減数 -2（取り消すと +2）" in text


# ===== タブを動かす =====

@pytest.fixture
def tab(root, conn, monkeypatch):
    """品目2つ（1つは使用停止）と入庫1件がある状態のタブ。確認はすべて「はい」にする。"""
    a = stock.add_item(conn, "S-001", "サンプル部品A", "個", 0)
    b = stock.add_item(conn, "S-002", "サンプル部品B", "箱", 0)
    stock.stop_item(conn, b)
    stock.register_in(conn, DAY, a, "L1", 10, "担当A", today=TODAY)
    errors: list[str] = []
    infos: list[str] = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showerror", lambda title, msg, **k: errors.append(msg))
    monkeypatch.setattr(messagebox, "showinfo", lambda title, msg, **k: infos.append(msg))
    t = EntryTab(root, conn)
    t.errors = errors
    t.infos = infos
    t.item_a = a
    return t


def test_使用停止の品目は選択肢に出ない(tab):
    assert list(tab.item_box["values"]) == ["S-001　サンプル部品A"]


def test_履歴を新しい順に出す(tab):
    assert len(tab.history.get_children()) == 1


def test_出庫ではロットの候補と在庫数を出す(tab):
    tab.item_var.set("S-001　サンプル部品A")
    tab._on_item_changed()
    assert list(tab.lot_box["values"]) == []  # 入庫では候補を出さない
    tab.kind_var.set(db.KIND_OUT)
    tab._on_kind_changed()
    assert list(tab.lot_box["values"]) == ["L1"]
    tab.lot_var.set("L1")
    assert tab.stock_var.get() == "今の在庫：10 個"
    tab.kind_var.set(db.KIND_ADJUST)
    tab._on_kind_changed()
    assert tab.qty_label_var.get() == "数えた数"


def test_登録すると入力欄の一部を空にする(tab, conn):
    tab.date_var.set(DAY)
    tab.kind_var.set(db.KIND_OUT)
    tab.item_var.set("S-001　サンプル部品A")
    tab.lot_var.set("L1")
    tab.qty_var.set("4")
    tab.staff_var.set("担当B")
    tab.note_var.set("メモ")
    tab._register()
    assert tab.errors == []
    assert db.get_lot_stock(conn, tab.item_a, "L1") == 6
    # 日付・区分・品目・担当者は残り、ロット番号・数量・備考は空になる
    assert (tab.date_var.get(), tab.kind_var.get(), tab.staff_var.get()) == (DAY, db.KIND_OUT, "担当B")
    assert tab.item_var.get() == "S-001　サンプル部品A"
    assert (tab.lot_var.get(), tab.qty_var.get(), tab.note_var.get()) == ("", "", "")
    assert len(tab.infos) == 1 and tab.infos[0].startswith("登録しました（ID ")
    assert len(tab.history.get_children()) == 2


def test_登録のエラーはメッセージを出して入力を残す(tab, conn):
    tab.date_var.set(DAY)
    tab.kind_var.set(db.KIND_OUT)
    tab.item_var.set("S-001　サンプル部品A")
    tab.lot_var.set("L1")
    tab.qty_var.set("99")
    tab.staff_var.set("担当B")
    tab._register()
    assert any("在庫が足りません" in m for m in tab.errors)
    assert tab.qty_var.get() == "99"
    assert db.get_lot_stock(conn, tab.item_a, "L1") == 10
    assert tab.infos == []


def test_品目を選ばないと登録しない(tab):
    tab._register()
    assert tab.errors == ["品目を選んでください"]


def test_確認でいいえなら登録しない(tab, conn, monkeypatch):
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    tab.item_var.set("S-001　サンプル部品A")
    tab.lot_var.set("L2")
    tab.qty_var.set("1")
    tab.staff_var.set("担当B")
    tab._register()
    assert db.get_lot_stock(conn, tab.item_a, "L2") == 0
    assert tab.infos == []


def test_選んだ行を取り消す(tab, conn, monkeypatch):
    first = tab.history.get_children()[0]
    tab.history.selection_set(first)
    monkeypatch.setattr(tab, "_ask_cancel", lambda row: ("担当C", "入力ミス"))
    tab._cancel_selected()
    assert tab.errors == []
    assert len(tab.infos) == 1 and tab.infos[0].startswith("取り消しました（ID ")
    assert db.get_lot_stock(conn, tab.item_a, "L1") == 0
    assert tab.staff_var.get() == "担当C"
    rows = search.search_movements(conn, kind="取消")
    assert (rows[0]["担当者"], rows[0]["備考"]) == ("担当C", "入力ミス")
    assert tab.history.item(first, "tags") == ("cancelled",)


def test_取消の画面でやめたら取り消さない(tab, conn, monkeypatch):
    tab.history.selection_set(tab.history.get_children()[0])
    monkeypatch.setattr(tab, "_ask_cancel", lambda row: None)
    tab._cancel_selected()
    assert db.get_lot_stock(conn, tab.item_a, "L1") == 10
    assert tab.infos == []


def test_行を選ばずに取消を押す(tab):
    tab._cancel_selected()
    assert tab.errors == ["取り消す行を履歴から選んでください"]
