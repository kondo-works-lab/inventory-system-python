"""入出庫登録タブ（入庫・出庫・棚卸の調整・取消）。

チェックと登録は stock.py で行い、この画面は入力と表示だけを受け持つ。
"""
from __future__ import annotations

import sqlite3
import tkinter as tk
from collections.abc import Mapping
from datetime import date
from tkinter import messagebox, ttk

from app import db, search, stock

# ===== 設定値 =====
HISTORY_LIMIT = 100  # 履歴に出す件数（新しい順）
ERROR_TITLE = "エラー"
CONFIRM_TITLE = "登録の確認"
CANCEL_TITLE = "取消"
DONE_TITLE = "完了"
KIND_CHOICES = (  # （画面の表示, 区分）
    ("入庫", db.KIND_IN),
    ("出庫", db.KIND_OUT),
    ("棚卸の調整", db.KIND_ADJUST),
)
QTY_LABEL = "数量"
COUNT_LABEL = "数えた数"
LABEL_SEP = "　"  # 品目の選択肢の区切り（全角の空白）
MARK_YES = "○"
NONE_TEXT = "（なし）"
HISTORY_COLUMNS = (  # （列名, 幅）
    ("ID", 60),
    ("日付", 90),
    ("区分", 80),
    ("品目コード", 90),
    ("品名", 160),
    ("ロット番号", 130),
    ("増減数", 70),
    ("取消済み", 70),
    ("担当者", 100),
    ("備考", 220),
)
CANCELLED_TAG = "cancelled"
CANCELLED_COLOR = "gray55"


# ===== 画面に出す文字を作る関数（Tk を使わないのでテストできる） =====

def item_label(row: Mapping) -> str:
    """品目の選択肢の文字（例：S-001　サンプル部品A）。"""
    return f"{row['品目コード']}{LABEL_SEP}{row['品名']}"


def stock_text(qty: int, unit: str | None) -> str:
    """今の在庫数の表示（例：今の在庫：12 個）。"""
    return f"今の在庫：{qty} {unit or ''}".rstrip()


def confirm_text(
    kind: str,
    date_text: str,
    item_text: str,
    lot: str,
    qty_text: str,
    staff: str,
    note: str,
    current: int,
) -> str:
    """登録前の確認の文。棚卸の調整では、今の在庫と差も出す。"""
    lines = ["次の内容で登録しますか？", "", f"区分：{kind}", f"日付：{date_text.strip()}",
             f"品目：{item_text}", f"ロット番号：{lot.strip()}"]
    qty_text = qty_text.strip()
    if kind == db.KIND_ADJUST:
        lines.append(f"{COUNT_LABEL}：{qty_text}")
        lines.append(f"今の在庫：{current}" + _diff_text(qty_text, current))
    else:
        lines.append(f"{QTY_LABEL}：{qty_text}")
        if kind == db.KIND_OUT:
            lines.append(f"今の在庫：{current}")
    lines.append(f"担当者：{staff.strip()}")
    lines.append(f"備考：{note.strip() or NONE_TEXT}")
    return "\n".join(lines)


def _diff_text(qty_text: str, current: int) -> str:
    """棚卸の差の表示。数えた数が整数でなければ空（登録のときに stock がエラーにする）。"""
    try:
        diff = int(qty_text) - current
    except ValueError:
        return ""
    return f"（差 {diff:+d}）"


def history_values(row: Mapping) -> tuple:
    """履歴の1行に出す値。"""
    return (
        row["ID"],
        row["日付"],
        row["区分"],
        row["品目コード"],
        row["品名"],
        row["ロット番号"],
        row["増減数"],
        MARK_YES if row["取消済み"] else "",
        row["担当者"],
        row["備考"] or "",
    )


def cancel_target_text(row: Mapping) -> str:
    """取消の画面に出す、取り消す行の内容。"""
    return (
        f"ID {row['ID']}　{row['日付']}　{row['区分']}\n"
        f"{row['品目コード']}{LABEL_SEP}{row['品名']}　ロット {row['ロット番号']}\n"
        f"増減数 {row['増減数']:+d}（取り消すと {-row['増減数']:+d}）"
    )


# ===== 入出庫登録タブ =====

