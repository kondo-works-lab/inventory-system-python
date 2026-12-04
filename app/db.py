"""SQLite の DB を扱う（テーブル作成・読み書き）。

ここは SQL の実行だけを受け持つ。入力チェックや業務ルールは stock.py で行う。
「入出庫」の行を変更・削除する関数は作らない（直すときは取消の行を足す）。
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# ===== 設定値 =====
BUSY_TIMEOUT_SEC = 5  # 書き込みが重なったときに待つ秒数（仕様 6.7）
SCHEMA_VERSION = 1  # DB の版番号（PRAGMA user_version）
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
BUSY_MESSAGE = "DB が使用中です。少し待ってから、もう一度登録してください"

KIND_IN = "入庫"
KIND_OUT = "出庫"
KIND_ADJUST = "棚卸調整"
KIND_CANCEL = "取消"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS "品目" (
    "品目ID"     INTEGER PRIMARY KEY AUTOINCREMENT,
    "品目コード" TEXT    NOT NULL UNIQUE CHECK (trim("品目コード") <> ''),
    "品名"       TEXT    NOT NULL CHECK (trim("品名") <> ''),
    "単位"       TEXT,
    "下限"       INTEGER NOT NULL DEFAULT 0
                 CHECK (typeof("下限") = 'integer' AND "下限" >= 0),
    "使用停止"   INTEGER NOT NULL DEFAULT 0 CHECK ("使用停止" IN (0, 1))
);

CREATE TABLE IF NOT EXISTS "入出庫" (
    "ID"         INTEGER PRIMARY KEY AUTOINCREMENT,
    "日付"       TEXT    NOT NULL,
    "区分"       TEXT    NOT NULL CHECK ("区分" IN ('入庫', '出庫', '棚卸調整', '取消')),
    "品目ID"     INTEGER NOT NULL REFERENCES "品目" ("品目ID"),
    "ロット番号" TEXT    NOT NULL CHECK (trim("ロット番号") <> ''),
    "増減数"     INTEGER NOT NULL,
    "取消元ID"   INTEGER UNIQUE REFERENCES "入出庫" ("ID"),
    "担当者"     TEXT    NOT NULL CHECK (trim("担当者") <> ''),
    "備考"       TEXT,
    "登録日時"   TEXT    NOT NULL,
    CHECK (date("日付") IS NOT NULL AND date("日付") = "日付"),
    CHECK (datetime("登録日時") IS NOT NULL AND datetime("登録日時") = "登録日時"),
    CHECK (typeof("増減数") = 'integer' AND "増減数" <> 0),
    CHECK ("区分" <> '入庫' OR "増減数" > 0),
    CHECK ("区分" <> '出庫' OR "増減数" < 0),
    CHECK (("区分" = '取消') = ("取消元ID" IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS "idx_入出庫_品目ロット" ON "入出庫" ("品目ID", "ロット番号");
CREATE INDEX IF NOT EXISTS "idx_入出庫_日付" ON "入出庫" ("日付");

CREATE TRIGGER IF NOT EXISTS "入出庫_変更禁止" BEFORE UPDATE ON "入出庫"
BEGIN
    SELECT RAISE(ABORT, '入出庫の行は変更できません（取消の行を足してください）');
END;

CREATE TRIGGER IF NOT EXISTS "入出庫_削除禁止" BEFORE DELETE ON "入出庫"
BEGIN
    SELECT RAISE(ABORT, '入出庫の行は削除できません（取消の行を足してください）');
END;

CREATE TRIGGER IF NOT EXISTS "入出庫_取消チェック" BEFORE INSERT ON "入出庫"
WHEN NEW."区分" = '取消'
BEGIN
    SELECT RAISE(ABORT, '取消元の行が正しくありません')
    WHERE NOT EXISTS (
        SELECT 1 FROM "入出庫" AS m
        WHERE m."ID" = NEW."取消元ID"
          AND m."区分" <> '取消'
          AND m."品目ID" = NEW."品目ID"
          AND m."ロット番号" = NEW."ロット番号"
          AND m."増減数" = -NEW."増減数"
    );
END;

CREATE VIEW IF NOT EXISTS "在庫一覧" AS
SELECT h."品目ID", h."品目コード", h."品名", h."単位",
       t."ロット番号", SUM(t."増減数") AS "在庫数",
       h."下限", h."使用停止"
FROM "入出庫" AS t
JOIN "品目" AS h ON h."品目ID" = t."品目ID"
GROUP BY t."品目ID", t."ロット番号";

CREATE VIEW IF NOT EXISTS "品目別在庫" AS
SELECT h."品目ID", h."品目コード", h."品名", h."単位", h."下限",
       COALESCE(SUM(t."増減数"), 0) AS "在庫合計", h."使用停止",
       CASE WHEN h."使用停止" = 0 AND COALESCE(SUM(t."増減数"), 0) < h."下限"
            THEN 1 ELSE 0 END AS "下限割れ"
FROM "品目" AS h LEFT JOIN "入出庫" AS t ON t."品目ID" = h."品目ID"
GROUP BY h."品目ID";
"""


