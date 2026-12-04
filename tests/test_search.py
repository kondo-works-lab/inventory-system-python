"""search.py のテスト。"""
from __future__ import annotations

from datetime import date

import pytest

from app import search, stock
from app.search import SearchError
from conftest import TODAY


@pytest.fixture
def data(conn):
    """架空の品目2つと入出庫を作り、ID をまとめて返す。"""
    a = stock.add_item(conn, "T-001", "テスト部品A", "個", 10)
    b = stock.add_item(conn, "X-100", "サンプル材料B", "kg", 0)
    ids = {}
    ids["a_in"] = stock.register_in(conn, "2026-11-01", a, "LOT-001", 5, "担当A", today=TODAY)
    ids["a_out"] = stock.register_out(conn, "2026-11-10", a, "LOT-001", 2, "担当A", today=TODAY)
    ids["b_in"] = stock.register_in(conn, "2026-11-10", b, "R_50%", 8, "担当B", today=TODAY)
    ids["b_adj"] = stock.register_adjust(conn, "2026-11-20", b, "R_50%", 7, "担当B", today=TODAY)
    ids["b_in2"] = stock.register_in(conn, "2026-11-25", b, "R150", 3, "担当B", today=TODAY)
    ids["cancel"] = stock.cancel(conn, ids["a_out"], "担当A", today=TODAY)  # 日付 2026-12-02
    return {"a": a, "b": b, **ids}


def ids_of(rows):
    return [r["ID"] for r in rows]


def test_条件なしなら全件を新しい順に返す(conn, data):
    rows = search.search_movements(conn)
    assert ids_of(rows) == [
        data["cancel"], data["b_in2"], data["b_adj"], data["b_in"], data["a_out"], data["a_in"]
    ]


def test_同じ日付はIDの大きい順(conn, data):
    rows = search.search_movements(conn, date_from="2026-11-10", date_to="2026-11-10")
    assert ids_of(rows) == [data["b_in"], data["a_out"]]


def test_日付の範囲は両端を含む(conn, data):
    rows = search.search_movements(conn, date_from="2026-11-10", date_to="2026-11-20")
    assert set(ids_of(rows)) == {data["a_out"], data["b_in"], data["b_adj"]}


def test_開始日だけ_終了日だけ(conn, data):
    assert set(ids_of(search.search_movements(conn, date_from="2026-11-25"))) == {
        data["b_in2"], data["cancel"]
    }
    assert ids_of(search.search_movements(conn, date_to=date(2026, 11, 1))) == [data["a_in"]]


def test_未来の日付も条件にできる(conn, data):
    assert search.search_movements(conn, date_from="2027-01-01") == []


def test_ロット番号の部分一致(conn, data):
    rows = search.search_movements(conn, lot="lot-0")  # 英字の大文字・小文字は区別しない
    assert set(ids_of(rows)) == {data["a_in"], data["a_out"], data["cancel"]}


def test_パーセントとアンダーバーはふつうの文字として探す(conn, data):
    assert set(ids_of(search.search_movements(conn, lot="_50%"))) == {data["b_in"], data["b_adj"]}
    # 「_」が任意の1文字として扱われると R150 も当たってしまう
    assert data["b_in2"] not in ids_of(search.search_movements(conn, lot="R_5"))


def test_品名の部分一致(conn, data):
    rows = search.search_movements(conn, item_name="材料")
    assert set(ids_of(rows)) == {data["b_in"], data["b_adj"], data["b_in2"]}


def test_品目コードでも探せる(conn, data):
    rows = search.search_movements(conn, item_name="t-00")
    assert set(ids_of(rows)) == {data["a_in"], data["a_out"], data["cancel"]}


@pytest.mark.parametrize("kind", [None, "", "  ", "すべて"])
def test_区分なし_すべては条件にしない(conn, data, kind):
    assert len(search.search_movements(conn, kind=kind)) == 6


def test_区分で絞る(conn, data):
    assert ids_of(search.search_movements(conn, kind="棚卸調整")) == [data["b_adj"]]
    assert ids_of(search.search_movements(conn, kind="取消")) == [data["cancel"]]


def test_条件を組み合わせる(conn, data):
    rows = search.search_movements(
        conn, date_from="2026-11-01", date_to="2026-11-30", item_name="部品", kind="出庫"
    )
    assert ids_of(rows) == [data["a_out"]]


def test_空白だけの条件は条件にしない(conn, data):
    assert len(search.search_movements(conn, date_from=" ", lot=" ", item_name=" ")) == 6


def test_結果の列と取消済み(conn, data):
    rows = {r["ID"]: r for r in search.search_movements(conn)}
    out = rows[data["a_out"]]
    assert (out["品目コード"], out["品名"], out["単位"], out["増減数"]) == ("T-001", "テスト部品A", "個", -2)
    assert out["取消済み"] == 1
    assert rows[data["a_in"]]["取消済み"] == 0
    cancel_row = rows[data["cancel"]]
    assert (cancel_row["区分"], cancel_row["取消元ID"], cancel_row["取消済み"]) == ("取消", data["a_out"], 0)


@pytest.mark.parametrize(
    "date_from, date_to",
    [
        ("2026/11/10", "2026/11/20"),
        ("20261110", "20261120"),
        ("２０２６／１１／１０", "２０２６１１２０"),
    ],
)
def test_日付の条件は3つの形と全角で入力できる(conn, data, date_from, date_to):
    expected = ids_of(search.search_movements(conn, date_from="2026-11-10", date_to="2026-11-20"))
    assert ids_of(search.search_movements(conn, date_from=date_from, date_to=date_to)) == expected


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"date_from": "2026.11.01"}, "開始日"),
        ({"date_to": "2026/1/1"}, "終了日"),
        ({"date_to": "2026-13-01"}, "終了日"),
        ({"date_from": "2026-11-30", "date_to": "2026-11-01"}, "開始日が終了日より後"),
        ({"kind": "返品"}, "区分"),
    ],
)
def test_条件の入力チェック(conn, data, kwargs, message):
    with pytest.raises(SearchError, match=message):
        search.search_movements(conn, **kwargs)


# ===== 在庫一覧 =====

def test_在庫一覧に品目合計と下限割れを付ける(conn, data):
    rows = search.list_stock(conn)
    summary = [(r["品目コード"], r["ロット番号"], r["在庫数"], r["品目合計"], r["下限割れ"]) for r in rows]
    # T-001：LOT-001 は 5（出庫 2 を取消済み）、下限 10 → 下限割れ
    # X-100：R150 は 3、R_50% は 7、合計 10、下限 0
    assert summary == [
        ("T-001", "LOT-001", 5, 5, True),
        ("X-100", "R150", 3, 10, False),
        ("X-100", "R_50%", 7, 10, False),
    ]


def test_在庫一覧の在庫0のロット(conn, data):
    stock.register_out(conn, "2026-12-01", data["b"], "R150", 3, "担当B", today=TODAY)
    assert "R150" not in [r["ロット番号"] for r in search.list_stock(conn)]
    rows = search.list_stock(conn, include_zero=True)
    assert ("R150", 0) in [(r["ロット番号"], r["在庫数"]) for r in rows]


def test_使用停止の品目も在庫一覧に出るが下限割れにしない(conn, data):
    stock.stop_item(conn, data["a"])
    rows = [r for r in search.list_stock(conn) if r["品目コード"] == "T-001"]
    assert len(rows) == 1
    assert rows[0]["使用停止"] == 1
    assert rows[0]["下限割れ"] is False
