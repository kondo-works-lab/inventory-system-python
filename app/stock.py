"""入出庫の登録と在庫数の計算・チェック、品目マスタの入力チェックと登録。

画面から渡された値をチェックし、db.py で DB に書く。
ルールに合わないときは StockError を出す（メッセージは画面にそのまま出せる）。
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import date

from app import db

# ===== 設定値 =====
MIN_QTY = 1  # 入庫・出庫の数量の下限
MIN_COUNT = 0  # 棚卸で数えた数の下限
MIN_LOWER_LIMIT = 0  # 品目の下限（発注点）の下限
DATE_PATTERNS = (  # 受け付ける日付の形（年4桁・月2桁・日2桁）
    re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII),
    re.compile(r"(\d{4})/(\d{2})/(\d{2})", re.ASCII),
    re.compile(r"(\d{4})(\d{2})(\d{2})", re.ASCII),
)
DATE_FORMAT_HINT = "2026-12-01・2026/12/01・20261201 のどれか"  # エラー文に出す形の例
INT_PATTERN = re.compile(r"[+-]?\d+")  # 全角の数字も受け付ける


class StockError(Exception):
    """入力やルールに合わないときのエラー（メッセージは画面にそのまま出せる）。"""


# ===== 品目マスタ =====

def add_item(
    conn: sqlite3.Connection,
    code: str,
    name: str,
    unit: str | None = None,
    lower_limit: int | str = 0,
) -> int:
    """品目を追加し、品目ID を返す。"""
    code, name, unit, limit = _check_item_input(code, name, unit, lower_limit)
    with db.transaction(conn):
        if db.get_item_by_code(conn, code) is not None:
            raise StockError(f"品目コード「{code}」はすでに使われています")
        return db.insert_item(conn, code, name, unit, limit)


def update_item(
    conn: sqlite3.Connection,
    item_id: int,
    code: str,
    name: str,
    unit: str | None,
    lower_limit: int | str,
) -> None:
    """品目のコード・品名・単位・下限を変更する。"""
    code, name, unit, limit = _check_item_input(code, name, unit, lower_limit)
    with db.transaction(conn):
        _get_item_or_error(conn, item_id)
        other = db.get_item_by_code(conn, code)
        if other is not None and other["品目ID"] != item_id:
            raise StockError(f"品目コード「{code}」はすでに使われています")
        db.update_item(conn, item_id, code, name, unit, limit)


def stop_item(conn: sqlite3.Connection, item_id: int) -> None:
    """品目を使用停止にする。"""
    with db.transaction(conn):
        _get_item_or_error(conn, item_id)
        db.set_item_stopped(conn, item_id, True)


def resume_item(conn: sqlite3.Connection, item_id: int) -> None:
    """品目の使用停止を解除する。"""
    with db.transaction(conn):
        _get_item_or_error(conn, item_id)
        db.set_item_stopped(conn, item_id, False)


# ===== 入出庫 =====

def register_in(
    conn: sqlite3.Connection,
    date_value: str | date,
    item_id: int,
    lot: str,
    qty: int | str,
    staff: str,
    note: str | None = None,
    today: date | None = None,
) -> int:
    """入庫を登録し、ID を返す。"""
    date_text = _check_date(date_value, today)
    lot = _check_lot(lot)
    qty_num = _to_int(qty, "数量", MIN_QTY)
    staff = _check_staff(staff)
    note = _clean_note(note)
    with db.transaction(conn):
        _check_item_usable(conn, item_id)
        return db.insert_movement(conn, date_text, db.KIND_IN, item_id, lot, qty_num, staff, note)


def register_out(
    conn: sqlite3.Connection,
    date_value: str | date,
    item_id: int,
    lot: str,
    qty: int | str,
    staff: str,
    note: str | None = None,
    today: date | None = None,
) -> int:
    """出庫を登録し、ID を返す。在庫が足りないときは登録しない。"""
    date_text = _check_date(date_value, today)
    lot = _check_lot(lot)
    qty_num = _to_int(qty, "数量", MIN_QTY)
    staff = _check_staff(staff)
    note = _clean_note(note)
    with db.transaction(conn):
        _check_item_usable(conn, item_id)
        current = db.get_lot_stock(conn, item_id, lot)
        if current < qty_num:
            raise StockError(f"在庫が足りません（今の在庫：{current}、出庫：{qty_num}）")
        return db.insert_movement(
            conn, date_text, db.KIND_OUT, item_id, lot, -qty_num, staff, note
        )


def register_adjust(
    conn: sqlite3.Connection,
    date_value: str | date,
    item_id: int,
    lot: str,
    counted: int | str,
    staff: str,
    note: str | None = None,
    today: date | None = None,
) -> int:
    """棚卸の調整を登録し、ID を返す。数えた数と今の在庫数の差を登録する。差が 0 なら登録しない。"""
    date_text = _check_date(date_value, today)
    lot = _check_lot(lot)
    counted_num = _to_int(counted, "数えた数", MIN_COUNT)
    staff = _check_staff(staff)
    note = _clean_note(note)
    with db.transaction(conn):
        _check_item_usable(conn, item_id)
        current = db.get_lot_stock(conn, item_id, lot)
        diff = counted_num - current
        if diff == 0:
            raise StockError(f"今の在庫（{current}）と同じ数のため、登録しませんでした")
        return db.insert_movement(
            conn, date_text, db.KIND_ADJUST, item_id, lot, diff, staff, note
        )


def cancel(
    conn: sqlite3.Connection,
    movement_id: int,
    staff: str,
    note: str | None = None,
    today: date | None = None,
) -> int:
    """登録済みの行を取り消し、取消の行の ID を返す。

    元の行と逆の数の行を、今日の日付で「取消」として足す。
    取消済みの行・取消の行は取り消せない。取消で在庫がマイナスになるときも取り消さない。
    使用停止の品目でも取り消せる。
    """
    staff = _check_staff(staff)
    note = _clean_note(note)
    date_text = (today or date.today()).isoformat()
    with db.transaction(conn):
        original = db.get_movement(conn, movement_id)
        if original is None:
            raise StockError("取り消す行がありません")
        if original["区分"] == db.KIND_CANCEL:
            raise StockError("取消の行は取り消せません")
        if db.is_cancelled(conn, movement_id):
            raise StockError("この行はすでに取り消されています")
        delta = -original["増減数"]
        current = db.get_lot_stock(conn, original["品目ID"], original["ロット番号"])
        if current + delta < 0:
            raise StockError(f"取り消すと在庫がマイナスになるため、取り消せません（今の在庫：{current}）")
        return db.insert_movement(
            conn,
            date_text,
            db.KIND_CANCEL,
            original["品目ID"],
            original["ロット番号"],
            delta,
            staff,
            note,
            cancel_of=movement_id,
        )


# ===== 下限の警告 =====

def items_below_limit(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """品目ごとの合計（全ロット）が下限を下回った品目を返す。使用停止の品目は除く。

    判定はビュー「品目別在庫」の「下限割れ」の列で行う（Base から見る判定とそろえる）。
    """
    return [row for row in db.list_item_totals(conn) if row["下限割れ"]]


# ===== 入力の形をそろえる =====

def normalize_item_code(code: str | None) -> str:
    """品目コードの全角の英数字・記号を半角にそろえ、前後の空白を取る（例：Ｓ－００１ → S-001）。"""
    return unicodedata.normalize("NFKC", code or "").strip()


# ===== 入力チェック（内部用） =====

def _check_item_input(
    code: str, name: str, unit: str | None, lower_limit: int | str
) -> tuple[str, str, str | None, int]:
    """品目の入力をチェックし、前後の空白を取った値を返す。品目コードは全角を半角にそろえる。"""
    code = normalize_item_code(code)
    name = (name or "").strip()
    unit = (unit or "").strip() or None
    if not code:
        raise StockError("品目コードを入力してください")
    if not name:
        raise StockError("品名を入力してください")
    limit = _to_int(lower_limit, "下限", MIN_LOWER_LIMIT)
    return code, name, unit, limit


def split_date_text(text: str) -> tuple[int, int, int] | None:
    """日付の文字を (年, 月, 日) に分ける。受け付ける形でなければ None。

    受け付ける形は DATE_PATTERNS の3つ。全角の数字・記号も受け付ける。
    実在する日付かどうかは見ない（呼ぶ側で date() にして確かめる）。
    """
    text = unicodedata.normalize("NFKC", text).strip()
    for pattern in DATE_PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            year, month, day = (int(part) for part in match.groups())
            return year, month, day
    return None


def _check_date(value: str | date, today: date | None = None) -> str:
    """日付をチェックし、YYYY-MM-DD の文字列を返す。今日より後の日付は不可。"""
    if isinstance(value, date):
        parsed = value
    else:
        text = (value or "").strip()
        parts = split_date_text(text)
        if parts is None:
            raise StockError(f"日付は {DATE_FORMAT_HINT}の形で入力してください")
        try:
            parsed = date(*parts)
        except ValueError:
            raise StockError(f"日付「{text}」はありません") from None
    if parsed > (today or date.today()):
        raise StockError("今日より後の日付は登録できません")
    return parsed.isoformat()


def _check_lot(lot: str) -> str:
    """ロット番号をチェックし、前後の空白を取った値を返す。"""
    lot = (lot or "").strip()
    if not lot:
        raise StockError("ロット番号を入力してください")
    return lot


def _check_staff(staff: str) -> str:
    """担当者をチェックし、前後の空白を取った値を返す。"""
    staff = (staff or "").strip()
    if not staff:
        raise StockError("担当者を入力してください")
    return staff


def _clean_note(note: str | None) -> str | None:
    """備考の前後の空白を取る。空なら None。"""
    return (note or "").strip() or None


def _to_int(value: int | str, label: str, minimum: int) -> int:
    """整数に変換し、minimum 以上かをチェックする。"""
    message = f"{label}は {minimum} 以上の整数で入力してください"
    if isinstance(value, bool):
        raise StockError(message)
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and INT_PATTERN.fullmatch(value.strip()):
        number = int(value.strip())
    else:
        raise StockError(message)
    if number < minimum:
        raise StockError(message)
    return number


def _get_item_or_error(conn: sqlite3.Connection, item_id: int) -> sqlite3.Row:
    """品目を返す。無ければ StockError。"""
    item = db.get_item(conn, item_id)
    if item is None:
        raise StockError("品目がありません")
    return item


def _check_item_usable(conn: sqlite3.Connection, item_id: int) -> None:
    """入庫・出庫・棚卸で使える品目か（あって、使用停止でないか）をチェックする。"""
    item = _get_item_or_error(conn, item_id)
    if item["使用停止"]:
        raise StockError(f"品目「{item['品名']}」は使用停止のため選べません")