class DbError(Exception):
    """DB を開けない・版が違うなどのエラー（メッセージは画面にそのまま出せる）。"""


class DbBusyError(DbError):
    """ほかの人が書き込み中で、待っても書き込めなかったときのエラー。"""


# ===== 接続・テーブル作成 =====

def db_exists(db_path: str | Path) -> bool:
    """DB ファイルがあるかを返す。"""
    return Path(db_path).is_file()


def connect(
    db_path: str | Path, *, create: bool = False, timeout: float = BUSY_TIMEOUT_SEC
) -> sqlite3.Connection:
    """DB に接続する。

    create=False のときは、ファイルが無ければ DbError にする（間違った場所に空の DB を作らないため）。
    共有フォルダ（\\\\サーバー\\共有\\…）でも開けるよう、URI 形式は使わない。
    トランザクションは transaction() で自分で始めるので、自動の開始はしない（isolation_level=None）。
    """
    path = Path(db_path)
    if not create and not path.is_file():
        raise DbError(f"DB ファイルがありません：{path}")
    try:
        conn = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    except sqlite3.Error as e:
        raise DbError(f"DB を開けません：{path}\n{e}") from e
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = DELETE")  # 共有フォルダで不安定なため WAL は使わない
    except sqlite3.OperationalError as e:
        conn.close()
        if _is_busy(e):
            raise DbBusyError(BUSY_MESSAGE) from e
        raise DbError(f"DB を開けません：{path}\n{e}") from e
    return conn


def get_schema_version(conn: sqlite3.Connection) -> int:
    """DB の版番号（PRAGMA user_version）を返す。作ったばかりの DB は 0。"""
    return conn.execute("PRAGMA user_version").fetchone()[0]


def init_db(conn: sqlite3.Connection) -> None:
    """テーブル・ビュー・トリガー・インデックスが無ければ作る。何度呼んでもよい。"""
    version = get_schema_version(conn)
    if version not in (0, SCHEMA_VERSION):
        raise DbError(
            f"DB の版（{version}）がこのアプリ（{SCHEMA_VERSION}）と合わないため開けません。"
        )
    script = f"BEGIN IMMEDIATE;\n{SCHEMA_SQL}\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
    try:
        conn.executescript(script)
    except sqlite3.Error as e:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if isinstance(e, sqlite3.OperationalError) and _is_busy(e):
            raise DbBusyError(BUSY_MESSAGE) from e
        raise


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """書き込み用のトランザクション。成功ならコミット、例外ならロールバックする。

    BEGIN IMMEDIATE で始めるので、中で読んだ在庫数はコミットまでほかの人に変えられない。
    ほかの人が書き込み中で timeout 秒待っても始められなければ DbBusyError にする。
    """
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        if _is_busy(e):
            raise DbBusyError(BUSY_MESSAGE) from e
        raise
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException as e:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if isinstance(e, sqlite3.OperationalError) and _is_busy(e):
            raise DbBusyError(BUSY_MESSAGE) from e
        raise


def now_text() -> str:
    """登録日時に入れる今の日時（PC の時刻）を返す。"""
    return datetime.now().strftime(DATETIME_FORMAT)


def _is_busy(error: sqlite3.OperationalError) -> bool:
    """ほかの人が使用中で失敗したエラーかを返す。"""
    code = getattr(error, "sqlite_errorcode", None)
    return code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or "locked" in str(error)


# ===== 品目 =====

def insert_item(
    conn: sqlite3.Connection, code: str, name: str, unit: str | None, lower_limit: int
) -> int:
    """品目を1行足し、品目ID を返す。"""
    cur = conn.execute(
        'INSERT INTO "品目" ("品目コード", "品名", "単位", "下限") VALUES (?, ?, ?, ?)',
        (code, name, unit, lower_limit),
    )
    return cur.lastrowid


def update_item(
    conn: sqlite3.Connection,
    item_id: int,
    code: str,
    name: str,
    unit: str | None,
    lower_limit: int,
) -> None:
    """品目のコード・品名・単位・下限を書き換える。"""
    conn.execute(
        'UPDATE "品目" SET "品目コード" = ?, "品名" = ?, "単位" = ?, "下限" = ? '
        'WHERE "品目ID" = ?',
        (code, name, unit, lower_limit, item_id),
    )


