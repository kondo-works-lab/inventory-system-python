"""db.py のテスト（テーブル定義・制約・トリガー・トランザクション）。"""
from __future__ import annotations

import re
import sqlite3

import pytest

from app import db

NOW = "2026-12-01 10:00:00"


def raw_insert(conn, **values):
    """制約を確かめるため、チェックを通さずに「入出庫」へ1行足す。"""
    row = {
        "日付": "2026-12-01",
        "区分": "入庫",
        "品目ID": 1,
        "ロット番号": "L1",
        "増減数": 5,
        "取消元ID": None,
        "担当者": "担当A",
        "備考": None,
        "登録日時": NOW,
    }
    row.update(values)
    cols = ", ".join(f'"{c}"' for c in row)
    marks = ", ".join("?" for _ in row)
    cur = conn.execute(f'INSERT INTO "入出庫" ({cols}) VALUES ({marks})', tuple(row.values()))
    return cur.lastrowid


@pytest.fixture
def item(conn):
    return db.insert_item(conn, "T-001", "テスト部品A", "個", 10)


# ===== 接続・テーブル作成 =====

def test_テーブルとビューができる(conn):
    names = {
        r["name"]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")
    }
    assert {"品目", "入出庫", "在庫一覧", "品目別在庫"} <= names
    assert db.get_schema_version(conn) == db.SCHEMA_VERSION


def test_init_dbは何度呼んでもよい(conn, item):
    db.init_db(conn)
    db.init_db(conn)
    assert db.get_item(conn, item)["品名"] == "テスト部品A"


def test_知らない版のDBは開かない(conn):
    conn.execute("PRAGMA user_version = 99")
    with pytest.raises(db.DbError, match="版"):
        db.init_db(conn)


def test_ファイルが無ければcreateなしでは開かない(tmp_path):
    path = tmp_path / "無い.db"
    assert not db.db_exists(path)
    with pytest.raises(db.DbError, match="ありません"):
        db.connect(path)
    assert not path.exists()


def test_createありなら新しく作る(tmp_path):
    path = tmp_path / "新規.db"
    db.connect(path, create=True).close()
    assert db.db_exists(path)


