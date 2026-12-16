"""Minimal image helpers (stdlib only): BMP -> PNG, crop, contact sheet.

An image is passed around as (width, height, rows): rows is a list of
`height` bytes objects, top row first, each `width * 3` bytes of 8-bit RGB.
Hangul's CreatePageImage writes BMP files; these helpers turn them into PNGs
without Pillow.
"""
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def mm_to_px(mm, dpi):
    """Millimetres to pixels at dpi (rounded)."""
    return round(mm / 25.4 * dpi)


def read_bmp(data):
    """(width, height, rows) from an uncompressed 24- or 32-bit BMP.

    Bottom-up (positive height) and top-down (negative height) files are both
    accepted; rows come back top-down as RGB bytes.
    """
    if len(data) < 54 or data[:2] != b"BM":
        raise ValueError("not a BMP file")
    offset = struct.unpack_from("<I", data, 10)[0]
    header_size = struct.unpack_from("<I", data, 14)[0]
    if header_size < 40:
        raise ValueError("unsupported BMP header (OS/2 bitmap)")
    width, height, _planes, bpp, compression = struct.unpack_from("<iiHHI", data, 18)
    if bpp not in (24, 32):
        raise ValueError(f"unsupported BMP depth {bpp} (need 24 or 32 bit)")
    # 0 = BI_RGB; 3 = BI_BITFIELDS, accepted for 32 bit with the usual BGRA layout.
    if compression not in (0, 3) or (compression == 3 and bpp != 32):
        raise ValueError(f"unsupported BMP compression {compression}")
    if width <= 0 or height == 0:
        raise ValueError("empty BMP")
    top_down = height < 0
    height = abs(height)
    step = bpp // 8
    stride = (width * step + 3) & ~3
    if offset + stride * (height - 1) + width * step > len(data):
        raise ValueError("truncated BMP")
    rows = []
    for y in range(height):
        start = offset + stride * y
        src = data[start:start + width * step]
        rgb = bytearray(width * 3)
        rgb[0::3] = src[2::step]
        rgb[1::3] = src[1::step]
        rgb[2::3] = src[0::step]
        rows.append(bytes(rgb))
    if not top_down:
        rows.reverse()
    return width, height, rows


def crop(width, height, rows, box):
    """Crop to box = (x0, y0, x1, y1) in pixels, end-exclusive, clamped to the image."""
    x0, y0, x1, y1 = (int(v) for v in box)
    x0, x1 = max(0, min(x0, width)), max(0, min(x1, width))
    y0, y1 = max(0, min(y0, height)), max(0, min(y1, height))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"crop box {box} is empty for a {width}x{height} image")
    return x1 - x0, y1 - y0, [row[x0 * 3:x1 * 3] for row in rows[y0:y1]]


def _chunk(kind, body):
    return (struct.pack(">I", len(body)) + kind + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))


def write_png(width, height, rows, level=6):
    """PNG bytes (8-bit RGB, no interlace) of the image."""
    if len(rows) != height or any(len(row) != width * 3 for row in rows):
        raise ValueError("rows do not match the image size")
    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    return (PNG_SIGNATURE
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(raw, level))
            + _chunk(b"IEND", b""))


def bmp_to_png(data, clip=None):
    """PNG bytes from BMP bytes; clip = (x0, y0, x1, y1) pixels, end-exclusive."""
    width, height, rows = read_bmp(data)
    if clip is not None:
        width, height, rows = crop(width, height, rows, clip)
    return write_png(width, height, rows)


def contact_sheet(images, columns=2, gap=8, background=(255, 255, 255)):
    """Images laid out row-major in uniform cells (max width x max height).

    Each image sits at its cell's top-left corner; `gap` pixels separate the
    cells; there is no outer border.
    """
    images = list(images)
    if not images:
        raise ValueError("contact_sheet needs at least one image")
    columns = max(1, min(columns, len(images)))
    cell_w = max(img[0] for img in images)
    cell_h = max(img[1] for img in images)
    grid_rows = (len(images) + columns - 1) // columns
    width = columns * cell_w + (columns - 1) * gap
    height = grid_rows * cell_h + (grid_rows - 1) * gap
    blank = bytes(background) * width
    out = [bytearray(blank) for _ in range(height)]
    for index, (w, h, rows) in enumerate(images):
        gx, gy = index % columns, index // columns
        x = gx * (cell_w + gap) * 3
        y = gy * (cell_h + gap)
        for dy in range(h):
            out[y + dy][x:x + w * 3] = rows[dy]
    return width, height, [bytes(row) for row in out]
