"""在庫一覧タブ（品目＋ロットごとの在庫数、下限割れ・使用停止の色分け、CSV 出力）。"""
from __future__ import annotations

import sqlite3
import tkinter as tk
from collections.abc import Mapping
from tkinter import ttk

from app import csv_out, gui_common, search, stock

# ===== 設定値 =====
COLUMNS = (  # （列名, 幅）
    ("品目コード", 90),
    ("品名", 200),
    ("単位", 60),
    ("ロット番号", 150),
    ("在庫数", 80),
    ("下限", 70),
    ("品目合計", 80),
    ("状態", 90),
)
NUMBER_COLUMNS = ("在庫数", "下限", "品目合計")  # 右寄せにする列
STATUS_BELOW = "下限割れ"
STATUS_STOPPED = "使用停止"
BELOW_TAG = "below"
STOPPED_TAG = "stopped"
BELOW_COLOR = "red3"
STOPPED_COLOR = "gray55"


# ===== 画面に出す値を作る関数（Tk を使わないのでテストできる） =====

def status_text(row: Mapping) -> str:
    """「状態」の列の文字。使用停止の品目は下限割れにしないため、両方は出ない。"""
    if row["使用停止"]:
        return STATUS_STOPPED
    if row["下限割れ"]:
        return STATUS_BELOW
    return ""


def stock_values(row: Mapping) -> tuple:
    """一覧の1行に出す値。"""
    return (
        row["品目コード"],
        row["品名"],
        row["単位"] or "",
        row["ロット番号"],
        row["在庫数"],
        row["下限"],
        row["品目合計"],
        status_text(row),
    )


def row_tags(row: Mapping) -> tuple[str, ...]:
    """行の色分けの印。"""
    if row["使用停止"]:
        return (STOPPED_TAG,)
    if row["下限割れ"]:
        return (BELOW_TAG,)
    return ()


def below_count_text(count: int) -> str:
    """一覧の上に出す、下限割れの品目の数。"""
    return f"下限割れ：{count} 品目" if count else "下限割れの品目はありません"


# ===== 在庫一覧タブ =====

class StockTab(ttk.Frame):
    """在庫一覧タブ。"""

    def __init__(self, parent: tk.Misc, conn: sqlite3.Connection) -> None:
        super().__init__(parent, padding=10)
        self.conn = conn
        self.rows: list[dict] = []
        self.include_zero_var = tk.BooleanVar(value=False)
        self.summary_var = tk.StringVar()
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, textvariable=self.summary_var, foreground=BELOW_COLOR).pack(side="left")
        ttk.Button(top, text="CSV 出力", command=self._export_csv).pack(side="right")
        ttk.Checkbutton(
            top, text="在庫 0 のロットも表示", variable=self.include_zero_var, command=self.refresh
        ).pack(side="right", padx=12)

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        names = [name for name, _ in COLUMNS]
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="browse")
        for name, width in COLUMNS:
            self.tree.heading(name, text=name)
            anchor = "e" if name in NUMBER_COLUMNS else "w"
            self.tree.column(name, width=width, anchor=anchor, stretch=(name == "品名"))
        self.tree.tag_configure(BELOW_TAG, foreground=BELOW_COLOR)
        self.tree.tag_configure(STOPPED_TAG, foreground=STOPPED_COLOR)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def refresh(self) -> None:
        """在庫一覧と下限割れの数を DB から読み直す。"""
        self.rows = search.list_stock(self.conn, include_zero=self.include_zero_var.get())
        self.tree.delete(*self.tree.get_children())
        for row in self.rows:
            self.tree.insert("", "end", values=stock_values(row), tags=row_tags(row))
        self.summary_var.set(below_count_text(len(stock.items_below_limit(self.conn))))

    def _export_csv(self) -> None:
        """画面に出ている行を CSV に書く。"""
        gui_common.export_csv(self, csv_out.KIND_STOCK, csv_out.write_stock_csv, self.rows)