class EntryTab(ttk.Frame):
    """入出庫登録タブ。上が入力欄、下が直近の履歴。"""

    def __init__(self, parent: tk.Misc, conn: sqlite3.Connection) -> None:
        super().__init__(parent, padding=10)
        self.conn = conn
        self.item_ids: dict[str, int] = {}  # 選択肢の文字 → 品目ID
        self.item_units: dict[int, str | None] = {}

        self.date_var = tk.StringVar(value=date.today().isoformat())
        self.kind_var = tk.StringVar(value=KIND_CHOICES[0][1])
        self.item_var = tk.StringVar()
        self.lot_var = tk.StringVar()
        self.qty_var = tk.StringVar()
        self.qty_label_var = tk.StringVar(value=QTY_LABEL)
        self.staff_var = tk.StringVar()
        self.note_var = tk.StringVar()
        self.stock_var = tk.StringVar()

        self._build_form()
        self._build_history()
        self.lot_var.trace_add("write", lambda *_: self._on_lot_changed())
        self.refresh()

    # ----- 画面の組み立て -----

    def _build_form(self) -> None:
        form = ttk.LabelFrame(self, text="入出庫の登録", padding=10)
        form.pack(fill="x")

        ttk.Label(form, text="日付").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(form, textvariable=self.date_var, width=14).grid(row=0, column=1, sticky="w")
        ttk.Label(form, text="（例：2026/12/01、20261201）").grid(row=0, column=2, sticky="w")

        ttk.Label(form, text="区分").grid(row=1, column=0, sticky="w", pady=3)
        kinds = ttk.Frame(form)
        kinds.grid(row=1, column=1, columnspan=3, sticky="w")
        for label, kind in KIND_CHOICES:
            ttk.Radiobutton(
                kinds, text=label, value=kind, variable=self.kind_var,
                command=self._on_kind_changed,
            ).pack(side="left", padx=(0, 12))

        ttk.Label(form, text="品目").grid(row=2, column=0, sticky="w", pady=3)
        self.item_box = ttk.Combobox(form, textvariable=self.item_var, state="readonly", width=40)
        self.item_box.grid(row=2, column=1, columnspan=3, sticky="w")
        self.item_box.bind("<<ComboboxSelected>>", lambda _e: self._on_item_changed())

        ttk.Label(form, text="ロット番号").grid(row=3, column=0, sticky="w", pady=3)
        self.lot_box = ttk.Combobox(form, textvariable=self.lot_var, width=24)
        self.lot_box.grid(row=3, column=1, columnspan=2, sticky="w")
        ttk.Label(form, textvariable=self.stock_var).grid(row=3, column=3, sticky="w", padx=8)

        ttk.Label(form, textvariable=self.qty_label_var).grid(row=4, column=0, sticky="w", pady=3)
        ttk.Entry(form, textvariable=self.qty_var, width=10).grid(row=4, column=1, sticky="w")

        ttk.Label(form, text="担当者").grid(row=5, column=0, sticky="w", pady=3)
        ttk.Entry(form, textvariable=self.staff_var, width=20).grid(row=5, column=1, columnspan=2, sticky="w")

        ttk.Label(form, text="備考").grid(row=6, column=0, sticky="w", pady=3)
        ttk.Entry(form, textvariable=self.note_var, width=60).grid(row=6, column=1, columnspan=3, sticky="w")

        buttons = ttk.Frame(form)
        buttons.grid(row=7, column=1, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="登録", command=self._register).pack(side="left")

    def _build_history(self) -> None:
        frame = ttk.LabelFrame(self, text=f"直近の履歴（新しい順 {HISTORY_LIMIT} 件）", padding=10)
        frame.pack(fill="both", expand=True, pady=(10, 0))

        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(buttons, text="選んだ行を取消", command=self._cancel_selected).pack(side="left")
        ttk.Button(buttons, text="再読み込み", command=self.refresh).pack(side="left", padx=8)

        columns = [name for name, _ in HISTORY_COLUMNS]
        self.history = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        for name, width in HISTORY_COLUMNS:
            self.history.heading(name, text=name)
            anchor = "e" if name in ("ID", "増減数") else "w"
            self.history.column(name, width=width, anchor=anchor, stretch=(name == "備考"))
        self.history.tag_configure(CANCELLED_TAG, foreground=CANCELLED_COLOR)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.history.yview)
        self.history.configure(yscrollcommand=scroll.set)
        self.history.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # ----- 表示の更新 -----

    def refresh(self) -> None:
        """品目の選択肢と履歴を DB から読み直す。"""
        items = db.list_items(self.conn, include_stopped=False)
        self.item_ids = {item_label(r): r["品目ID"] for r in items}
        self.item_units = {r["品目ID"]: r["単位"] for r in items}
        self.item_box["values"] = list(self.item_ids)
        if self.item_var.get() not in self.item_ids:
            self.item_var.set("")
        self._update_lot_choices()
        self._on_lot_changed()
        self._load_history()

    def _load_history(self) -> None:
        self.history.delete(*self.history.get_children())
        for row in search.search_movements(self.conn)[:HISTORY_LIMIT]:
            tags = (CANCELLED_TAG,) if row["取消済み"] else ()
            self.history.insert("", "end", iid=str(row["ID"]), values=history_values(row), tags=tags)

    def _selected_item_id(self) -> int | None:
        return self.item_ids.get(self.item_var.get())

    def _on_kind_changed(self) -> None:
        kind = self.kind_var.get()
        self.qty_label_var.set(COUNT_LABEL if kind == db.KIND_ADJUST else QTY_LABEL)
        self._update_lot_choices()

    def _on_item_changed(self) -> None:
        self._update_lot_choices()
        self._on_lot_changed()

    def _update_lot_choices(self) -> None:
        """出庫・棚卸の調整では、その品目の在庫があるロットを候補に出す。入庫では出さない。"""
        item_id = self._selected_item_id()
        if item_id is None or self.kind_var.get() == db.KIND_IN:
            self.lot_box["values"] = []
            return
        lots = [r["ロット番号"] for r in db.list_stock(self.conn) if r["品目ID"] == item_id]
        self.lot_box["values"] = lots

    def _on_lot_changed(self) -> None:
        """ロット番号の横に今の在庫数を出す。"""
        item_id = self._selected_item_id()
        lot = self.lot_var.get().strip()
        if item_id is None or not lot:
            self.stock_var.set("")
            return
        qty = db.get_lot_stock(self.conn, item_id, lot)
        self.stock_var.set(stock_text(qty, self.item_units.get(item_id)))

    # ----- 登録・取消 -----

    def _register(self) -> None:
        item_id = self._selected_item_id()
        if item_id is None:
            messagebox.showerror(ERROR_TITLE, "品目を選んでください", parent=self)
            return
        kind = self.kind_var.get()
        lot = self.lot_var.get()
        current = db.get_lot_stock(self.conn, item_id, lot.strip()) if lot.strip() else 0
        text = confirm_text(
            kind, self.date_var.get(), self.item_var.get(), lot, self.qty_var.get(),
            self.staff_var.get(), self.note_var.get(), current,
        )
        if not messagebox.askyesno(CONFIRM_TITLE, text, parent=self):
            return
        register = {
            db.KIND_IN: stock.register_in,
            db.KIND_OUT: stock.register_out,
            db.KIND_ADJUST: stock.register_adjust,
        }[kind]
        try:
            new_id = register(
                self.conn, self.date_var.get(), item_id, lot, self.qty_var.get(),
                self.staff_var.get(), self.note_var.get(),
            )
        except (stock.StockError, db.DbError) as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return
        # 日付・区分・品目・担当者は残す
        self.lot_var.set("")
        self.qty_var.set("")
        self.note_var.set("")
        self.refresh()
        messagebox.showinfo(DONE_TITLE, f"登録しました（ID {new_id}）", parent=self)

    def _cancel_selected(self) -> None:
        selected = self.history.selection()
        if not selected:
            messagebox.showerror(ERROR_TITLE, "取り消す行を履歴から選んでください", parent=self)
            return
        movement_id = int(selected[0])
        row = next(
            (r for r in search.search_movements(self.conn) if r["ID"] == movement_id), None
        )
        if row is None:
            messagebox.showerror(ERROR_TITLE, "選んだ行が見つかりません。再読み込みしてください", parent=self)
            return
        answer = self._ask_cancel(row)
        if answer is None:
            return
        staff, note = answer
        try:
            new_id = stock.cancel(self.conn, movement_id, staff, note)
        except (stock.StockError, db.DbError) as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return
        self.staff_var.set(staff.strip())
        self.refresh()
        messagebox.showinfo(
            CANCEL_TITLE, f"取り消しました（ID {movement_id} → 取消の行 ID {new_id}）", parent=self
        )

    def _ask_cancel(self, row: Mapping) -> tuple[str, str] | None:
        """取消の画面を出し、（担当者, 備考）を返す。やめたら None。"""
        dialog = CancelDialog(self, cancel_target_text(row), self.staff_var.get())
        self.wait_window(dialog)
        return dialog.result


