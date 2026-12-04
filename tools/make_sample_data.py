"""動作確認・デモ用の架空データの DB を作る。

使い方：
    .venv\\Scripts\\python tools\\make_sample_data.py DBファイルの場所 [--seed 数字]

本番の DB に上書きしないよう、DB ファイルが既にあれば止める。
名前はすべて架空（サンプル部品A・担当者1 など）。登録は stock.py の関数で行う。
"""
from __future__ import annotations

import argparse
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

# tools/ から直接動かしても app パッケージを読めるようにする
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, stock  # noqa: E402

# ===== 設定値 =====
DEFAULT_SEED = 1
DAYS = 90  # 今日を含めて何日分の履歴を作るか
EVENTS_PER_DAY = (1, 2, 2, 3)  # 1日の登録件数（この中からランダムに選ぶ）
RATE_IN = 0.40  # 入庫の割合
RATE_ADJUST = 0.05  # 棚卸調整の割合（残りは出庫）
IN_QTY = (10, 50)  # 入庫の数量の範囲
OUT_QTY_MAX = 15  # 出庫の数量の上限
ADJUST_DIFF_MAX = 3  # 棚卸の差の上限
CANCEL_COUNT = 4  # 最後に取り消す件数（取り消せないものは飛ばす）
STAFF = ("担当者1", "担当者2", "担当者3")
UNITS = ("個", "箱", "本", "kg")
ITEM_COUNT = 10
LOWER_LIMITS = (20, 10, 30, 0, 15, 25, 10, 5, 20, 10)  # 品目ごとの下限
BELOW_LIMIT_ITEM = 9  # 下限割れにする品目（S-009）
STOPPED_ITEM = 10  # 使用停止にする品目（S-010）
CANCEL_NOTE = "入力ミスのため取消（架空データ）"


class SampleDataError(Exception):
    """架空データを作れないときのエラー。"""


def item_code(no: int) -> str:
    """品目番号（1 から）から品目コードを作る。"""
    return f"S-{no:03d}"


def make_sample_db(db_path: str | Path, seed: int = DEFAULT_SEED, today: date | None = None) -> dict:
    """新しい DB を作って架空データを入れ、件数を返す。DB ファイルが既にあれば止める。"""
    path = Path(db_path)
    if db.db_exists(path) or path.exists():
        raise SampleDataError(f"DB ファイルが既にあるため止めました：{path}")
    if not path.parent.is_dir():
        raise SampleDataError(f"保存先のフォルダがありません：{path.parent}")
    today = today or date.today()
    rng = random.Random(seed)

    conn = db.connect(path, create=True)
    try:
        db.init_db(conn)
        item_ids = _add_items(conn)
        movement_ids = _add_movements(conn, rng, item_ids, today)
        _cancel_some(conn, rng, movement_ids, today)
        _finish_items(conn, item_ids)
        return {
            "品目": conn.execute('SELECT COUNT(*) FROM "品目"').fetchone()[0],
            "入出庫": conn.execute('SELECT COUNT(*) FROM "入出庫"').fetchone()[0],
        }
    finally:
        conn.close()


def _add_items(conn: sqlite3.Connection) -> dict[int, int]:
    """架空の品目を登録し、{品目番号: 品目ID} を返す。"""
    item_ids = {}
    for no in range(1, ITEM_COUNT + 1):
        name = f"サンプル部品{chr(ord('A') + no - 1)}"
        unit = UNITS[(no - 1) % len(UNITS)]
        item_ids[no] = stock.add_item(conn, item_code(no), name, unit, LOWER_LIMITS[no - 1])
    return item_ids


