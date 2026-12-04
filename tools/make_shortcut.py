"""黒い画面（コンソール）を出さずにアプリを起動するショートカットを作る。

使い方：
    .venv\\Scripts\\python tools\\make_shortcut.py

このフォルダ（main.py のあるフォルダ）に「在庫管理.lnk」を作る（既にあれば上書きする）。
.venv の pythonw.exe で main.py を動かし、アイコンは assets/icon.ico を使う。
デスクトップに置くときは、できたショートカットをコピーして貼り付ける。
ショートカットには PC ごとのフォルダの場所が入るので、Git には入れない（.gitignore の *.lnk）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# ===== 設定値 =====
PROJECT_DIR = Path(__file__).resolve().parent.parent
SHORTCUT_NAME = "在庫管理.lnk"
PYTHONW_PATH = Path(".venv") / "Scripts" / "pythonw.exe"  # プロジェクトのフォルダから見た場所
MAIN_NAME = "main.py"
ICON_PATH = Path("assets") / "icon.ico"
DESCRIPTION = "在庫管理システム"
POWERSHELL = ("powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command")


class ShortcutError(Exception):
    """ショートカットを作れないときのエラー（メッセージはそのまま画面に出せる）。"""


def _quote(text: str) -> str:
    """PowerShell の '…' の中に入れる文字にする（' は '' にする）。"""
    return "'" + text.replace("'", "''") + "'"


def shortcut_settings(project_dir: Path = PROJECT_DIR) -> dict[str, str]:
    """ショートカットに書く中身（作る場所・起動するもの・引数・作業フォルダ・アイコン）。"""
    return {
        "path": str(project_dir / SHORTCUT_NAME),
        "target": str(project_dir / PYTHONW_PATH),
        "arguments": f'"{project_dir / MAIN_NAME}"',
        "working_dir": str(project_dir),
        "icon": f"{project_dir / ICON_PATH},0",
        "description": DESCRIPTION,
    }


def powershell_script(settings: dict[str, str]) -> str:
    """ショートカットを作る PowerShell の文を返す（Windows に最初から入っている WScript.Shell を使う）。"""
    return "; ".join([
        "$ErrorActionPreference = 'Stop'",
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({_quote(settings['path'])})",
        f"$s.TargetPath = {_quote(settings['target'])}",
        f"$s.Arguments = {_quote(settings['arguments'])}",
        f"$s.WorkingDirectory = {_quote(settings['working_dir'])}",
        f"$s.IconLocation = {_quote(settings['icon'])}",
        f"$s.Description = {_quote(settings['description'])}",
        "$s.Save()",
    ])


def make_shortcut(project_dir: Path = PROJECT_DIR) -> Path:
    """ショートカットを作り、その場所を返す。作れなければ ShortcutError。"""
    settings = shortcut_settings(project_dir)
    if not Path(settings["target"]).is_file():
        raise ShortcutError(f"pythonw.exe が見つかりません：{settings['target']}（先に .venv を作ってください）")
    icon_file = project_dir / ICON_PATH
    if not icon_file.is_file():
        raise ShortcutError(f"アイコンが見つかりません：{icon_file}（tools\\make_icon.py で作れます）")
    result = subprocess.run(
        [*POWERSHELL, powershell_script(settings)], capture_output=True, text=True, encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise ShortcutError(f"ショートカットを作れませんでした：\n{result.stderr.strip()}")
    return Path(settings["path"])


def main() -> int:
    """コマンドから動かす。成功なら 0、失敗なら 1 を返す。"""
    try:
        path = make_shortcut()
    except ShortcutError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"ショートカットを作りました：{path}")
    print("デスクトップに置くときは、このショートカットをコピーしてデスクトップに貼り付けてください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
