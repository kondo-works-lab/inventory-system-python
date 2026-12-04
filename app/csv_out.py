"""検索結果と在庫一覧の CSV 出力。

Excel で文字化けしないよう UTF-8（BOM 付き）、改行は CRLF で書く。
= + - @ で始まる文字の値は、Excel で数式として動かないよう先頭に ' を付ける。
"""
from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

# ===== 設定値 =====
CSV_ENCODING = "utf-8-sig"
CSV_LINE_END = "\r\n"
MARK_YES = "○"  # 「取消済み」「下限割れ」に当てはまるときの表示
FORMULA_PREFIXES = ("=", "+", "-", "@")
FORMULA_GUARD = "'"
FILE_TIME_FORMAT = "%Y%m%d_%H%M%S"

KIND_SEARCH = "検索結果"
KIND_STOCK = "在庫一覧"

MOVEMENT_COLUMNS = (
    "ID", "日付", "区分", "品目コード", "品名", "単位", "ロット番号",
    "増減数", "取消元ID", "取消済み", "担当者", "備考", "登録日時",
)
STOCK_COLUMNS = (
    "品目コード", "品名", "単位", "ロット番号", "在庫数", "下限", "品目合計", "下限割れ",
)
MARK_COLUMNS = ("取消済み", "下限割れ")  # 真偽を ○／空欄 で書く列


class CsvError(Exception):
    """CSV を書き出せないときのエラー（メッセージは画面にそのまま出せる）。"""


def write_movements_csv(path: str | Path, rows: Iterable[Mapping]) -> None:
    """検索結果（search.search_movements の結果）を CSV に書く。"""
    _write_csv(path, MOVEMENT_COLUMNS, rows)


def write_stock_csv(path: str | Path, rows: Iterable[Mapping]) -> None:
    """在庫一覧（search.list_stock の結果）を CSV に書く。"""
    _write_csv(path, STOCK_COLUMNS, rows)


def default_file_name(kind: str, now: datetime | None = None) -> str:
    """保存ダイアログの初期のファイル名を返す（例：検索結果_20261202_153000.csv）。"""
    if kind not in (KIND_SEARCH, KIND_STOCK):
        raise ValueError(f"CSV の種類が正しくありません：{kind}")
    stamp = (now or datetime.now()).strftime(FILE_TIME_FORMAT)
    return f"{kind}_{stamp}.csv"


def _write_csv(path: str | Path, columns: tuple[str, ...], rows: Iterable[Mapping]) -> None:
    """見出しの行と、各行の columns の値を CSV に書く。"""
    path = Path(path)
    try:
        with path.open("w", encoding=CSV_ENCODING, newline="") as f:
            writer = csv.writer(f, lineterminator=CSV_LINE_END)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([_cell(col, row[col]) for col in columns])
    except OSError as e:
        raise CsvError(
            f"CSV を書き出せません：{path}\n"
            "Excel などでそのファイルを開いていれば閉じてから、もう一度試してください。"
            f"\n（{e.strerror or e}）"
        ) from e


def _cell(column: str, value: object) -> object:
    """1つの値を CSV に書く形にする。"""
    if column in MARK_COLUMNS:
        return MARK_YES if value else ""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return FORMULA_GUARD + value
    return value