def test_WALモードを使わない(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_外部キーが有効(conn):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_登録日時の形(conn):
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", db.now_text())


# ===== 品目の制約 =====

@pytest.mark.parametrize(
    "code, name, limit",
    [("", "品名", 0), ("  ", "品名", 0), ("C1", "", 0), ("C1", "品名", -1), ("C1", "品名", 1.5)],
)
def test_品目のCHECK制約(conn, code, name, limit):
    with pytest.raises(sqlite3.IntegrityError):
        db.insert_item(conn, code, name, None, limit)


def test_品目コードは一意(conn, item):
    with pytest.raises(sqlite3.IntegrityError):
        db.insert_item(conn, "T-001", "別の品名", None, 0)


def test_使用停止は0か1(conn, item):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute('UPDATE "品目" SET "使用停止" = 2 WHERE "品目ID" = ?', (item,))


# ===== 入出庫の制約 =====

def test_正しい行は入る(conn, item):
    assert raw_insert(conn, 品目ID=item) > 0


@pytest.mark.parametrize(
    "values",
    [
        {"日付": "2026/12/01"},
        {"日付": "2026-02-30"},
        {"日付": "2026-1-1"},
        {"区分": "返品"},
        {"ロット番号": " "},
        {"担当者": ""},
        {"増減数": 0},
        {"増減数": 1.5},
        {"区分": "入庫", "増減数": -1},
        {"区分": "出庫", "増減数": 1},
        {"登録日時": "2026-12-01"},
        {"区分": "取消"},  # 取消元ID が無い
    ],
)
def test_入出庫のCHECK制約(conn, item, values):
    with pytest.raises(sqlite3.IntegrityError):
        raw_insert(conn, 品目ID=item, **values)


def test_取消以外に取消元IDは入れられない(conn, item):
    first = raw_insert(conn, 品目ID=item)
    with pytest.raises(sqlite3.IntegrityError):
        raw_insert(conn, 品目ID=item, 区分="出庫", 増減数=-5, 取消元ID=first)


def test_無い品目IDは入れられない(conn):
    with pytest.raises(sqlite3.IntegrityError):
        raw_insert(conn, 品目ID=999)


# ===== トリガー =====

def test_入出庫は変更できない(conn, item):
    mid = raw_insert(conn, 品目ID=item)
    with pytest.raises(sqlite3.IntegrityError, match="変更できません"):
        conn.execute('UPDATE "入出庫" SET "増減数" = 100 WHERE "ID" = ?', (mid,))


def test_入出庫は削除できない(conn, item):
    mid = raw_insert(conn, 品目ID=item)
    with pytest.raises(sqlite3.IntegrityError, match="削除できません"):
        conn.execute('DELETE FROM "入出庫" WHERE "ID" = ?', (mid,))


def test_取消は逆の数でないと入らない(conn, item):
    mid = raw_insert(conn, 品目ID=item, 増減数=5)
    with pytest.raises(sqlite3.IntegrityError, match="取消元"):
        raw_insert(conn, 品目ID=item, 区分="取消", 増減数=-3, 取消元ID=mid)


def test_取消は同じロットでないと入らない(conn, item):
    mid = raw_insert(conn, 品目ID=item, 増減数=5)
    with pytest.raises(sqlite3.IntegrityError, match="取消元"):
        raw_insert(conn, 品目ID=item, ロット番号="L2", 区分="取消", 増減数=-5, 取消元ID=mid)


def test_取消の行の取消は入らない(conn, item):
    mid = raw_insert(conn, 品目ID=item, 増減数=5)
    cid = raw_insert(conn, 品目ID=item, 区分="取消", 増減数=-5, 取消元ID=mid)
    with pytest.raises(sqlite3.IntegrityError, match="取消元"):
        raw_insert(conn, 品目ID=item, 区分="取消", 増減数=5, 取消元ID=cid)


def test_同じ行は2回取り消せない(conn, item):
    mid = raw_insert(conn, 品目ID=item, 増減数=5)
    raw_insert(conn, 品目ID=item, 区分="取消", 増減数=-5, 取消元ID=mid)
    assert db.is_cancelled(conn, mid)
    with pytest.raises(sqlite3.IntegrityError):
        raw_insert(conn, 品目ID=item, 区分="取消", 増減数=-5, 取消元ID=mid)


# ===== 在庫の計算 =====

def test_ビューは品目とロットごとに合計する(conn, item):
    raw_insert(conn, 品目ID=item, ロット番号="L1", 増減数=10)
    raw_insert(conn, 品目ID=item, ロット番号="L1", 区分="出庫", 増減数=-3)
    raw_insert(conn, 品目ID=item, ロット番号="L2", 増減数=4)
    raw_insert(conn, 品目ID=item, ロット番号="L2", 区分="出庫", 増減数=-4)
    assert db.get_lot_stock(conn, item, "L1") == 7
    assert db.get_lot_stock(conn, item, "L2") == 0
    assert db.get_lot_stock(conn, item, "無いロット") == 0

    rows = db.list_stock(conn)
    assert [(r["ロット番号"], r["在庫数"]) for r in rows] == [("L1", 7)]
    rows = db.list_stock(conn, include_zero=True)
    assert [(r["ロット番号"], r["在庫数"]) for r in rows] == [("L1", 7), ("L2", 0)]
    assert rows[0]["品目コード"] == "T-001"


def test_品目ごとの合計は履歴が無い品目も0で出る(conn, item):
    other = db.insert_item(conn, "T-002", "テスト部品B", None, 0)
    raw_insert(conn, 品目ID=item, ロット番号="L1", 増減数=3)
    raw_insert(conn, 品目ID=item, ロット番号="L2", 増減数=4)
    totals = {r["品目ID"]: r["合計"] for r in db.list_item_totals(conn)}
    assert totals == {item: 7, other: 0}


# ===== トランザクション =====

def test_例外が出たらロールバックする(conn, item):
    with pytest.raises(RuntimeError):
        with db.transaction(conn):
            raw_insert(conn, 品目ID=item)
            raise RuntimeError("テスト用")
    assert conn.execute('SELECT COUNT(*) FROM "入出庫"').fetchone()[0] == 0
    assert not conn.in_transaction


def test_成功したらコミットする(conn, db_path, item):
    with db.transaction(conn):
        raw_insert(conn, 品目ID=item)
    other = db.connect(db_path)
    try:
        assert other.execute('SELECT COUNT(*) FROM "入出庫"').fetchone()[0] == 1
    finally:
        other.close()


def test_ほかの人が書き込み中ならDbBusyError(conn, db_path):
    other = db.connect(db_path, timeout=0.2)
    try:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(db.DbBusyError, match="DB が使用中です"):
            with db.transaction(other):
                pass
    finally:
        conn.execute("ROLLBACK")
        other.close()


def test_品目の入出庫の行数(conn, item):
    assert db.count_movements(conn, item) == 0
    db.insert_movement(conn, "2026-12-01", db.KIND_IN, item, "L1", 3, "担当A", None)
    db.insert_movement(conn, "2026-12-01", db.KIND_OUT, item, "L1", -1, "担当A", None)
    assert db.count_movements(conn, item) == 2


# ===== ビュー「品目別在庫」 =====

def test_品目別在庫の合計と下限割れ(conn):
    a = db.insert_item(conn, "T-001", "部品A", "個", 10)  # 合計 5 ＜ 下限 10 → 下限割れ
    b = db.insert_item(conn, "T-002", "部品B", "個", 3)   # 合計 3 ＝ 下限 → 下限割れではない
    c = db.insert_item(conn, "T-003", "部品C", "個", 1)   # 履歴なし（0 ＜ 1）→ 下限割れ
    d = db.insert_item(conn, "T-004", "部品D", "個", 99)  # 使用停止 → 下限割れにしない
    db.set_item_stopped(conn, d, True)
    db.insert_movement(conn, "2026-12-01", db.KIND_IN, a, "L1", 3, "担当A", None)
    db.insert_movement(conn, "2026-12-01", db.KIND_IN, a, "L2", 2, "担当A", None)
    db.insert_movement(conn, "2026-12-01", db.KIND_IN, b, "L1", 3, "担当A", None)
    rows = {
        r["品目コード"]: (r["在庫合計"], r["下限割れ"])
        for r in conn.execute('SELECT * FROM "品目別在庫"')
    }
    assert rows == {"T-001": (5, 1), "T-002": (3, 0), "T-003": (0, 1), "T-004": (0, 0)}
    assert [r["品目コード"] for r in db.list_item_totals(conn)] == ["T-001", "T-002", "T-003", "T-004"]
    assert [r["合計"] for r in db.list_item_totals(conn)] == [5, 3, 0, 0]


def test_ビューが無い前の作りのDBにもinit_dbで足される(conn):
    conn.execute('DROP VIEW "品目別在庫"')
    db.init_db(conn)
    assert conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'view' AND name = '品目別在庫'"
    ).fetchone() is not None

