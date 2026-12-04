"""gui_items.py（品目マスタタブ）のテスト。"""
from __future__ import annotations

from tkinter import messagebox

import pytest

from app import db, gui_items, stock
from app.gui_items import ItemsTab
from conftest import TODAY


def make_row(**values):
    row = {"品目ID": 1, "品目コード": "S-001", "品名": "部品", "単位": "個",
           "下限": 5, "使用停止": 0, "合計": 0}
    row.update(values)
    return row


# ===== 文字を作る関数 =====

def test_一覧の1行と色分け():
    assert gui_items.item_values(make_row(合計=3)) == ("S-001", "部品", "個", 5, 3, "")
    assert gui_items.item_values(make_row(単位=None, 使用停止=1)) == ("S-001", "部品", "", 5, 0, "使用停止")
    assert gui_items.item_tags(make_row()) == ()
    assert gui_items.item_tags(make_row(使用停止=1)) == ("stopped",)


def test_使用停止ボタンの文字():
    assert gui_items.stop_button_text(None) == "使用停止"
    assert gui_items.stop_button_text(make_row()) == "使用停止"
    assert gui_items.stop_button_text(make_row(使用停止=1)) == "停止を解除"


def test_追加の確認の文():
    text = gui_items.confirm_text("追加", " Ｓ－００１ ", "部品", "", "5")
    assert "品目を追加します" in text
    assert "品目コード：S-001" in text
    assert "単位：（なし）" in text
    assert "変更前" not in text


def test_変更の確認の文_コードを変えて履歴あり():
    text = gui_items.confirm_text("変更", "S-100", "部品", "個", "5", old_code="S-001", has_history=True)
    assert "変更前：S-001" in text
    assert gui_items.CODE_CHANGE_NOTE in text


def test_変更の確認の文_注意書きを出さないとき():
    # コードを変えない／履歴が無い
    same = gui_items.confirm_text("変更", "S-001", "部品", "個", "5", old_code="S-001", has_history=True)
    no_history = gui_items.confirm_text("変更", "S-100", "部品", "個", "5", old_code="S-001", has_history=False)
    assert gui_items.CODE_CHANGE_NOTE not in same and "変更前" not in same
    assert gui_items.CODE_CHANGE_NOTE not in no_history and "変更前：S-001" in no_history


def test_使用停止の確認の文():
    assert "在庫が" not in gui_items.stop_confirm_text(make_row(合計=0))
    assert "在庫が 3個 残っています" in gui_items.stop_confirm_text(make_row(合計=3))
    assert "解除します" in gui_items.stop_confirm_text(make_row(使用停止=1, 合計=3))


# ===== タブを動かす =====

@pytest.fixture
def log(monkeypatch):
    """確認・完了・エラーのメッセージ画面を置き換える。answer で確認の答えを決める。"""
    log = {"ask": [], "info": [], "error": [], "answer": True}

    def ask(title, message, **kwargs):
        log["ask"].append(message)
        return log["answer"]

    monkeypatch.setattr(messagebox, "askyesno", ask)
    monkeypatch.setattr(messagebox, "showinfo", lambda t, m, **k: log["info"].append(m))
    monkeypatch.setattr(messagebox, "showerror", lambda t, m, **k: log["error"].append(m))
    return log


@pytest.fixture
def tab(root, conn):
    a = stock.add_item(conn, "S-001", "部品A", "個", 5)
    stock.add_item(conn, "S-002", "部品B", None, 0)
    c = stock.add_item(conn, "S-003", "部品C", "箱", 0)
    stock.register_in(conn, "2026-12-01", a, "L1", 3, "担当A", today=TODAY)
    stock.stop_item(conn, c)
    t = ItemsTab(root, conn)
    t.pack()
    root.update()
    yield t
    t.destroy()


def shown_codes(tab):
    return [tab.tree.item(i, "values")[0] for i in tab.tree.get_children()]


def select(tab, code):
    item_id = next(i for i, r in tab.rows.items() if r["品目コード"] == code)
    tab.tree.selection_set(str(item_id))
    tab._on_select()
    return item_id


