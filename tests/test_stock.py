"""stock.py のテスト（入力チェック・入出庫のルール・下限の警告）。"""
from __future__ import annotations

from datetime import date

import pytest

from app import db, stock
from app.stock import StockError
from conftest import TODAY

DAY = "2026-12-01"


def put_in(conn, item_id, qty, lot="L1"):
    return stock.register_in(conn, DAY, item_id, lot, qty, "担当A", today=TODAY)


def count_rows(conn):
    return conn.execute('SELECT COUNT(*) FROM "入出庫"').fetchone()[0]


# ===== 品目マスタ =====

def test_品目を追加できる(conn):
    iid = stock.add_item(conn, "  T-010 ", " テスト部品 ", " ", "５")
    item = db.get_item(conn, iid)
    assert (item["品目コード"], item["品名"], item["単位"], item["下限"]) == ("T-010", "テスト部品", None, 5)
    assert item["使用停止"] == 0


@pytest.mark.parametrize(
    "code, name, limit, message",
    [
        ("", "品名", 0, "品目コード"),
        ("C1", "  ", 0, "品名"),
        ("C1", "品名", -1, "下限"),
        ("C1", "品名", "1.5", "下限"),
        ("C1", "品名", "abc", "下限"),
        ("C1", "品名", True, "下限"),
    ],
)
def test_品目の入力チェック(conn, code, name, limit, message):
    with pytest.raises(StockError, match=message):
        stock.add_item(conn, code, name, None, limit)


def test_品目コードの重複は不可(conn, item_id):
    with pytest.raises(StockError, match="すでに使われています"):
        stock.add_item(conn, "T-001", "別の品名")


def test_品目を変更できる_コードも変えられる(conn, item_id):
    put_in(conn, item_id, 3)
    stock.update_item(conn, item_id, "T-999", "テスト部品A改", "箱", 2)
    item = db.get_item(conn, item_id)
    assert (item["品目コード"], item["品名"], item["単位"], item["下限"]) == ("T-999", "テスト部品A改", "箱", 2)
    assert db.get_lot_stock(conn, item_id, "L1") == 3  # 履歴はそのまま


def test_同じコードのままで変更できる(conn, item_id):
    stock.update_item(conn, item_id, "T-001", "名前だけ変更", None, 10)
    assert db.get_item(conn, item_id)["品名"] == "名前だけ変更"


def test_ほかの品目と同じコードには変えられない(conn, item_id):
    other = stock.add_item(conn, "T-002", "テスト部品B")
    with pytest.raises(StockError, match="すでに使われています"):
        stock.update_item(conn, other, "T-001", "テスト部品B", None, 0)


def test_無い品目は変更できない(conn):
    with pytest.raises(StockError, match="品目がありません"):
        stock.update_item(conn, 999, "X", "X", None, 0)


def test_使用停止と解除(conn, item_id):
    stock.stop_item(conn, item_id)
    assert db.get_item(conn, item_id)["使用停止"] == 1
    assert [r["品目ID"] for r in db.list_items(conn, include_stopped=False)] == []
    stock.resume_item(conn, item_id)
    assert db.get_item(conn, item_id)["使用停止"] == 0


# ===== 入庫 =====

def test_入庫で在庫が増える(conn, item_id):
    mid = put_in(conn, item_id, 5)
    row = db.get_movement(conn, mid)
    assert (row["区分"], row["増減数"], row["日付"], row["担当者"], row["備考"]) == ("入庫", 5, DAY, "担当A", None)
    assert db.get_lot_stock(conn, item_id, "L1") == 5


def test_ロット番号と担当者と備考の前後の空白を取る(conn, item_id):
    mid = stock.register_in(conn, DAY, item_id, "  L-9 ", "3", " 担当B ", " メモ ", today=TODAY)
    row = db.get_movement(conn, mid)
    assert (row["ロット番号"], row["担当者"], row["備考"]) == ("L-9", "担当B", "メモ")


def test_日付はdate型でもよい(conn, item_id):
    mid = stock.register_in(conn, date(2026, 11, 30), item_id, "L1", 1, "担当A", today=TODAY)
    assert db.get_movement(conn, mid)["日付"] == "2026-11-30"


def test_今日の日付は登録できる(conn, item_id):
    mid = stock.register_in(conn, "2026-12-02", item_id, "L1", 1, "担当A", today=TODAY)
    assert db.get_movement(conn, mid)["日付"] == "2026-12-02"


@pytest.mark.parametrize(
    "text",
    ["2026-11-30", "2026/11/30", "20261130", "２０２６／１１／３０", "２０２６１１３０", " 2026/11/30 "],
)
def test_日付は3つの形と全角で登録できる(conn, item_id, text):
    mid = stock.register_in(conn, text, item_id, "L1", 1, "担当A", today=TODAY)
    assert db.get_movement(conn, mid)["日付"] == "2026-11-30"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2026-12-01", (2026, 12, 1)),
        ("2026/12/01", (2026, 12, 1)),
        ("20261201", (2026, 12, 1)),
        ("２０２６－１２－０１", (2026, 12, 1)),
        ("2026/02/30", (2026, 2, 30)),  # 実在するかは呼ぶ側で確かめる
        ("2026/1/1", None),
        ("2026.12.01", None),
        ("2026/12-01", None),
        ("261201", None),
        ("", None),
    ],
)
def test_日付の文字を分ける(text, expected):
    assert stock.split_date_text(text) == expected


