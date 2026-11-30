"""Decode Nintendo DS graphics (LZ10/LZ11, NCLR palettes, NCGR tiles) into PNGs for Tk."""
import base64
import struct
import zlib


def lz_decompress(data):
    """Decompress LZ10 (0x10) or LZ11 (0x11) data; return data unchanged if not compressed."""
    if not data or data[0] not in (0x10, 0x11):
        return data
    kind = data[0]
    size = data[1] | (data[2] << 8) | (data[3] << 16)
    pos = 4
    if size == 0:
        size = struct.unpack_from("<I", data, 4)[0]
        pos = 8
    out = bytearray()
    while len(out) < size:
        flags = data[pos]
        pos += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                if kind == 0x10:
                    b1, b2 = data[pos], data[pos + 1]
                    pos += 2
                    length = (b1 >> 4) + 3
                    disp = (((b1 & 0xF) << 8) | b2) + 1
                else:
                    b1 = data[pos]
                    ind = b1 >> 4
                    if ind == 0:
                        b2, b3 = data[pos + 1], data[pos + 2]
                        length = (((b1 & 0xF) << 4) | (b2 >> 4)) + 0x11
                        disp = (((b2 & 0xF) << 8) | b3) + 1
                        pos += 3
                    elif ind == 1:
                        b2, b3, b4 = data[pos + 1], data[pos + 2], data[pos + 3]
                        length = (((b1 & 0xF) << 12) | (b2 << 4) | (b3 >> 4)) + 0x111
                        disp = (((b3 & 0xF) << 8) | b4) + 1
                        pos += 4
                    else:
                        b2 = data[pos + 1]
                        length = ind + 1
                        disp = (((b1 & 0xF) << 8) | b2) + 1
                        pos += 2
                for _ in range(length):
                    out.append(out[-disp])
            else:
                out.append(data[pos])
                pos += 1
    return bytes(out[:size])


def _chunk(data, magic):
    pos = struct.unpack_from("<H", data, 0x0C)[0]
    while pos + 8 <= len(data):
        m = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if m == magic:
            return pos
        if size == 0:
            break
        pos += size
    raise ValueError("chunk %r not found" % magic)


def parse_nclr(data):
    """Return a list of palettes; each palette is a list of (r, g, b)."""
    data = lz_decompress(data)
    c = _chunk(data, b"TTLP")
    depth, _, size, off = struct.unpack_from("<IIII", data, c + 8)
    raw = data[c + 0x18:c + 0x18 + size]
    colors = []
    for (v,) in struct.iter_unpack("<H", raw[:len(raw) // 2 * 2]):
        r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
        colors.append(((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)))
    per = 256 if depth == 4 else 16
    return [colors[i:i + per] for i in range(0, len(colors), per)]


def parse_ncgr(data, width_px=None):
    """Return (width, height, pixel index list). 4bpp or 8bpp, tiled or linear."""
    data = lz_decompress(data)
    c = _chunk(data, b"RAHC")
    ty, tx, depth = struct.unpack_from("<HHI", data, c + 8)
    mapping, tiled_flag, size, off = struct.unpack_from("<IIII", data, c + 0x10)
    raw = data[c + 0x20:c + 0x20 + size]
    bpp4 = depth == 3
    px = []
    for b in raw:
        if bpp4:
            px.append(b & 0xF)
            px.append(b >> 4)
        else:
            px.append(b)
    if ty == 0xFFFF or tx == 0xFFFF:  # size not stored; caller gives the width
        w = width_px or 32
        h = len(px) // w
    else:
        w, h = tx * 8, ty * 8
    if tiled_flag & 0xFF:  # linear ("scanned") pixels
        return w, h, px[:w * h]
    # tiled: 8x8 tiles in row-major order
    out = [0] * (w * h)
    tiles_x = w // 8
    for t in range(len(px) // 64):
        tx0, ty0 = (t % tiles_x) * 8, (t // tiles_x) * 8
        if ty0 >= h:
            break
        base = t * 64
        for y in range(8):
            row = (ty0 + y) * w + tx0
            out[row:row + 8] = px[base + y * 8:base + y * 8 + 8]
    return w, h, out


def assemble_96(data):
    """Gen 5 static battle sprite: 144 tiles stored as four OAM blocks
    (64x64 at 0,0; 32x64 at 64,0; 64x32 at 0,64; 32x32 at 64,64), each row-major."""
    data = lz_decompress(data)
    c = _chunk(data, b"RAHC")
    size = struct.unpack_from("<I", data, c + 0x18)[0]
    raw = data[c + 0x20:c + 0x20 + size]
    px = [v for b in raw for v in (b & 0xF, b >> 4)]
    out = [0] * (96 * 96)
    t = 0
    for bx, by, bw, bh in ((0, 0, 8, 8), (64, 0, 4, 8), (0, 64, 8, 4), (64, 64, 4, 4)):
        for ty in range(bh):
            for tx in range(bw):
                base = t * 64
                t += 1
                for y in range(8):
                    row = (by + ty * 8 + y) * 96 + bx + tx * 8
                    out[row:row + 8] = px[base + y * 8:base + y * 8 + 8]
    return 96, 96, out


def to_png(w, h, px, palette, scale=1, crop=None):
    """Build PNG bytes (RGBA, index 0 transparent). crop = (x, y, w, h)."""
    x0, y0, cw, ch = crop or (0, 0, w, h)
    rows = bytearray()
    for y in range(y0, y0 + ch):
        line = bytearray()
        for x in range(x0, x0 + cw):
            i = px[y * w + x]
            if i == 0 or i >= len(palette):
                rgba = b"\0\0\0\0"
            else:
                rgba = bytes(palette[i]) + b"\xff"
            line += rgba * scale
        for _ in range(scale):
            rows += b"\0" + line
    W, H = cw * scale, ch * scale

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def bbox(w, h, px):
    """Bounding box (x, y, w, h) of non-transparent pixels, or None."""
    xs = [i % w for i, v in enumerate(px) if v]
    if not xs:
        return None
    ys = [i // w for i, v in enumerate(px) if v]
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def png_b64(png):
    return base64.b64encode(png).decode("ascii")
