"""Program icons as PNG pictures, for games whose launcher keeps no cover on this computer.

An icon comes from an .ico file or from a program (.exe/.dll). Icon files are read here, without any
library; a program's icon is asked from Windows. Only local files are read.
"""

from __future__ import annotations

import re
import struct
import sys
import zlib
from pathlib import Path

LARGEST = 8 * 1024 * 1024
PNG_HEAD = b"\x89PNG\r\n\x1a\n"


def png(width: int, height: int, rgba: bytes) -> bytes:
    """A PNG of `rgba` (rows top to bottom, 4 bytes a pixel)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    stride = width * 4
    rows = b"".join(b"\0" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    return (PNG_HEAD + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def _bgra_to_rgba(bgra: bytes) -> bytes:
    out = bytearray(bgra)
    out[0::4], out[2::4] = bgra[2::4], bgra[0::4]
    if not any(out[3::4]):            # an icon without alpha: fully visible
        out[3::4] = b"\xff" * (len(out) // 4)
    return bytes(out)


def from_ico(data: bytes) -> bytes | None:
    """The largest picture of an icon file as PNG. Entries stored as PNG are kept as they are; 32-bit
    bitmaps are converted; others (few colours) are left out."""
    if len(data) < 6 or data[:4] != b"\0\0\1\0":
        return None
    count = struct.unpack_from("<H", data, 4)[0]
    best: tuple[int, bytes] | None = None
    for i in range(min(count, 64)):
        at = 6 + 16 * i
        if at + 16 > len(data):
            break
        w, h, _, _, _, bpp, size, offset = struct.unpack_from("<BBBBHHII", data, at)
        body = data[offset:offset + size]
        if len(body) != size or size < 40:
            continue
        side = w or 256
        if body.startswith(PNG_HEAD):
            picture = body
        else:
            picture = _from_dib(body)
            if picture is None:
                continue
        if best is None or side > best[0]:
            best = (side, picture)
    return best[1] if best else None


def _from_dib(body: bytes) -> bytes | None:
    header, width, height2, _, bpp = struct.unpack_from("<IiiHH", body, 0)
    height = height2 // 2              # an icon bitmap holds the picture and its mask
    if header < 40 or bpp != 32 or not (0 < width <= 512) or not (0 < height <= 512):
        return None
    stride = width * 4
    pixels = body[header:header + stride * height]
    if len(pixels) != stride * height:
        return None
    rows = [pixels[y * stride:(y + 1) * stride] for y in range(height)][::-1]   # stored bottom up
    return png(width, height, _bgra_to_rgba(b"".join(rows)))


def from_program(path: Path, index: int = 0) -> bytes | None:
    """The icon Windows shows for a program, as PNG (up to 256 pixels)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as W

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    user32.PrivateExtractIconsW.argtypes = [W.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                            ctypes.POINTER(W.HICON), ctypes.POINTER(W.UINT), W.UINT, W.UINT]

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", W.BOOL), ("xHotspot", W.DWORD), ("yHotspot", W.DWORD),
                    ("hbmMask", W.HBITMAP), ("hbmColor", W.HBITMAP)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", W.LONG), ("bmWidth", W.LONG), ("bmHeight", W.LONG), ("bmWidthBytes", W.LONG),
                    ("bmPlanes", W.WORD), ("bmBitsPixel", W.WORD), ("bmBits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                    ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                    ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                    ("biClrImportant", W.DWORD)]

    user32.GetIconInfo.argtypes = [W.HICON, ctypes.POINTER(ICONINFO)]
    user32.DestroyIcon.argtypes = [W.HICON]
    gdi32.GetObjectW.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetDIBits.argtypes = [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
    gdi32.DeleteObject.argtypes = [W.HANDLE]
    user32.GetDC.restype = W.HDC
    user32.ReleaseDC.argtypes = [W.HWND, W.HDC]

    icon, ident = W.HICON(), W.UINT()
    if user32.PrivateExtractIconsW(str(path), index, 256, 256, ctypes.byref(icon), ctypes.byref(ident), 1, 0) != 1 \
            or not icon:
        return None
    info = ICONINFO()
    try:
        if not user32.GetIconInfo(icon, ctypes.byref(info)) or not info.hbmColor:
            return None
        bitmap = BITMAP()
        gdi32.GetObjectW(info.hbmColor, ctypes.sizeof(bitmap), ctypes.byref(bitmap))
        width, height = bitmap.bmWidth, bitmap.bmHeight
        if not (0 < width <= 512 and 0 < height <= 512):
            return None
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0)   # top down
        buffer = ctypes.create_string_buffer(width * height * 4)
        dc = user32.GetDC(None)
        try:
            lines = gdi32.GetDIBits(dc, info.hbmColor, 0, height, buffer, ctypes.byref(header), 0)
        finally:
            user32.ReleaseDC(None, dc)
        return png(width, height, _bgra_to_rgba(buffer.raw)) if lines == height else None
    finally:
        for handle in (info.hbmColor, info.hbmMask):
            if handle:
                gdi32.DeleteObject(handle)
        user32.DestroyIcon(icon)


ICON_SPEC = re.compile(r'^"?(?P<path>[^",]+?)"?(?:\s*,\s*(?P<index>-?\d{1,5}))?\s*$')


def picture(spec: str) -> bytes | None:
    """A PNG for a DisplayIcon-like value: an .ico file, or a program with an optional ",index"."""
    m = ICON_SPEC.match(spec.strip()) if spec else None
    if not m:
        return None
    path = Path(m.group("path"))
    try:
        if not path.is_absolute() or not path.is_file() or path.stat().st_size > 256 * 1024 * 1024:
            return None
        suffix = path.suffix.lower()
        if suffix == ".ico":
            return from_ico(path.read_bytes()) if path.stat().st_size <= LARGEST else None
        if suffix in (".exe", ".dll"):
            return from_program(path, int(m.group("index") or 0))
    except (OSError, ValueError, struct.error):
        return None
    return None
