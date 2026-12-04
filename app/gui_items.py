"""品目マスタタブ（品目の追加・変更・使用停止・解除）。

チェックと登録は stock.py で行い、この画面は入力と表示だけを受け持つ。
"""
from __future__ import annotations

import sqlite3
import tkinter as tk
from collections.abc import Mapping
from tkinter import messagebox, ttk

from app import db, stock

# ===== 設定値 =====
ERROR_TITLE = "エラー"
CONFIRM_TITLE = "品目の確認"
DONE_TITLE = "完了"
COLUMNS = (  # （列名, 幅）
    ("品目コード", 100),
    ("品名", 240),
    ("単位", 70),
    ("下限", 80),
    ("在庫合計", 90),
    ("状態", 90),
)
NUMBER_COLUMNS = ("下限", "在庫合計")  # 右寄せにする列
STATUS_STOPPED = "使用停止"
STOPPED_TAG = "stopped"
STOPPED_COLOR = "gray55"
STOP_TEXT = "使用停止"  # 使用中の品目を選んだときのボタンの文字
RESUME_TEXT = "停止を解除"  # 使用停止の品目を選んだときのボタンの文字
DEFAULT_LIMIT = "0"  # 入力欄をクリアしたときの下限
NONE_TEXT = "（なし）"
CODE_CHANGE_NOTE = "※この品目には入出庫の履歴があります。履歴の品目コードの表示も新しいコードに変わります。"


# ===== 画面に出す文字を作る関数（Tk を使わないのでテストできる） =====

def item_values(row: Mapping) -> tuple:
    """一覧の1行に出す値。row は db.list_item_totals の行。"""
    return (
        row["品目コード"],
        row["品名"],
        row["単位"] or "",
        row["下限"],
        row["合計"],
        STATUS_STOPPED if row["使用停止"] else "",
    )


def item_tags(row: Mapping) -> tuple[str, ...]:
    """行の色分けの印。"""
    return (STOPPED_TAG,) if row["使用停止"] else ()


def stop_button_text(row: Mapping | None) -> str:
    """「使用停止／解除」のボタンの文字。選んだ品目が使用停止なら解除にする。"""
    return RESUME_TEXT if row is not None and row["使用停止"] else STOP_TEXT


def confirm_text(
    action: str,
    code: str,
    name: str,
    unit: str,
    limit: str,
    old_code: str | None = None,
    has_history: bool = False,
) -> str:
    """追加・変更の前の確認の文。action は「追加」か「変更」。

    品目コードは保存するときの形（半角にそろえた形）で出す。
    履歴がある品目のコードを変えるときは、注意書きを添える。
    """
    new_code = stock.normalize_item_code(code)
    lines = [
        f"次の内容で品目を{action}します。よろしいですか？",
        "",
        f"品目コード：{new_code}",
        f"品名：{name.strip()}",
        f"単位：{unit.strip() or NONE_TEXT}",
        f"下限：{limit.strip()}",
    ]
    if old_code is not None and new_code != old_code:
        lines.insert(3, f"　（変更前：{old_code}）")
        if has_history:
            lines += ["", CODE_CHANGE_NOTE]
    return "\n".join(lines)


def stop_confirm_text(row: Mapping) -> str:
    """使用停止・解除の前の確認の文。row は db.list_item_totals の行。"""
    label = f"「{row['品目コード']}　{row['品名']}」"
    if row["使用停止"]:
        return f"{label}の使用停止を解除します。よろしいですか？"
    lines = [
        f"{label}を使用停止にします。よろしいですか？",
        "使用停止の品目は、入庫・出庫・棚卸の調整で選べなくなります。",
    ]
    if row["合計"]:
        lines += ["", f"在庫が {row['合計']}{row['単位'] or ''} 残っています。"]
    return "\n".join(lines)


# ===== 品目マスタタブ =====

