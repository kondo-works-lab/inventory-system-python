"""tools/make_sample_data.py のテスト。DB は一時フォルダに作る。"""
from __future__ import annotations

import pytest

from app import db, search, stock
from conftest import TODAY
from tools import make_sample_data as sample


@pytest.fixture
def sample_db(tmp_path):
    path = tmp_path / "サンプル.db"
    counts = sample.make_sample_db(path, today=TODAY)
    conn = db.connect(path)
    yield path, counts, conn
    conn.close()


def test_品目と入出庫ができる(sample_db):
    _, counts, conn = sample_db
    assert counts["品目"] == sample.ITEM_COUNT
    assert 150 <= counts["入出庫"] <= 250  # 約200件


def test_すべての区分が入る(sample_db):
    _, _, conn = sample_db
    kinds = {r[0] for r in conn.execute('SELECT DISTINCT "区分" FROM "入出庫"')}
    assert kinds == {"入庫", "出庫", "棚卸調整", "取消"}


def test_在庫がマイナスのロットは無い(sample_db):
    _, _, conn = sample_db
    rows = search.list_stock(conn, include_zero=True)
    assert rows
    assert all(r["在庫数"] >= 0 for r in rows)


def test_日付は過去90日の範囲(sample_db):
    _, _, conn = sample_db
    first, last = conn.execute('SELECT MIN("日付"), MAX("日付") FROM "入出庫"').fetchone()
    assert first >= "2026-09-04"  # 2026-12-02 を含めて90日
    assert last <= TODAY.isoformat()


def test_使用停止と下限割れの品目がある(sample_db):
    _, _, conn = sample_db
    stopped = [r["品目コード"] for r in db.list_items(conn) if r["使用停止"]]
    assert stopped == ["S-010"]
    below = [r["品目コード"] for r in stock.items_below_limit(conn)]
    assert "S-009" in below


def test_名前は架空のものだけ(sample_db):
    _, _, conn = sample_db
    names = {r["品名"] for r in db.list_items(conn)}
    assert all(n.startswith("サンプル部品") for n in names)
    staff = {r[0] for r in conn.execute('SELECT DISTINCT "担当者" FROM "入出庫"')}
    assert staff <= set(sample.STAFF)


def test_DBファイルが既にあれば止めて変えない(tmp_path):
    path = tmp_path / "既存.db"
    path.write_bytes(b"dummy")
    with pytest.raises(sample.SampleDataError, match="既にある"):
        sample.make_sample_db(path, today=TODAY)
    assert path.read_bytes() == b"dummy"


def test_保存先のフォルダが無ければ止める(tmp_path):
    with pytest.raises(sample.SampleDataError, match="フォルダがありません"):
        sample.make_sample_db(tmp_path / "無い" / "a.db", today=TODAY)


def test_同じseedなら同じデータ(tmp_path):
    def dump(path):
        conn = db.connect(path)
        try:
            return conn.execute(
                'SELECT "日付", "区分", "品目ID", "ロット番号", "増減数", "取消元ID", "担当者" '
                'FROM "入出庫" ORDER BY "ID"'
            ).fetchall()
        finally:
            conn.close()

    sample.make_sample_db(tmp_path / "1.db", seed=5, today=TODAY)
    sample.make_sample_db(tmp_path / "2.db", seed=5, today=TODAY)
    sample.make_sample_db(tmp_path / "3.db", seed=6, today=TODAY)
    assert [tuple(r) for r in dump(tmp_path / "1.db")] == [tuple(r) for r in dump(tmp_path / "2.db")]
    assert [tuple(r) for r in dump(tmp_path / "1.db")] != [tuple(r) for r in dump(tmp_path / "3.db")]


def test_mainは成功で0_既にあれば1(tmp_path, capsys):
    path = tmp_path / "main.db"
    assert sample.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "作りました" in out
    assert "[DB]" in out and f"path = {path.resolve()}" in out
    assert sample.main([str(path)]) == 1
    assert "既にある" in capsys.readouterr().err
