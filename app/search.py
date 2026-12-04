"""入出庫の履歴の検索と、在庫一覧のデータ作り（読み取りだけ）。"""
from __future__ import annotations

import sqlite3
from datetime import date

from app import db, stock

# ===== 設定値 =====
KIND_ALL = "すべて"  # 区分の条件で「すべて」を表す
KINDS = (db.KIND_IN, db.KIND_OUT, db.KIND_ADJUST, db.KIND_CANCEL)
LIKE_ESCAPE = "\\"

SEARCH_SQL = """
SELECT t."ID", t."日付", t."区分", t."品目ID", h."品目コード", h."品名", h."単位",
       t."ロット番号", t."増減数", t."取消元ID",
       EXISTS (SELECT 1 FROM "入出庫" AS c WHERE c."取消元ID" = t."ID") AS "取消済み",
       t."担当者", t."備考", t."登録日時"
FROM "入出庫" AS t
JOIN "品目" AS h ON h."品目ID" = t."品目ID"
"""
SEARCH_ORDER = ' ORDER BY t."日付" DESC, t."ID" DESC'


class SearchError(Exception):
    """検索の条件が正しくないときのエラー（メッセージは画面にそのまま出せる）。"""


def search_movements(
    conn: sqlite3.Connection,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    lot: str | None = None,
    item_name: str | None = None,
    kind: str | None = None,
) -> list[sqlite3.Row]:
    """条件に合う入出庫の行を、日付の新しい順に返す。条件はすべて省略できる。

    - 日付の範囲は両端の日を含む
    - lot はロット番号の部分一致、item_name は品名か品目コードの部分一致
    - kind は区分（None・空・「すべて」なら条件なし）
    - 取消の行も返す。取り消された元の行は「取消済み」が 1
    """
    start = _check_date(date_from, "開始日")
    end = _check_date(date_to, "終了日")
    if start and end and start > end:
        raise SearchError("開始日が終了日より後になっています")

    where: list[str] = []
    params: list[object] = []
    if start:
        where.append('t."日付" >= ?')
        params.append(start)
    if end:
        where.append('t."日付" <= ?')
        params.append(end)
    lot = (lot or "").strip()
    if lot:
        where.append(f't."ロット番号" LIKE ? ESCAPE \'{LIKE_ESCAPE}\'')
        params.append(_like_pattern(lot))
    item_name = (item_name or "").strip()
    if item_name:
        where.append(
            f'(h."品名" LIKE ? ESCAPE \'{LIKE_ESCAPE}\' '
            f'OR h."品目コード" LIKE ? ESCAPE \'{LIKE_ESCAPE}\')'
        )
        pattern = _like_pattern(item_name)
        params.extend([pattern, pattern])
    kind = (kind or "").strip()
    if kind and kind != KIND_ALL:
        if kind not in KINDS:
            raise SearchError(f"区分「{kind}」はありません")
        where.append('t."区分" = ?')
        params.append(kind)

    sql = SEARCH_SQL
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += SEARCH_ORDER
    return conn.execute(sql, params).fetchall()


def list_stock(conn: sqlite3.Connection, include_zero: bool = False) -> list[dict]:
    """在庫一覧（品目＋ロットごと）に、品目合計と下限割れを付けて返す。

    並びは品目コード・ロット番号の順。include_zero=False なら在庫 0 のロットを除く。
    下限割れは「品目合計 ＜ 下限」で、使用停止の品目は下限割れにしない。
    """
    totals = {row["品目ID"]: row for row in db.list_item_totals(conn)}
    result = []
    for row in db.list_stock(conn, include_zero=include_zero):
        total = totals[row["品目ID"]]
        record = dict(row)
        record["品目合計"] = total["合計"]
        record["下限割れ"] = bool(total["下限割れ"])  # ビュー「品目別在庫」の判定
        result.append(record)
    return result


def _check_date(value: str | date | None, label: str) -> str | None:
    """日付の条件をチェックし、YYYY-MM-DD の文字列を返す（入力は3つの形を受け付ける）。空なら None（条件なし）。"""
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    text = value.strip()
    if not text:
        return None
    parts = stock.split_date_text(text)
    if parts is None:
        raise SearchError(f"{label}は {stock.DATE_FORMAT_HINT}の形で入力してください")
    try:
        return date(*parts).isoformat()
    except ValueError:
        raise SearchError(f"{label}「{text}」はありません") from None


def _like_pattern(text: str) -> str:
    """部分一致用のパターンを作る。% と _ もふつうの文字として探す。"""
    escaped = (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )
    return f"%{escaped}%"
