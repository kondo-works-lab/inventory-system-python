"""検索タブ（日付の範囲・ロット番号・品名／品目コード・区分で入出庫の履歴を検索、CSV 出力）。"""
from __future__ import annotations

import sqlite3
import tkinter as tk
from collections.abc import Mapping
from tkinter import messagebox, ttk

from app import csv_out, gui_common, search

# ===== 設定値 =====
ERROR_TITLE = "エラー"
KIND_CHOICES = (search.KIND_ALL, *search.KINDS)
MARK_YES = "○"
RESULT_COLUMNS = (  # （列名, 幅）
    ("ID", 60),
    ("日付", 90),
    ("区分", 80),
    ("品目コード", 90),
    ("品名", 160),
    ("単位", 50),
    ("ロット番号", 130),
    ("増減数", 70),
    ("取消元ID", 70),
    ("取消済み", 70),
    ("担当者", 90),
    ("備考", 180),
    ("登録日時", 140),
)
NUMBER_COLUMNS = ("ID", "増減数", "取消元ID")  # 右寄せにする列
CANCELLED_TAG = "cancelled"
CANCELLED_COLOR = "gray55"


# ===== 画面に出す値を作る関数（Tk を使わないのでテストできる） =====

def result_values(row: Mapping) -> tuple:
    """結果の1行に出す値。"""
    return (
        row["ID"],
        row["日付"],
        row["区分"],
        row["品目コード"],
        row["品名"],
        row["単位"] or "",
        row["ロット番号"],
        row["増減数"],
        "" if row["取消元ID"] is None else row["取消元ID"],
        MARK_YES if row["取消済み"] else "",
        row["担当者"],
        row["備考"] or "",
        row["登録日時"],
    )


def count_text(count: int) -> str:
    """件数の表示。"""
    return f"{count} 件" if count else "該当する行はありません"


# ===== 検索タブ =====

class SearchTab(ttk.Frame):
    """検索タブ。上が条件、下が結果。"""

    def __init__(self, parent: tk.Misc, conn: sqlite3.Connection) -> None:
        super().__init__(parent, padding=10)
        self.conn = conn
        self.rows: list[sqlite3.Row] = []
        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()
        self.lot_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.kind_var = tk.StringVar(value=search.KIND_ALL)
        self.count_var = tk.StringVar()
        self._build()
        self.refresh()

    def _build(self) -> None:
        form = ttk.LabelFrame(self, text="検索の条件（すべて省略できます）", padding=10)
        form.pack(fill="x")

        entries = []
        ttk.Label(form, text="日付").grid(row=0, column=0, sticky="w", pady=3)
        entries.append(ttk.Entry(form, textvariable=self.from_var, width=14))
        entries[-1].grid(row=0, column=1, sticky="w")
        ttk.Label(form, text="〜").grid(row=0, column=2, padx=4)
        entries.append(ttk.Entry(form, textvariable=self.to_var, width=14))
        entries[-1].grid(row=0, column=3, sticky="w")
        ttk.Label(form, text="（例：2026/12/01、20261201）").grid(row=0, column=4, sticky="w")

        ttk.Label(form, text="ロット番号").grid(row=1, column=0, sticky="w", pady=3)
        entries.append(ttk.Entry(form, textvariable=self.lot_var, width=24))
        entries[-1].grid(row=1, column=1, columnspan=3, sticky="w")
        ttk.Label(form, text="（部分一致）").grid(row=1, column=4, sticky="w")

        ttk.Label(form, text="品名・品目コード").grid(row=2, column=0, sticky="w", pady=3)
        entries.append(ttk.Entry(form, textvariable=self.name_var, width=24))
        entries[-1].grid(row=2, column=1, columnspan=3, sticky="w")
        ttk.Label(form, text="（部分一致）").grid(row=2, column=4, sticky="w")

        ttk.Label(form, text="区分").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Combobox(
            form, textvariable=self.kind_var, values=KIND_CHOICES, state="readonly", width=12
        ).grid(row=3, column=1, columnspan=3, sticky="w")

        for entry in entries:
            entry.bind("<Return>", lambda _e: self._search())

        buttons = ttk.Frame(form)
        buttons.grid(row=4, column=1, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="検索", command=self._search).pack(side="left")
        ttk.Button(buttons, text="条件クリア", command=self._clear).pack(side="left", padx=8)
        ttk.Button(buttons, text="CSV 出力", command=self._export_csv).pack(side="left")

        result = ttk.Frame(self)
        result.pack(fill="both", expand=True, pady=(10, 0))
        ttk.Label(result, textvariable=self.count_var).pack(anchor="w", pady=(0, 4))
        frame = ttk.Frame(result)
        frame.pack(fill="both", expand=True)
        names = [name for name, _ in RESULT_COLUMNS]
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="browse")
        for name, width in RESULT_COLUMNS:
            self.tree.heading(name, text=name)
            anchor = "e" if name in NUMBER_COLUMNS else "w"
            self.tree.column(name, width=width, anchor=anchor, stretch=(name == "備考"))
        self.tree.tag_configure(CANCELLED_TAG, foreground=CANCELLED_COLOR)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xscroll = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

    def refresh(self) -> None:
        """今の条件で検索し直す（タブを切り替えたときにも呼ばれる）。"""
        self._search()

    def _search(self) -> bool:
        """条件で検索して結果を出す。条件が正しくなければエラーを出し、結果はそのまま残す。"""
        try:
            rows = search.search_movements(
                self.conn,
                date_from=self.from_var.get(),
                date_to=self.to_var.get(),
                lot=self.lot_var.get(),
                item_name=self.name_var.get(),
                kind=self.kind_var.get(),
            )
        except search.SearchError as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return False
        self.rows = rows
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            tags = (CANCELLED_TAG,) if row["取消済み"] else ()
            self.tree.insert("", "end", values=result_values(row), tags=tags)
        self.count_var.set(count_text(len(rows)))
        return True

    def _clear(self) -> None:
        """条件を空にして、全件を出す。"""
        for var in (self.from_var, self.to_var, self.lot_var, self.name_var):
            var.set("")
        self.kind_var.set(search.KIND_ALL)
        self._search()

    def _export_csv(self) -> None:
        """画面に出ている結果（最後に検索した結果）を CSV に書く。"""
        gui_common.export_csv(self, csv_out.KIND_SEARCH, csv_out.write_movements_csv, self.rows)