class CancelDialog(tk.Toplevel):
    """取消のときに、担当者と備考を入力する画面。"""

    def __init__(self, parent: tk.Misc, target_text: str, staff: str) -> None:
        super().__init__(parent)
        self.title(CANCEL_TITLE)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result: tuple[str, str] | None = None
        self.staff_var = tk.StringVar(value=staff)
        self.note_var = tk.StringVar()

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="次の行を取り消します。").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text=target_text, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 10)
        )
        ttk.Label(body, text="担当者").grid(row=2, column=0, sticky="w", pady=3)
        staff_entry = ttk.Entry(body, textvariable=self.staff_var, width=20)
        staff_entry.grid(row=2, column=1, sticky="w")
        ttk.Label(body, text="備考").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Entry(body, textvariable=self.note_var, width=40).grid(row=3, column=1, sticky="w")

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="取り消す", command=self._ok).pack(side="left")
        ttk.Button(buttons, text="やめる", command=self.destroy).pack(side="left", padx=(8, 0))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()
        staff_entry.focus_set()

    def _ok(self) -> None:
        if not self.staff_var.get().strip():
            messagebox.showerror(ERROR_TITLE, "担当者を入力してください", parent=self)
            return
        self.result = (self.staff_var.get(), self.note_var.get())
        self.destroy()