def test_区切りなしの存在しない日付はエラー(conn, item_id):
    with pytest.raises(StockError, match="ありません"):
        stock.register_in(conn, "20260230", item_id, "L1", 1, "担当A", today=TODAY)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"date_value": "2026-12-03"}, "今日より後"),
        ({"date_value": "2026.12.01"}, "形"),
        ({"date_value": "2026-02-30"}, "ありません"),
        ({"date_value": ""}, "形"),
        ({"lot": "  "}, "ロット番号"),
        ({"qty": 0}, "数量"),
        ({"qty": "-1"}, "数量"),
        ({"qty": "2.5"}, "数量"),
        ({"qty": ""}, "数量"),
        ({"staff": " "}, "担当者"),
    ],
)
def test_入庫の入力チェック(conn, item_id, kwargs, message):
    args = {"date_value": DAY, "item_id": item_id, "lot": "L1", "qty": 1, "staff": "担当A"}
    args.update(kwargs)
    with pytest.raises(StockError, match=message):
        stock.register_in(conn, today=TODAY, **args)
    assert count_rows(conn) == 0


def test_使用停止の品目は入庫できない(conn, item_id):
    stock.stop_item(conn, item_id)
    with pytest.raises(StockError, match="使用停止"):
        put_in(conn, item_id, 1)


def test_無い品目は入庫できない(conn):
    with pytest.raises(StockError, match="品目がありません"):
        put_in(conn, 999, 1)


# ===== 出庫 =====

def test_出庫で在庫が減る(conn, item_id):
    put_in(conn, item_id, 5)
    mid = stock.register_out(conn, DAY, item_id, "L1", 5, "担当A", today=TODAY)
    assert db.get_movement(conn, mid)["増減数"] == -5
    assert db.get_lot_stock(conn, item_id, "L1") == 0


