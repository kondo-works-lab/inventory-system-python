"""csv_out.py のテスト。"""
from __future__ import annotations

import csv
from datetime import datetime

import pytest

from app import csv_out, search, stock
from app.csv_out import CsvError
from conftest import TODAY


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


@pytest.fixture
def data(conn):
    a = stock.add_item(conn, "T-001", "テスト部品A", None, 10)
    in_id = stock.register_in(conn, "2026-11-01", a, "=SUM(A1)", 5, "担当A", "+備考", today=TODAY)
    out_id = stock.register_out(conn, "2026-11-02", a, "=SUM(A1)", 2, "担当A", today=TODAY)
    stock.cancel(conn, out_id, "@担当B", today=TODAY)
    return {"a": a, "in": in_id, "out": out_id}


def test_検索結果のCSV(conn, data, tmp_path):
    path = tmp_path / "検索結果.csv"
    csv_out.write_movements_csv(path, search.search_movements(conn))
    rows = read_csv(path)
    assert rows[0] == list(csv_out.MOVEMENT_COLUMNS)
    assert len(rows) == 4
    by_id = {int(r[0]): dict(zip(rows[0], r)) for r in rows[1:]}

    first = by_id[data["in"]]
    assert first["日付"] == "2026-11-01"
    assert first["品名"] == "テスト部品A"
    assert first["単位"] == ""  # 空の値は空欄
    assert first["増減数"] == "5"
    assert first["取消元ID"] == ""
    assert first["取消済み"] == ""
    assert first["ロット番号"] == "'=SUM(A1)"  # 数式を無効にする
    assert first["備考"] == "'+備考"

    out = by_id[data["out"]]
    assert out["増減数"] == "-2"  # 数値の列は ' を付けない
    assert out["取消済み"] == "○"

    cancel_row = next(r for r in by_id.values() if r["区分"] == "取消")
    assert cancel_row["担当者"] == "'@担当B"
    assert cancel_row["取消元ID"] == str(data["out"])


def test_BOMと改行CRLF(conn, data, tmp_path):
    path = tmp_path / "out.csv"
    csv_out.write_movements_csv(path, search.search_movements(conn))
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.count(b"\r\n") == 4
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_在庫一覧のCSV(conn, data, tmp_path):
    stock.add_item(conn, "T-002", "テスト部品B", "箱", 0)
    b = stock.add_item(conn, "T-003", "テスト部品C", "箱", 1)
    stock.register_in(conn, "2026-11-01", b, "L-1", 4, "担当A", today=TODAY)
    path = tmp_path / "在庫一覧.csv"
    csv_out.write_stock_csv(path, search.list_stock(conn))
    rows = read_csv(path)
    assert rows[0] == list(csv_out.STOCK_COLUMNS)
    assert rows[1:] == [
        ["T-001", "テスト部品A", "", "'=SUM(A1)", "5", "10", "5", "○"],
        ["T-003", "テスト部品C", "箱", "L-1", "4", "1", "4", ""],
    ]


def test_行が無くても見出しは書く(tmp_path):
    path = tmp_path / "empty.csv"
    csv_out.write_stock_csv(path, [])
    assert read_csv(path) == [list(csv_out.STOCK_COLUMNS)]


def test_書けないときはCsvError(tmp_path):
    folder = tmp_path / "フォルダ"
    folder.mkdir()  # フォルダには書けない（Excel で開いているときと同じく OSError になる）
    with pytest.raises(CsvError, match="CSV を書き出せません"):
        csv_out.write_stock_csv(folder, [])


def test_初期のファイル名():
    now = datetime(2026, 12, 2, 15, 30, 0)
    assert csv_out.default_file_name(csv_out.KIND_SEARCH, now) == "検索結果_20261202_153000.csv"
    assert csv_out.default_file_name(csv_out.KIND_STOCK, now) == "在庫一覧_20261202_153000.csv"
    with pytest.raises(ValueError):
        csv_out.default_file_name("その他", now)
