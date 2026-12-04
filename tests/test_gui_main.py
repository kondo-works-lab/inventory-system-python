"""gui_main.py のテスト。起動時の処理と、メイン画面を開いて閉じるテスト。"""
from __future__ import annotations

from tkinter import messagebox

import pytest

from app import db, gui_main, stock


def make_rows(n):
    return [{"品目コード": f"S-{i:03d}", "品名": f"部品{i}", "合計": 0, "下限": 5} for i in range(n)]


def test_下限の警告の文():
    assert gui_main.below_limit_text([]) is None
    text = gui_main.below_limit_text(make_rows(2))
    assert "S-000　部品0：合計 0（下限 5）" in text
    assert "ほか" not in text


def test_下限の警告は20品目を超えたらまとめる():
    text = gui_main.below_limit_text(make_rows(23))
    assert "S-019" in text and "S-020" not in text
    assert text.endswith("ほか 3 品目")


@pytest.fixture
def messages(monkeypatch):
    """メッセージ画面を出さずに記録する。askyesno の答えは answer で決める。"""
    log = {"error": [], "ask": [], "answer": False}
    monkeypatch.setattr(messagebox, "showerror", lambda t, m, **k: log["error"].append(m))

    def ask(title, message, **kwargs):
        log["ask"].append((message, kwargs.get("default")))
        return log["answer"]

    monkeypatch.setattr(messagebox, "askyesno", ask)
    return log


def write_ini(tmp_path, db_path):
    ini = tmp_path / "config.ini"
    ini.write_text(f"[DB]\npath = {db_path}\n", encoding="utf-8")
    return ini


def test_configが無ければエラーを出して開かない(root, tmp_path, messages):
    assert gui_main.open_database(root, tmp_path / "config.ini") is None
    assert "設定ファイルがありません" in messages["error"][0]


def test_DBが無くていいえなら作らない(root, tmp_path, messages):
    db_path = tmp_path / "無い.db"
    assert gui_main.open_database(root, write_ini(tmp_path, db_path)) is None
    assert not db_path.exists()
    message, default = messages["ask"][0]
    assert str(db_path) in message
    assert default == "no"


def test_DBが無くてはいなら作る(root, tmp_path, messages):
    db_path = tmp_path / "新規.db"
    messages["answer"] = True
    conn = gui_main.open_database(root, write_ini(tmp_path, db_path))
    try:
        assert conn is not None and db_path.exists()
        assert db.get_schema_version(conn) == db.SCHEMA_VERSION
    finally:
        conn.close()


def test_DBがあれば聞かずに開く(root, tmp_path, db_path, conn, messages):
    other = gui_main.open_database(root, write_ini(tmp_path, db_path))
    try:
        assert other is not None
        assert messages["ask"] == []
    finally:
        other.close()


def test_起動後に下限の警告を出して常に手前を解除する(root, conn, monkeypatch):
    stock.add_item(conn, "S-001", "サンプル部品A", "個", 5)  # 在庫 0 ＜ 下限 5
    warnings = []
    monkeypatch.setattr(messagebox, "showwarning", lambda t, m, **k: warnings.append(m))
    root.attributes("-topmost", True)
    gui_main._after_start(root, conn)
    assert len(warnings) == 1 and "S-001" in warnings[0]
    assert root.attributes("-topmost") == 0


def test_警告でエラーが出ても常に手前を解除する(root, conn, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("テスト用")

    monkeypatch.setattr(gui_main, "warn_below_limit", boom)
    root.attributes("-topmost", True)
    with pytest.raises(RuntimeError):
        gui_main._after_start(root, conn)
    assert root.attributes("-topmost") == 0


def test_メイン画面を開いて閉じる(root, conn):
    stock.add_item(conn, "S-001", "サンプル部品A", "個", 0)
    window = gui_main.MainWindow(root, conn)
    window.pack(fill="both", expand=True)
    root.update()
    titles = [window.notebook.tab(i, "text") for i in range(window.notebook.index("end"))]
    assert titles == ["入出庫登録", "在庫一覧", "検索", "品目マスタ"]
    window._on_tab_changed()
    assert list(window.entry_tab.item_box["values"]) == ["S-001　サンプル部品A"]


# ===== アイコン・タスクバーの ID =====

def test_アイコンがあれば付ける(root, tmp_path):
    from tools import make_icon

    _, ico_path = make_icon.make_icons(tmp_path)
    assert gui_main.apply_icon(root, ico_path) is True


def test_アイコンが無くても起動を続ける(root, tmp_path):
    assert gui_main.apply_icon(root, tmp_path / "無い.ico") is False


def test_読めないアイコンでも起動を続ける(root, tmp_path):
    broken = tmp_path / "壊れた.ico"
    broken.write_bytes(b"not an icon")
    # Tk が読めずに例外を出す場合も、黙って受け付ける場合もある。どちらでも例外を外に出さない
    assert gui_main.apply_icon(root, broken) in (True, False)


def test_タスクバーのIDを設定する():
    # Windows では設定でき、ほかの OS では何もせず False を返す（どちらでも例外を出さない）
    assert gui_main.set_app_id() in (True, False)


# ===== main.py =====

def test_起動の途中のエラーはメッセージで知らせる(monkeypatch):
    import main

    shown = []
    monkeypatch.setattr(main, "run", lambda: (_ for _ in ()).throw(RuntimeError("テストの失敗")))
    monkeypatch.setattr(messagebox, "showerror", lambda t, m, **k: shown.append(m))
    assert main.main() == 1
    assert "RuntimeError: テストの失敗" in shown[0]
