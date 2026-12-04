"""tools/make_icon.py のテスト。ファイルは一時フォルダに作る。"""
from __future__ import annotations

import struct
import zlib

from tools import make_icon


def _read_png(data: bytes):
    """PNG の幅・高さと、展開した画素のバイト列を返す（このテストで作る形だけ読めればよい）。"""
    assert data[:8] == make_icon.PNG_SIGNATURE
    pos = 8
    width = height = None
    idat = b""
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        crc = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])[0]
        assert crc == zlib.crc32(kind + body)
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", body[:10])
            assert (depth, color) == (8, 6)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    return width, height, zlib.decompress(idat)


def test_描いた絵の大きさと色():
    rows = make_icon.render_icon(32)
    assert len(rows) == 32 and all(len(r) == 32 for r in rows)
    assert rows[0][0][3] == 0  # 角は透明（角丸の外）
    assert rows[16][2] == make_icon.BG_COLOR  # 左の端は青い地
    assert rows[22][9] == make_icon.BODY_COLOR  # 箱の茶色


def test_PNGの形():
    rows = make_icon.render_icon(16)
    width, height, raw = _read_png(make_icon.png_bytes(rows))
    assert (width, height) == (16, 16)
    assert len(raw) == 16 * (1 + 16 * 4)  # 行ごとにフィルタの1バイト＋RGBA


def test_ICOの形():
    images = [(16, b"a" * 10), (256, b"b" * 20)]
    data = make_icon.ico_bytes(images)
    assert struct.unpack("<HHH", data[:6]) == (0, 1, 2)
    first = struct.unpack("<BBBBHHII", data[6:22])
    second = struct.unpack("<BBBBHHII", data[22:38])
    assert first == (16, 16, 0, 0, 1, 32, 10, 38)
    assert second == (0, 0, 0, 0, 1, 32, 20, 48)  # 256 は 0 と書く
    assert data[38:48] == b"a" * 10 and data[48:68] == b"b" * 20


def test_アイコンのファイルを作る(tmp_path):
    png_path, ico_path = make_icon.make_icons(tmp_path)
    width, height, _ = _read_png(png_path.read_bytes())
    assert (width, height) == (make_icon.PNG_SIZE, make_icon.PNG_SIZE)
    data = ico_path.read_bytes()
    assert struct.unpack("<HHH", data[:6]) == (0, 1, len(make_icon.ICO_SIZES))