def set_item_stopped(conn: sqlite3.Connection, item_id: int, stopped: bool) -> None:
    """品目の使用停止を設定する（True で使用停止、False で解除）。"""
    conn.execute(
        'UPDATE "品目" SET "使用停止" = ? WHERE "品目ID" = ?', (1 if stopped else 0, item_id)
    )


def get_item(conn: sqlite3.Connection, item_id: int) -> sqlite3.Row | None:
    """品目ID で品目を1行返す。無ければ None。"""
    return conn.execute('SELECT * FROM "品目" WHERE "品目ID" = ?', (item_id,)).fetchone()


def get_item_by_code(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    """品目コードで品目を1行返す。無ければ None。"""
    return conn.execute('SELECT * FROM "品目" WHERE "品目コード" = ?', (code,)).fetchone()


def list_items(conn: sqlite3.Connection, include_stopped: bool = True) -> list[sqlite3.Row]:
    """品目を品目コード順に返す。include_stopped=False なら使用停止の品目を除く。"""
    sql = 'SELECT * FROM "品目"'
    if not include_stopped:
        sql += ' WHERE "使用停止" = 0'
    sql += ' ORDER BY "品目コード"'
    return conn.execute(sql).fetchall()


# ===== 入出庫 =====

def insert_movement(
    conn: sqlite3.Connection,
    date_text: str,
    kind: str,
    item_id: int,
    lot: str,
    delta: int,
    staff: str,
    note: str | None,
    cancel_of: int | None = None,
) -> int:
    """入出庫を1行足し、ID を返す。登録日時は今の日時を入れる。"""
    cur = conn.execute(
        'INSERT INTO "入出庫" ("日付", "区分", "品目ID", "ロット番号", "増減数", '
        '"取消元ID", "担当者", "備考", "登録日時") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (date_text, kind, item_id, lot, delta, cancel_of, staff, note, now_text()),
    )
    return cur.lastrowid


def get_movement(conn: sqlite3.Connection, movement_id: int) -> sqlite3.Row | None:
    """ID で入出庫を1行返す。無ければ None。"""
    return conn.execute('SELECT * FROM "入出庫" WHERE "ID" = ?', (movement_id,)).fetchone()


def is_cancelled(conn: sqlite3.Connection, movement_id: int) -> bool:
    """その行がすでに取り消されているか（取消の行から指されているか）を返す。"""
    row = conn.execute(
        'SELECT 1 FROM "入出庫" WHERE "取消元ID" = ?', (movement_id,)
    ).fetchone()
    return row is not None


def count_movements(conn: sqlite3.Connection, item_id: int) -> int:
    """その品目の入出庫の行数を返す（取消の行も数える）。"""
    row = conn.execute(
        'SELECT COUNT(*) FROM "入出庫" WHERE "品目ID" = ?', (item_id,)
    ).fetchone()
    return row[0]


# ===== 在庫 =====

def get_lot_stock(conn: sqlite3.Connection, item_id: int, lot: str) -> int:
    """品目＋ロットの今の在庫数（増減数の合計）を返す。履歴が無ければ 0。"""
    row = conn.execute(
        'SELECT COALESCE(SUM("増減数"), 0) FROM "入出庫" '
        'WHERE "品目ID" = ? AND "ロット番号" = ?',
        (item_id, lot),
    ).fetchone()
    return row[0]


def list_stock(conn: sqlite3.Connection, include_zero: bool = False) -> list[sqlite3.Row]:
    """ビュー「在庫一覧」を品目コード・ロット番号順に返す。include_zero=False なら在庫 0 を除く。"""
    sql = 'SELECT * FROM "在庫一覧"'
    if not include_zero:
        sql += ' WHERE "在庫数" <> 0'
    sql += ' ORDER BY "品目コード", "ロット番号"'
    return conn.execute(sql).fetchall()


def list_item_totals(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """品目ごとの合計在庫数（全ロット）と下限割れ（0／1）を品目コード順に返す。

    ビュー「品目別在庫」から読む。履歴が無い品目は 0。使用停止の品目は下限割れにしない。
    """
    return conn.execute(
        'SELECT "品目ID", "品目コード", "品名", "単位", "下限", "使用停止", '
        '"在庫合計" AS "合計", "下限割れ" '
        'FROM "品目別在庫" ORDER BY "品目コード"'
    ).fetchall()
