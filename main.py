"""在庫管理システムを起動する。

使い方：.venv\\Scripts\\python main.py
黒い画面（コンソール）を出さずに起動するときは、tools\\make_shortcut.py で作るショートカットを使う
（.venv\\Scripts\\pythonw.exe main.py で起動する）。
DB の場所は、このファイルと同じフォルダの config.ini に書く（config.ini.example を参照）。
"""
from __future__ import annotations

import sys
import traceback

from app.gui_main import run

# ===== 設定値 =====
ERROR_TITLE = "エラー"


def show_start_error(error: BaseException) -> None:
    """起動の途中の予期しないエラーを、メッセージの画面で知らせる。

    pythonw.exe で起動すると黒い画面が無く、エラーの文がどこにも出ないため。
    """
    traceback.print_exception(error)  # 黒い画面があれば、そこにも出す
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        ERROR_TITLE, f"起動の途中でエラーが起きました。\n{type(error).__name__}: {error}", parent=root
    )
    root.destroy()


def main() -> int:
    """アプリを起動し、終了コードを返す。"""
    try:
        return run()
    except Exception as e:
        show_start_error(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