def _add_movements(
    conn: sqlite3.Connection, rng: random.Random, item_ids: dict[int, int], today: date
) -> list[int]:
    """日付を古い順に進めながら、入庫・出庫・棚卸調整を登録する。登録した ID を返す。"""
    lots: dict[int, list[str]] = {no: [] for no in item_ids}
    lot_seq: dict[tuple[int, date], int] = {}
    ids: list[int] = []
    start = today - timedelta(days=DAYS - 1)
    for offset in range(DAYS):
        day = start + timedelta(days=offset)
        for _ in range(rng.choice(EVENTS_PER_DAY)):
            no = rng.choice(list(item_ids))
            iid = item_ids[no]
            staff = rng.choice(STAFF)
            in_stock = [lot for lot in lots[no] if db.get_lot_stock(conn, iid, lot) > 0]
            roll = rng.random()
            if roll < RATE_IN or not in_stock:
                seq = lot_seq.get((no, day), 0) + 1
                lot_seq[(no, day)] = seq
                lot = f"L{day:%y%m%d}-{no:02d}-{seq}"
                lots[no].append(lot)
                qty = rng.randint(*IN_QTY)
                ids.append(stock.register_in(conn, day, iid, lot, qty, staff, today=today))
            elif roll < RATE_IN + RATE_ADJUST:
                lot = rng.choice(in_stock)
                current = db.get_lot_stock(conn, iid, lot)
                diff = rng.choice([d for d in range(-ADJUST_DIFF_MAX, ADJUST_DIFF_MAX + 1) if d])
                counted = max(current + diff, 0)
                if counted == current:
                    continue
                ids.append(
                    stock.register_adjust(conn, day, iid, lot, counted, staff, "定期棚卸", today=today)
                )
            else:
                lot = rng.choice(in_stock)
                current = db.get_lot_stock(conn, iid, lot)
                qty = rng.randint(1, min(current, OUT_QTY_MAX))
                ids.append(stock.register_out(conn, day, iid, lot, qty, staff, today=today))
    return ids


def _cancel_some(
    conn: sqlite3.Connection, rng: random.Random, movement_ids: list[int], today: date
) -> None:
    """登録した行の中から数件を取り消す。取り消せない行（在庫がマイナスになる等）は飛ばす。"""
    candidates = movement_ids[:]
    rng.shuffle(candidates)
    done = 0
    for mid in candidates:
        if done >= CANCEL_COUNT:
            break
        try:
            stock.cancel(conn, mid, rng.choice(STAFF), CANCEL_NOTE, today=today)
        except stock.StockError:
            continue
        done += 1


def _finish_items(conn: sqlite3.Connection, item_ids: dict[int, int]) -> None:
    """下限割れの品目の下限を合計より大きくし、使用停止の品目を停止する。"""
    below_id = item_ids[BELOW_LIMIT_ITEM]
    item = db.get_item(conn, below_id)
    total = next(r["合計"] for r in db.list_item_totals(conn) if r["品目ID"] == below_id)
    stock.update_item(conn, below_id, item["品目コード"], item["品名"], item["単位"], total + 10)
    stock.stop_item(conn, item_ids[STOPPED_ITEM])


def main(argv: list[str] | None = None) -> int:
    """コマンドから動かす。成功なら 0、失敗なら 1 を返す。"""
    parser = argparse.ArgumentParser(description="動作確認・デモ用の架空データの DB を作ります。")
    parser.add_argument("db_path", help="作る DB ファイルの場所（既にあれば止めます）")
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help=f"乱数の種（省略時 {DEFAULT_SEED}）"
    )
    args = parser.parse_args(argv)

    path = Path(args.db_path).resolve()
    try:
        counts = make_sample_db(path, seed=args.seed)
    except (SampleDataError, db.DbError, stock.StockError, sqlite3.Error, OSError) as e:
        print(f"エラー：{e}", file=sys.stderr)
        return 1

    print(f"架空データの DB を作りました：{path}")
    print(f"  品目：{counts['品目']} 件　入出庫：{counts['入出庫']} 件")
    print("この DB で画面を確かめるときは、config.ini を次のように書いてください。")
    print("[DB]")
    print(f"path = {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