class ItemsTab(ttk.Frame):
    """品目マスタタブ。上が品目の一覧、下が入力欄。"""

    def __init__(self, parent: tk.Misc, conn: sqlite3.Connection) -> None:
        super().__init__(parent, padding=10)
        self.conn = conn
        self.rows: dict[int, dict] = {}  # 一覧に出している品目（品目ID → 行）
        self.selected_id: int | None = None  # 入力欄に入れている品目（新規なら None）
        self.show_stopped_var = tk.BooleanVar(value=False)
        self.code_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.unit_var = tk.StringVar()
        self.limit_var = tk.StringVar(value=DEFAULT_LIMIT)
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 4))
        ttk.Label(top, text="品目の一覧（行を選ぶと下の入力欄に入ります）").pack(side="left")
        ttk.Checkbutton(
            top, text="使用停止の品目も表示", variable=self.show_stopped_var, command=self.refresh
        ).pack(side="right")

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        names = [name for name, _ in COLUMNS]
        self.tree = ttk.Treeview(frame, columns=names, show="headings", selectmode="browse")
        for name, width in COLUMNS:
            self.tree.heading(name, text=name)
            anchor = "e" if name in NUMBER_COLUMNS else "w"
            self.tree.column(name, width=width, anchor=anchor, stretch=(name == "品名"))
        self.tree.tag_configure(STOPPED_TAG, foreground=STOPPED_COLOR)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        form = ttk.LabelFrame(self, text="品目の入力", padding=10)
        form.pack(fill="x", pady=(10, 0))
        fields = (
            ("品目コード", self.code_var, 20, "（必須。全角は半角にそろえます）"),
            ("品名", self.name_var, 40, "（必須）"),
            ("単位", self.unit_var, 10, "（任意）"),
            ("下限", self.limit_var, 10, "（0 以上の整数）"),
        )
        for i, (label, var, width, hint) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", pady=3)
            ttk.Entry(form, textvariable=var, width=width).grid(row=i, column=1, sticky="w")
            ttk.Label(form, text=hint).grid(row=i, column=2, sticky="w", padx=(8, 0))

        buttons = ttk.Frame(form)
        buttons.grid(row=len(fields), column=1, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(buttons, text="新規追加", command=self._add).pack(side="left")
        ttk.Button(buttons, text="変更を保存", command=self._update).pack(side="left", padx=8)
        self.stop_button = ttk.Button(buttons, text=STOP_TEXT, command=self._toggle_stop)
        self.stop_button.pack(side="left")
        ttk.Button(buttons, text="入力欄をクリア", command=self._clear_form).pack(side="left", padx=8)

    # ----- 表示の更新 -----

    def refresh(self) -> None:
        """品目の一覧を DB から読み直す。選んでいた品目が一覧に無くなったら入力欄を空にする。"""
        show_stopped = self.show_stopped_var.get()
        rows = [dict(r) for r in db.list_item_totals(self.conn)]
        self.rows = {r["品目ID"]: r for r in rows if show_stopped or not r["使用停止"]}
        self.tree.delete(*self.tree.get_children())
        for item_id, row in self.rows.items():
            self.tree.insert("", "end", iid=str(item_id), values=item_values(row), tags=item_tags(row))
        if self.selected_id is None:
            return
        if self.selected_id in self.rows:
            self.tree.selection_set(str(self.selected_id))
            self.tree.see(str(self.selected_id))
            self.stop_button.configure(text=stop_button_text(self.rows[self.selected_id]))
        else:
            self._clear_form()

    def _on_select(self) -> None:
        """一覧で行を選んだら、その品目を入力欄に入れる。"""
        selected = self.tree.selection()
        if not selected:
            return
        item_id = int(selected[0])
        if item_id == self.selected_id:
            return  # 読み直しで選び直しただけなら、入力中の値を消さない
        self._select(item_id)

    def _select(self, item_id: int) -> None:
        """品目を選んだ状態にし、入力欄に DB の値を入れる。"""
        row = self.rows[item_id]
        self.selected_id = item_id
        self.code_var.set(row["品目コード"])
        self.name_var.set(row["品名"])
        self.unit_var.set(row["単位"] or "")
        self.limit_var.set(str(row["下限"]))
        self.stop_button.configure(text=stop_button_text(row))
        if self.tree.selection() != (str(item_id),):
            self.tree.selection_set(str(item_id))
        self.tree.see(str(item_id))

    def _clear_form(self) -> None:
        """入力欄を空にし、一覧の選択を外す（新規追加の状態にする）。"""
        self.selected_id = None
        self.code_var.set("")
        self.name_var.set("")
        self.unit_var.set("")
        self.limit_var.set(DEFAULT_LIMIT)
        self.tree.selection_set(())
        self.stop_button.configure(text=STOP_TEXT)

    def _after_save(self, item_id: int) -> None:
        """保存のあと、一覧を読み直して、その品目を選び直す。"""
        self.selected_id = None
        self.refresh()
        if item_id in self.rows:
            self._select(item_id)
        else:
            self._clear_form()

    # ----- 追加・変更・使用停止・解除 -----

    def _add(self) -> None:
        text = confirm_text(
            "追加", self.code_var.get(), self.name_var.get(), self.unit_var.get(), self.limit_var.get()
        )
        if not messagebox.askyesno(CONFIRM_TITLE, text, parent=self):
            return
        try:
            new_id = stock.add_item(
                self.conn, self.code_var.get(), self.name_var.get(),
                self.unit_var.get(), self.limit_var.get(),
            )
        except (stock.StockError, db.DbError) as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return
        self._after_save(new_id)
        code = db.get_item(self.conn, new_id)["品目コード"]
        messagebox.showinfo(DONE_TITLE, f"品目を追加しました（品目コード {code}）", parent=self)

    def _update(self) -> None:
        if self.selected_id is None:
            messagebox.showerror(ERROR_TITLE, "変更する品目を一覧から選んでください", parent=self)
            return
        item_id = self.selected_id
        old = self.rows[item_id]
        text = confirm_text(
            "変更", self.code_var.get(), self.name_var.get(), self.unit_var.get(), self.limit_var.get(),
            old_code=old["品目コード"], has_history=db.count_movements(self.conn, item_id) > 0,
        )
        if not messagebox.askyesno(CONFIRM_TITLE, text, parent=self):
            return
        try:
            stock.update_item(
                self.conn, item_id, self.code_var.get(), self.name_var.get(),
                self.unit_var.get(), self.limit_var.get(),
            )
        except (stock.StockError, db.DbError) as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return
        self._after_save(item_id)
        code = db.get_item(self.conn, item_id)["品目コード"]
        messagebox.showinfo(DONE_TITLE, f"品目を変更しました（品目コード {code}）", parent=self)

    def _toggle_stop(self) -> None:
        if self.selected_id is None:
            messagebox.showerror(ERROR_TITLE, "品目を一覧から選んでください", parent=self)
            return
        item_id = self.selected_id
        row = self.rows[item_id]
        if not messagebox.askyesno(CONFIRM_TITLE, stop_confirm_text(row), parent=self):
            return
        stopping = not row["使用停止"]
        try:
            if stopping:
                stock.stop_item(self.conn, item_id)
            else:
                stock.resume_item(self.conn, item_id)
        except (stock.StockError, db.DbError) as e:
            messagebox.showerror(ERROR_TITLE, str(e), parent=self)
            return
        self._after_save(item_id)
        done = "使用停止にしました" if stopping else "使用停止を解除しました"
        messagebox.showinfo(DONE_TITLE, f"{done}（品目コード {row['品目コード']}）", parent=self)