def test_在庫が足りないと出庫しない(conn, item_id):
    put_in(conn, item_id, 5)
    with pytest.raises(StockError, match="在庫が足りません"):
        stock.register_out(conn, DAY, item_id, "L1", 6, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 5


def test_在庫はロットごとに判定する(conn, item_id):
    put_in(conn, item_id, 5, lot="L1")
    with pytest.raises(StockError, match="在庫が足りません"):
        stock.register_out(conn, DAY, item_id, "L2", 1, "担当A", today=TODAY)


def test_使用停止の品目は出庫できない(conn, item_id):
    put_in(conn, item_id, 5)
    stock.stop_item(conn, item_id)
    with pytest.raises(StockError, match="使用停止"):
        stock.register_out(conn, DAY, item_id, "L1", 1, "担当A", today=TODAY)


# ===== 棚卸の調整 =====

def test_棚卸で差を登録する_減る(conn, item_id):
    put_in(conn, item_id, 10)
    mid = stock.register_adjust(conn, DAY, item_id, "L1", 7, "担当A", today=TODAY)
    row = db.get_movement(conn, mid)
    assert (row["区分"], row["増減数"]) == ("棚卸調整", -3)
    assert db.get_lot_stock(conn, item_id, "L1") == 7


def test_棚卸で差を登録する_増える(conn, item_id):
    put_in(conn, item_id, 10)
    stock.register_adjust(conn, DAY, item_id, "L1", "12", "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 12


def test_棚卸で0個と数えられる(conn, item_id):
    put_in(conn, item_id, 4)
    stock.register_adjust(conn, DAY, item_id, "L1", 0, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 0


def test_棚卸でまだ無いロットも登録できる(conn, item_id):
    stock.register_adjust(conn, DAY, item_id, "新ロット", 3, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "新ロット") == 3


def test_棚卸で差が0なら登録しない(conn, item_id):
    put_in(conn, item_id, 5)
    with pytest.raises(StockError, match="同じ数"):
        stock.register_adjust(conn, DAY, item_id, "L1", 5, "担当A", today=TODAY)
    assert count_rows(conn) == 1


def test_棚卸の数はマイナス不可(conn, item_id):
    with pytest.raises(StockError, match="数えた数"):
        stock.register_adjust(conn, DAY, item_id, "L1", -1, "担当A", today=TODAY)


def test_使用停止の品目は棚卸できない(conn, item_id):
    stock.stop_item(conn, item_id)
    with pytest.raises(StockError, match="使用停止"):
        stock.register_adjust(conn, DAY, item_id, "L1", 1, "担当A", today=TODAY)


# ===== 取消 =====

def test_取消で逆の数の行を足す(conn, item_id):
    mid = put_in(conn, item_id, 5)
    cid = stock.cancel(conn, mid, " 担当B ", "入力ミス", today=TODAY)
    row = db.get_movement(conn, cid)
    assert (row["区分"], row["増減数"], row["取消元ID"]) == ("取消", -5, mid)
    assert (row["日付"], row["担当者"], row["備考"]) == ("2026-12-02", "担当B", "入力ミス")
    assert (row["品目ID"], row["ロット番号"]) == (item_id, "L1")
    assert db.get_lot_stock(conn, item_id, "L1") == 0
    # 元の行は変わっていない
    original = db.get_movement(conn, mid)
    assert (original["区分"], original["増減数"]) == ("入庫", 5)


def test_出庫の取消で在庫が戻る(conn, item_id):
    put_in(conn, item_id, 5)
    out_id = stock.register_out(conn, DAY, item_id, "L1", 2, "担当A", today=TODAY)
    stock.cancel(conn, out_id, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 5


def test_棚卸調整も取り消せる(conn, item_id):
    put_in(conn, item_id, 5)
    adj = stock.register_adjust(conn, DAY, item_id, "L1", 8, "担当A", today=TODAY)
    stock.cancel(conn, adj, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 5


def test_取消済みの行はもう一度取り消せない(conn, item_id):
    mid = put_in(conn, item_id, 5)
    stock.cancel(conn, mid, "担当A", today=TODAY)
    with pytest.raises(StockError, match="すでに取り消されています"):
        stock.cancel(conn, mid, "担当A", today=TODAY)


def test_取消の行は取り消せない(conn, item_id):
    mid = put_in(conn, item_id, 5)
    cid = stock.cancel(conn, mid, "担当A", today=TODAY)
    with pytest.raises(StockError, match="取消の行は取り消せません"):
        stock.cancel(conn, cid, "担当A", today=TODAY)


def test_取消で在庫がマイナスになるなら取り消さない(conn, item_id):
    in_id = put_in(conn, item_id, 5)
    stock.register_out(conn, DAY, item_id, "L1", 3, "担当A", today=TODAY)
    with pytest.raises(StockError, match="マイナス"):
        stock.cancel(conn, in_id, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 2
    assert not db.is_cancelled(conn, in_id)


def test_無い行は取り消せない(conn):
    with pytest.raises(StockError, match="取り消す行がありません"):
        stock.cancel(conn, 999, "担当A", today=TODAY)


def test_取消には担当者が必要(conn, item_id):
    mid = put_in(conn, item_id, 5)
    with pytest.raises(StockError, match="担当者"):
        stock.cancel(conn, mid, "", today=TODAY)


def test_使用停止の品目でも取り消せる(conn, item_id):
    mid = put_in(conn, item_id, 5)
    stock.stop_item(conn, item_id)
    stock.cancel(conn, mid, "担当A", today=TODAY)
    assert db.get_lot_stock(conn, item_id, "L1") == 0


# ===== 下限の警告 =====

def test_下限の判定は品目ごとの合計で行う(conn, item_id):
    # item_id の下限は 10
    put_in(conn, item_id, 6, lot="L1")
    put_in(conn, item_id, 3, lot="L2")
    assert [r["品目ID"] for r in stock.items_below_limit(conn)] == [item_id]
    put_in(conn, item_id, 1, lot="L3")  # 合計 10 ＝ 下限 → 下回っていない
    assert stock.items_below_limit(conn) == []


def test_履歴が無い品目は在庫0として判定する(conn):
    a = stock.add_item(conn, "T-101", "テスト部品C", None, 1)
    stock.add_item(conn, "T-102", "テスト部品D", None, 0)  # 下限 0 は警告しない
    assert [r["品目ID"] for r in stock.items_below_limit(conn)] == [a]


def test_使用停止の品目は警告しない(conn, item_id):
    stock.stop_item(conn, item_id)
    assert stock.items_below_limit(conn) == []


# ===== DB が使用中のとき =====

def test_使用中なら登録せずDbBusyError(conn, db_path, item_id):
    other = db.connect(db_path, timeout=0.2)
    try:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(db.DbBusyError):
            stock.register_in(other, DAY, item_id, "L1", 1, "担当A", today=TODAY)
    finally:
        conn.execute("ROLLBACK")
        other.close()
    assert count_rows(conn) == 0


# ===== 品目コードの全角を半角にそろえる =====

def test_品目コードの全角は半角で保存する(conn):
    item = stock.add_item(conn, " Ｓ－００５ ", "部品", None, 0)
    assert db.get_item(conn, item)["品目コード"] == "S-005"


def test_全角のコードも重複になる(conn, item_id):
    with pytest.raises(StockError, match="すでに使われています"):
        stock.add_item(conn, "Ｔ－００１", "部品", None, 0)
    other = stock.add_item(conn, "T-002", "部品", None, 0)
    with pytest.raises(StockError, match="すでに使われています"):
        stock.update_item(conn, other, "Ｔ－００１", "部品", None, 0)


def test_品目コードを変更するときも半角にそろえる(conn, item_id):
    stock.update_item(conn, item_id, "Ｔ－１００", "部品", None, 0)
    assert db.get_item(conn, item_id)["品目コード"] == "T-100"