def test_使用停止の品目はチェックで出す(tab):
    assert shown_codes(tab) == ["S-001", "S-002"]
    tab.show_stopped_var.set(True)
    tab.refresh()
    assert shown_codes(tab) == ["S-001", "S-002", "S-003"]
    assert list(tab.tree.item(tab.tree.get_children()[2], "tags")) == ["stopped"]
    tab.show_stopped_var.set(False)
    tab.refresh()
    assert shown_codes(tab) == ["S-001", "S-002"]


def test_在庫合計を出す(tab):
    assert str(tab.tree.item(tab.tree.get_children()[0], "values")[4]) == "3"


def test_行を選ぶと入力欄に入る(tab):
    select(tab, "S-002")
    assert (tab.code_var.get(), tab.name_var.get(), tab.unit_var.get(), tab.limit_var.get()) == (
        "S-002", "部品B", "", "0")


def test_新規追加(tab, conn, log):
    tab._clear_form()
    tab.code_var.set("Ｓ－００４")
    tab.name_var.set("部品D")
    tab.limit_var.set("２")
    tab._add()
    assert log["error"] == []
    row = db.get_item_by_code(conn, "S-004")
    assert (row["品名"], row["単位"], row["下限"]) == ("部品D", None, 2)
    assert "S-004" in shown_codes(tab)
    assert tab.selected_id == row["品目ID"]
    assert tab.code_var.get() == "S-004"
    assert log["info"] == ["品目を追加しました（品目コード S-004）"]


def test_確認でいいえなら追加しない(tab, conn, log):
    log["answer"] = False
    tab._clear_form()
    tab.code_var.set("S-004")
    tab.name_var.set("部品D")
    tab._add()
    assert db.get_item_by_code(conn, "S-004") is None
    assert log["info"] == []


@pytest.mark.parametrize(
    "code, name, limit, message",
    [
        ("", "部品", "0", "品目コード"),
        ("S-009", " ", "0", "品名"),
        ("S-009", "部品", "-1", "下限"),
        ("Ｓ－００１", "部品", "0", "すでに使われています"),
    ],
)
def test_追加の入力エラー(tab, conn, log, code, name, limit, message):
    tab._clear_form()
    tab.code_var.set(code)
    tab.name_var.set(name)
    tab.limit_var.set(limit)
    tab._add()
    assert message in log["error"][0]
    assert len(db.list_items(conn)) == 3


def test_変更を保存(tab, conn, log):
    item_id = select(tab, "S-001")
    tab.code_var.set("S-101")
    tab.name_var.set("部品A改")
    tab.limit_var.set("8")
    tab._update()
    assert log["error"] == []
    assert gui_items.CODE_CHANGE_NOTE in log["ask"][0]  # 履歴がある品目のコードの変更
    row = db.get_item(conn, item_id)
    assert (row["品目コード"], row["品名"], row["単位"], row["下限"]) == ("S-101", "部品A改", "個", 8)
    assert tab.selected_id == item_id
    assert log["info"] == ["品目を変更しました（品目コード S-101）"]


def test_選ばずに変更はエラー(tab, log):
    tab._clear_form()
    tab._update()
    assert "選んでください" in log["error"][0]
    assert log["ask"] == []


def test_使用停止にすると一覧から消える(tab, conn, log):
    item_id = select(tab, "S-001")
    assert str(tab.stop_button.cget("text")) == "使用停止"
    tab._toggle_stop()
    assert "在庫が 3個 残っています" in log["ask"][0]
    assert db.get_item(conn, item_id)["使用停止"] == 1
    assert shown_codes(tab) == ["S-002"]
    assert tab.selected_id is None and tab.code_var.get() == ""
    assert log["info"] == ["使用停止にしました（品目コード S-001）"]


def test_使用停止を解除する(tab, conn, log):
    tab.show_stopped_var.set(True)
    tab.refresh()
    item_id = select(tab, "S-003")
    assert str(tab.stop_button.cget("text")) == "停止を解除"
    tab._toggle_stop()
    assert db.get_item(conn, item_id)["使用停止"] == 0
    assert tab.selected_id == item_id
    assert str(tab.stop_button.cget("text")) == "使用停止"
    assert log["info"] == ["使用停止を解除しました（品目コード S-003）"]


def test_読み直しで入力中の値を消さない(tab):
    select(tab, "S-001")
    tab.name_var.set("入力中")
    tab.refresh()
    tab._on_select()
    assert tab.name_var.get() == "入力中"
