"""Read data out of an NDS ROM: the file system, NARC archives and Gen 5 text."""
import struct


class NDSRom:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        hdr = self._read(0, 0x200)
        self.game_code = hdr[0x0C:0x10].decode("ascii", "replace")
        fnt_off, fnt_size, fat_off, fat_size = struct.unpack_from("<IIII", hdr, 0x40)
        fnt = self._read(fnt_off, fnt_size)
        fat = self._read(fat_off, fat_size)
        self.fat = [struct.unpack_from("<II", fat, i * 8) for i in range(fat_size // 8)]
        self.paths = {}
        self._walk(fnt, 0xF000, "")

    def _read(self, off, size):
        self.f.seek(off)
        return self.f.read(size)

    def _walk(self, fnt, dir_id, prefix):
        sub_off, first_id, _ = struct.unpack_from("<IHH", fnt, (dir_id & 0xFFF) * 8)
        pos, fid = sub_off, first_id
        while True:
            b = fnt[pos]
            pos += 1
            if b == 0:
                break
            name = fnt[pos:pos + (b & 0x7F)].decode("ascii", "replace")
            pos += b & 0x7F
            if b & 0x80:
                sub_id = struct.unpack_from("<H", fnt, pos)[0]
                pos += 2
                self._walk(fnt, sub_id, prefix + name + "/")
            else:
                self.paths[prefix + name] = fid
                fid += 1

    def file(self, path):
        start, end = self.fat[self.paths[path]]
        return self._read(start, end - start)

    def narc(self, path):
        return parse_narc(self.file(path))

    def arm9(self):
        """The main ARM9 code, decompressed (it holds the TM and item-icon tables)."""
        hdr = self._read(0, 0x200)
        off, _, _, size = struct.unpack_from("<IIII", hdr, 0x20)
        data = self._read(off, size)
        return blz_decompress(data) or data

    def overlay(self, n):
        """ARM9 overlay n, decompressed."""
        hdr = self._read(0, 0x200)
        off, size = struct.unpack_from("<II", hdr, 0x50)
        fid = struct.unpack_from("<I", self._read(off + n * 32, 32), 0x18)[0]
        start, end = self.fat[fid]
        data = self._read(start, end - start)
        return blz_decompress(data) or data

    def close(self):
        self.f.close()


def blz_decompress(data):
    """Nintendo 'backwards LZ' used for ARM9/overlays. Returns None if not compressed."""
    data = bytes(data)
    if len(data) < 8:
        return None
    a, inc = struct.unpack_from("<II", data, len(data) - 8)
    hdr, enc = a >> 24, a & 0xFFFFFF
    if inc == 0 or hdr < 8 or enc > len(data):
        return None
    out = bytearray(data) + bytearray(inc)
    src = len(data) - hdr
    dst = len(out)
    end = len(data) - enc
    while src > end:
        flags = data[src - 1]
        src -= 1
        for _ in range(8):
            if src <= end:
                break
            if flags & 0x80:
                x, y = data[src - 1], data[src - 2]
                src -= 2
                ln = (x >> 4) + 3
                disp = (((x & 0xF) << 8) | y) + 3
                for _ in range(ln):
                    dst -= 1
                    out[dst] = out[dst + disp]
            else:
                src -= 1
                dst -= 1
                out[dst] = data[src]
            flags = (flags << 1) & 0xFF
    return bytes(out)


def parse_narc(data):
    if data[:4] != b"NARC":
        raise ValueError("not a NARC")
    pos = struct.unpack_from("<H", data, 0x0C)[0]
    entries = []
    gmif = None
    for _ in range(3):
        magic = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if magic == b"BTAF":
            count = struct.unpack_from("<H", data, pos + 8)[0]
            entries = [struct.unpack_from("<II", data, pos + 12 + i * 8) for i in range(count)]
        elif magic == b"GMIF":
            gmif = pos + 8
        pos += size
    return [data[gmif + s:gmif + e] for s, e in entries]


# Gen 5 uses UTF-16 with a few private code points.
SPECIAL_CHARS = {0x246D: "♂", 0x246E: "♀", 0x2486: "PK", 0x2487: "MN", 0x2467: "×"}


def _decode_line(chars):
    out = []
    i = 0
    while i < len(chars):
        c = chars[i]
        if c == 0xFFFF:
            break
        if c == 0xFFFE:
            out.append("\n")
        elif c == 0xF000:  # variable / control code: skip it and its args
            if i + 2 < len(chars):
                i += 2 + chars[i + 2]
        elif c in SPECIAL_CHARS:
            out.append(SPECIAL_CHARS[c])
        else:
            out.append(chr(c))
        i += 1
    return "".join(out)


def parse_gen5_text(data):
    """Return the lines of a Gen 5 text file (decrypted, first section only)."""
    num_sections, num_lines, _, _ = struct.unpack_from("<HHII", data, 0)
    sec_off = struct.unpack_from("<I", data, 12)[0]
    lines = []
    for i in range(num_lines):
        rel, count, _ = struct.unpack_from("<IHH", data, sec_off + 4 + i * 8)
        start = sec_off + rel
        enc = list(struct.unpack_from("<%dH" % count, data, start))
        if not enc:
            lines.append("")
            continue
        # decrypt backwards from the 0xFFFF terminator
        key = enc[-1] ^ 0xFFFF
        dec = [0] * count
        for j in range(count - 1, -1, -1):
            dec[j] = enc[j] ^ key
            key = ((key >> 3) | (key << 13)) & 0xFFFF
        lines.append(_decode_line(dec))
    return lines
