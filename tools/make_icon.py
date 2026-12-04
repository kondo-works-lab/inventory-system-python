"""アプリのアイコン（角丸の青い地に段ボール箱）を作る。

使い方：
    .venv\\Scripts\\python tools\\make_icon.py

assets/icon.png（256×256）と assets/icon.ico（16・32・48・256）を作る（既にあれば上書きする）。
絵を作るライブラリを使わず、標準ライブラリ（zlib・struct）だけで図形を描いて PNG・ICO にする。
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

# ===== 設定値 =====
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
PNG_NAME = "icon.png"
ICO_NAME = "icon.ico"
PNG_SIZE = 256
ICO_SIZES = (16, 32, 48, 256)
SUPERSAMPLE = 4  # 1ピクセルを 4×4 に分けて描き、縁をなめらかにする

# 色（R, G, B, A）
BG_COLOR = (30, 90, 168, 255)  # 青い地
OUTLINE_COLOR = (110, 66, 26, 255)  # 箱のふち
BODY_COLOR = (205, 142, 78, 255)  # 箱（段ボールの茶色）
LID_COLOR = (172, 109, 52, 255)  # ふた（濃い茶色）
TAPE_COLOR = (238, 214, 168, 255)  # テープ
LABEL_COLOR = (248, 240, 224, 255)  # 送り状のラベル

# 形（0〜1 の割合で表す。左上が (0, 0)）
BG_MARGIN = 0.03
BG_RADIUS = 0.20
OUTLINE_WIDTH = 0.025
BODY_RECT = (0.20, 0.44, 0.80, 0.82)  # （左, 上, 右, 下）
LID_RECT = (0.16, 0.28, 0.84, 0.44)
TAPE_RECT = (0.455, 0.28, 0.545, 0.62)
LABEL_RECT = (0.60, 0.64, 0.74, 0.75)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# ===== 図形を描く =====

def _in_rect(x: float, y: float, rect: tuple[float, float, float, float]) -> bool:
    left, top, right, bottom = rect
    return left <= x < right and top <= y < bottom


def _grow(rect: tuple[float, float, float, float], d: float) -> tuple[float, float, float, float]:
    left, top, right, bottom = rect
    return (left - d, top - d, right + d, bottom + d)


def _in_round_rect(x: float, y: float, margin: float, radius: float) -> bool:
    """角丸の四角（キャンバス全体から margin だけ内側）の中か。"""
    left, top, right, bottom = margin, margin, 1 - margin, 1 - margin
    if not (left <= x < right and top <= y < bottom):
        return False
    cx = min(max(x, left + radius), right - radius)
    cy = min(max(y, top + radius), bottom - radius)
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2


def _color_at(x: float, y: float) -> tuple[int, int, int, int]:
    """(x, y) の色。上に描くものから順に調べる。"""
    for rect, color in (
        (LABEL_RECT, LABEL_COLOR),
        (TAPE_RECT, TAPE_COLOR),
        (LID_RECT, LID_COLOR),
        (BODY_RECT, BODY_COLOR),
        (_grow(LID_RECT, OUTLINE_WIDTH), OUTLINE_COLOR),
        (_grow(BODY_RECT, OUTLINE_WIDTH), OUTLINE_COLOR),
    ):
        if _in_rect(x, y, rect):
            return color
    if _in_round_rect(x, y, BG_MARGIN, BG_RADIUS):
        return BG_COLOR
    return (0, 0, 0, 0)


def render_icon(size: int) -> list[list[tuple[int, int, int, int]]]:
    """size×size のアイコンを描き、行ごとの (R, G, B, A) のリストを返す。"""
    n = SUPERSAMPLE
    rows = []
    for py in range(size):
        row = []
        for px in range(size):
            total = [0, 0, 0, 0]
            for sy in range(n):
                for sx in range(n):
                    x = (px + (sx + 0.5) / n) / size
                    y = (py + (sy + 0.5) / n) / size
                    r, g, b, a = _color_at(x, y)
                    total[0] += r * a
                    total[1] += g * a
                    total[2] += b * a
                    total[3] += a
            alpha_sum = total[3]
            if alpha_sum == 0:
                row.append((0, 0, 0, 0))
            else:
                row.append((
                    round(total[0] / alpha_sum),
                    round(total[1] / alpha_sum),
                    round(total[2] / alpha_sum),
                    round(alpha_sum / (n * n)),
                ))
        rows.append(row)
    return rows


# ===== PNG・ICO にする =====

def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_bytes(rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    """行ごとの (R, G, B, A) から PNG（RGBA・8bit）のバイト列を作る。"""
    height = len(rows)
    width = len(rows[0])
    raw = b"".join(b"\x00" + bytes(v for pixel in row for v in pixel) for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)  # 8bit・RGBA
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )


def ico_bytes(images: list[tuple[int, bytes]]) -> bytes:
    """（大きさ, PNG のバイト列）のリストから ICO のバイト列を作る（中身は PNG のまま入れる）。"""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    data = b""
    for size, png in images:
        side = 0 if size >= 256 else size  # 256 は 0 と書く決まり
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        data += png
        offset += len(png)
    return header + entries + data


def make_icons(out_dir: Path = ASSETS_DIR) -> tuple[Path, Path]:
    """アイコンの PNG と ICO を作り、その場所を返す。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    pngs = {size: png_bytes(render_icon(size)) for size in sorted(set(ICO_SIZES) | {PNG_SIZE})}
    png_path = out_dir / PNG_NAME
    ico_path = out_dir / ICO_NAME
    png_path.write_bytes(pngs[PNG_SIZE])
    ico_path.write_bytes(ico_bytes([(size, pngs[size]) for size in ICO_SIZES]))
    return png_path, ico_path


def main() -> int:
    """コマンドから動かす。成功なら 0、失敗なら 1 を返す。"""
    try:
        png_path, ico_path = make_icons()
    except OSError as e:
        print(f"アイコンを作れませんでした：{e}", file=sys.stderr)
        return 1
    print(f"アイコンを作りました：\n  {png_path}\n  {ico_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
