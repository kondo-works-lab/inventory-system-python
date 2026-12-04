"""設定ファイル（config.ini）の読み込み。

config.ini は main.py と同じフォルダに置き、[DB] セクションの path に DB の場所を書く。
相対パスは config.ini のフォルダから見た位置として扱う。
"""
from __future__ import annotations

import configparser
from pathlib import Path

# ===== 設定値 =====
CONFIG_FILE_NAME = "config.ini"
CONFIG_ENCODING = "utf-8-sig"  # メモ帳で保存した BOM 付きも読めるようにする
SECTION_DB = "DB"
KEY_DB_PATH = "path"
APP_DIR = Path(__file__).resolve().parent.parent  # main.py のあるフォルダ
DEFAULT_CONFIG_PATH = APP_DIR / CONFIG_FILE_NAME


class ConfigError(Exception):
    """設定ファイルが読めない・書き方が違うときのエラー（メッセージは画面にそのまま出せる）。"""


def load_db_path(config_path: str | Path | None = None) -> Path:
    """設定ファイルを読み、DB ファイルの場所を返す。

    config_path を省略すると、main.py と同じフォルダの config.ini を読む。
    DB ファイルがあるかどうかは調べない（db.db_exists で調べる）。
    """
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not path.is_file():
        raise ConfigError(
            f"設定ファイルがありません：{path}\n"
            "config.ini.example をコピーして config.ini を作り、DB の場所を書いてください。"
        )

    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding=CONFIG_ENCODING) as f:
            parser.read_file(f)
    except (configparser.Error, UnicodeDecodeError) as e:
        raise ConfigError(f"設定ファイルの書き方が正しくありません：{path}\n{e}") from e

    if not parser.has_section(SECTION_DB):
        raise ConfigError(f"設定ファイルに [{SECTION_DB}] の行がありません：{path}")
    value = parser.get(SECTION_DB, KEY_DB_PATH, fallback="").strip()
    if not value:
        raise ConfigError(
            f"設定ファイルの [{SECTION_DB}] に {KEY_DB_PATH} = （DB の場所）がありません：{path}"
        )

    db_path = Path(value)
    if not db_path.is_absolute():
        db_path = path.parent / db_path
    return db_path
