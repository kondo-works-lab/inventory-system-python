"""メイン画面（タブ）と、起動時の処理（設定の読み込み・DB を開く・下限の警告）。"""
from __future__ import annotations

import ctypes
import sqlite3
import tkinter as tk
import traceback
from collections.abc import Mapping, Sequence
from pathlib import Path
from tkinter import messagebox, ttk

from app import config, db, stock
from app.gui_entry import EntryTab
from app.gui_items import ItemsTab
from app.gui_search import SearchTab
from app.gui_stock import StockTab

# ===== 設定値 =====
WINDOW_TITLE = "在庫管理システム"
WINDOW_SIZE = "1100x720"
WINDOW_MIN_SIZE = (900, 600)
ERROR_TITLE = "エラー"
NO_DB_TITLE = "DB ファイルがありません"
WARNING_TITLE = "下限の警告"
BELOW_LIMIT_MAX_LINES = 20  # 下限の警告に並べる品目の数（超えたら「ほか n 品目」）
ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"  # tools/make_icon.py で作る
APP_ID = "InventorySystemPython.App"  # タスクバーに Python ではなくこのアプリのアイコンを出すための ID


def show_error(parent: tk.Misc, error: object) -> None:
    """エラーのメッセージ画面を出す。"""
    messagebox.showerror(ERROR_TITLE, str(error), parent=parent)


def install_error_handler(root: tk.Tk) -> None:
    """ボタンなどの処理で起きた予期しないエラーも、メッセージ画面に出す（握りつぶさない）。"""

    def handler(exc_type, exc, tb) -> None:
        traceback.print_exception(exc_type, exc, tb)
        if isinstance(exc, (stock.StockError, db.DbError)):
            show_error(root, exc)
        else:
            show_error(root, f"予期しないエラーが起きました。\n{exc_type.__name__}: {exc}")

    root.report_callback_exception = handler


def no_db_text(db_path: Path) -> str:
    """DB ファイルが無いときの確認の文。"""
    return (
        f"DB ファイルがありません：\n{db_path}\n\n"
        "config.ini の path が正しいか確かめてください。\n"
        "この場所に新しい DB を作りますか？"
    )


def below_limit_text(rows: Sequence[Mapping]) -> str | None:
    """下限の警告の文。下回った品目が無ければ None。"""
    if not rows:
        return None
    lines = [
        f"・{r['品目コード']}　{r['品名']}：合計 {r['合計']}（下限 {r['下限']}）"
        for r in rows[:BELOW_LIMIT_MAX_LINES]
    ]
    rest = len(rows) - BELOW_LIMIT_MAX_LINES
    if rest > 0:
        lines.append(f"ほか {rest} 品目")
    return "下限を下回った品目があります。\n\n" + "\n".join(lines)


def open_database(root: tk.Misc, config_path: str | Path | None = None) -> sqlite3.Connection | None:
    """設定を読んで DB を開き、テーブルが無ければ作る。開けなければ None。

    DB ファイルが無いときは、新しく作るかを聞く（初期の選択は「いいえ」）。
    """
    try:
        db_path = config.load_db_path(config_path)
    except config.ConfigError as e:
        show_error(root, e)
        return None

    create = False
    if not db.db_exists(db_path):
        if not messagebox.askyesno(
            NO_DB_TITLE, no_db_text(db_path), icon="warning", default="no", parent=root
        ):
            return None
        create = True

    try:
        conn = db.connect(db_path, create=create)
    except db.DbError as e:
        show_error(root, e)
        return None
    try:
        db.init_db(conn)
    except (db.DbError, sqlite3.Error) as e:
        conn.close()
        show_error(root, e)
        return None
    return conn


def warn_below_limit(root: tk.Misc, conn: sqlite3.Connection) -> None:
    """下限を下回った品目があれば知らせる。"""
    text = below_limit_text(stock.items_below_limit(conn))
    if text:
        messagebox.showwarning(WARNING_TITLE, text, parent=root)


class MainWindow(ttk.Frame):
    """メイン画面。タブを並べ、タブを切り替えたらそのタブを読み直す。"""

    def __init__(self, root: tk.Misc, conn: sqlite3.Connection) -> None:
        super().__init__(root, padding=8)
        self.conn = conn
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.tabs: list = []
        self.entry_tab = self._add_tab(EntryTab(self.notebook, conn), "入出庫登録")
        self.stock_tab = self._add_tab(StockTab(self.notebook, conn), "在庫一覧")
        self.search_tab = self._add_tab(SearchTab(self.notebook, conn), "検索")
        self.items_tab = self._add_tab(ItemsTab(self.notebook, conn), "品目マスタ")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _add_tab(self, tab, title: str):
        self.notebook.add(tab, text=title)
        self.tabs.append(tab)
        return tab

    def _on_tab_changed(self, _event=None) -> None:
        index = self.notebook.index(self.notebook.select())
        self.tabs[index].refresh()


def set_app_id(app_id: str = APP_ID) -> bool:
    """タスクバーのアイコンをこのアプリのものにするため、Windows にアプリの ID を伝える。

    Windows 以外や、設定できないときは何もしない（アイコンの見た目だけの問題なので起動は続ける）。
    """
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        return False
    return True


def apply_icon(root: tk.Tk, icon_path: Path = ICON_PATH) -> bool:
    """ウィンドウ（と、そこから開く画面）にアイコンを付ける。

    アイコンが無い・読めないときは、アイコンなしで起動を続ける（見た目だけの問題のため）。
    """
    if not icon_path.is_file():
        return False
    try:
        root.iconbitmap(default=str(icon_path))
    except tk.TclError:
        return False
    return True


def run(config_path: str | Path | None = None) -> int:
    """アプリを起動する。閉じたら DB の接続も閉じる。正常なら 0、起動できなければ 1。"""
    set_app_id()
    root = tk.Tk()
    root.title(WINDOW_TITLE)
    apply_icon(root)
    install_error_handler(root)
    root.attributes("-topmost", True)  # 起動中の確認画面がほかのウィンドウに隠れないように
    root.withdraw()  # DB を開くまではウィンドウを出さない

    conn = open_database(root, config_path)
    if conn is None:
        root.destroy()
        return 1
    try:
        root.geometry(WINDOW_SIZE)
        root.minsize(*WINDOW_MIN_SIZE)
        MainWindow(root, conn).pack(fill="both", expand=True)
        root.deiconify()
        root.lift()
        root.focus_force()
        root.after_idle(lambda: _after_start(root, conn))
        root.mainloop()
    finally:
        conn.close()
    return 0


def _after_start(root: tk.Tk, conn: sqlite3.Connection) -> None:
    """下限の警告を出し、終わったら「常に手前」を解除する。"""
    try:
        warn_below_limit(root, conn)
    finally:
        root.attributes("-topmost", False)
