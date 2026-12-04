"""画面で共通に使う処理（CSV の保存）。"""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox

from app import csv_out

# ===== 設定値 =====
DONE_TITLE = "完了"
ERROR_TITLE = "エラー"
CSV_FILE_TYPES = (("CSV ファイル", "*.csv"), ("すべてのファイル", "*.*"))
DEFAULT_CSV_DIR = Path.home() / "Documents"  # 初回の保存先（無ければホームフォルダ）

_last_csv_dir: Path | None = None  # 前回保存したフォルダ（アプリを開いている間だけ覚える）


def initial_csv_dir() -> Path:
    """保存ダイアログで最初に開くフォルダ。"""
    if _last_csv_dir is not None and _last_csv_dir.is_dir():
        return _last_csv_dir
    return DEFAULT_CSV_DIR if DEFAULT_CSV_DIR.is_dir() else Path.home()


def ask_csv_path(parent: tk.Misc, kind: str) -> Path | None:
    """CSV の保存先を聞く。やめたら None。上書きの確認は保存ダイアログが行う。"""
    name = filedialog.asksaveasfilename(
        parent=parent,
        title=f"{kind}を CSV で保存",
        initialdir=str(initial_csv_dir()),
        initialfile=csv_out.default_file_name(kind),
        defaultextension=".csv",
        filetypes=CSV_FILE_TYPES,
    )
    return Path(name) if name else None


def export_csv(
    parent: tk.Misc,
    kind: str,
    write_func: Callable[[Path, Sequence], None],
    rows: Sequence,
) -> Path | None:
    """保存先を聞いて CSV を書き、結果をメッセージボックスで知らせる。保存した場所を返す。"""
    global _last_csv_dir
    path = ask_csv_path(parent, kind)
    if path is None:
        return None
    try:
        write_func(path, rows)
    except csv_out.CsvError as e:
        messagebox.showerror(ERROR_TITLE, str(e), parent=parent)
        return None
    _last_csv_dir = path.parent
    messagebox.showinfo(DONE_TITLE, f"保存しました：\n{path}", parent=parent)
    return path
