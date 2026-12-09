"""Gen 5 Pokemon data structure (136 bytes stored, 220 bytes in party)."""
import struct

SIZE_STORED = 136
SIZE_PARTY = 220

_ORDERS = ["ABCD", "ABDC", "ACBD", "ACDB", "ADBC", "ADCB", "BACD", "BADC", "BCAD", "BCDA",
           "BDAC", "BDCA", "CABD", "CADB", "CBAD", "CBDA", "CDAB", "CDBA", "DABC", "DACB",
           "DBAC", "DBCA", "DCAB", "DCBA"]

STAT_NAMES = ["HP", "Atk", "Def", "Spe", "SpA", "SpD"]  # storage order in PK5


def _crypt(data, seed, start, end):
    out = bytearray(data)
    for i in range(start, end, 2):
        seed = (seed * 0x41C64E6D + 0x6073) & 0xFFFFFFFF
        w = struct.unpack_from("<H", out, i)[0] ^ (seed >> 16)
        struct.pack_into("<H", out, i, w)
    return out


def _shuffle(data, sv, unshuffle):
    order = _ORDERS[sv]
    out = bytearray(data)
    for i, letter in enumerate("ABCD"):
        pos = order.index(letter)
        src, dst = (8 + pos * 32, 8 + i * 32) if unshuffle else (8 + i * 32, 8 + pos * 32)
        out[dst:dst + 32] = data[src:src + 32]
    return out


def decrypt(raw):
    raw = bytes(raw)
    pid, _, chk = struct.unpack_from("<IHH", raw, 0)
    data = _crypt(raw, chk, 8, SIZE_STORED)
    if len(raw) > SIZE_STORED:
        data = _crypt(data, pid, SIZE_STORED, len(raw))
    return _shuffle(data, ((pid >> 13) & 31) % 24, True)


def encrypt(dec):
    dec = bytes(dec)
    pid, _, chk = struct.unpack_from("<IHH", dec, 0)
    data = _shuffle(dec, ((pid >> 13) & 31) % 24, False)
    data = _crypt(data, chk, 8, SIZE_STORED)
    if len(dec) > SIZE_STORED:
        data = _crypt(data, pid, SIZE_STORED, len(dec))
    return data


def checksum(dec):
    return sum(struct.unpack_from("<64H", dec, 8)) & 0xFFFF


def decode_string(b):
    out = []
    for (c,) in struct.iter_unpack("<H", b):
        if c == 0xFFFF:
            break
        out.append({0x246D: "♂", 0x246E: "♀"}.get(c, chr(c)))
    return "".join(out)


def encode_string(s, max_chars):
    s = s[:max_chars - 1]
    codes = [{"♂": 0x246D, "♀": 0x246E}.get(ch, ord(ch)) for ch in s]
    codes.append(0xFFFF)
    codes += [0xFFFF] * (max_chars - len(codes))
    return struct.pack("<%dH" % max_chars, *codes)


class PK5:
    """A decrypted Pokemon. Edit fields, then call to_bytes() to re-encrypt."""

    def __init__(self, raw):
        self.d = decrypt(raw) if raw else bytearray(SIZE_STORED)
        self.party = len(self.d) > SIZE_STORED

    def _u8(self, o, v=None):
        if v is None:
            return self.d[o]
        self.d[o] = v & 0xFF

    def _u16(self, o, v=None):
        if v is None:
            return struct.unpack_from("<H", self.d, o)[0]
        struct.pack_into("<H", self.d, o, v & 0xFFFF)

    def _u32(self, o, v=None):
        if v is None:
            return struct.unpack_from("<I", self.d, o)[0]
        struct.pack_into("<I", self.d, o, v & 0xFFFFFFFF)

    @property
    def is_empty(self):
        return self.species == 0

    @property
    def checksum_ok(self):
        return checksum(self.d) == self._u16(6)

    pid = property(lambda s: s._u32(0), lambda s, v: s._u32(0, v))
    species = property(lambda s: s._u16(0x08), lambda s, v: s._u16(0x08, v))
    held_item = property(lambda s: s._u16(0x0A), lambda s, v: s._u16(0x0A, v))
    tid = property(lambda s: s._u16(0x0C), lambda s, v: s._u16(0x0C, v))
    sid = property(lambda s: s._u16(0x0E), lambda s, v: s._u16(0x0E, v))
    exp = property(lambda s: s._u32(0x10), lambda s, v: s._u32(0x10, v))
    friendship = property(lambda s: s._u8(0x14), lambda s, v: s._u8(0x14, v))
    nature = property(lambda s: s._u8(0x41), lambda s, v: s._u8(0x41, v))
    ball = property(lambda s: s._u8(0x83), lambda s, v: s._u8(0x83, v))

    # Boundless Black 2 has more than 255 abilities. For those it writes
    # 01 'B2A' <high byte> into the otherwise unused bytes 0x43-0x47.
    @property
    def ability(self):
        if self.d[0x44:0x47] == b"B2A":
            return self.d[0x15] | (self.d[0x47] << 8)
        return self.d[0x15]

    @ability.setter
    def ability(self, v):
        self.d[0x15] = v & 0xFF
        if v > 0xFF:
            self.d[0x43:0x48] = bytes([1]) + b"B2A" + bytes([v >> 8])
        else:
            self.d[0x43:0x48] = bytes(5)

    @property
    def form(self):
        return self.d[0x40] >> 3

    @form.setter
    def form(self, v):
        self.d[0x40] = (self.d[0x40] & 0x07) | ((v & 0x1F) << 3)

    @property
    def hidden_ability(self):
        return bool(self.d[0x42] & 1)

    @hidden_ability.setter
    def hidden_ability(self, v):
        self.d[0x42] = (self.d[0x42] & ~1) | int(bool(v))

    def get_move(self, i):
        return self._u16(0x28 + i * 2)

    def set_move(self, i, v):
        self._u16(0x28 + i * 2, v)

    def get_pp(self, i):
        return self.d[0x30 + i]

    def set_pp(self, i, v):
        self.d[0x30 + i] = v & 0xFF

    def get_ppup(self, i):
        return self.d[0x34 + i]

    def set_ppup(self, i, v):
        self.d[0x34 + i] = max(0, min(3, v))

    def get_ev(self, i):
        return self.d[0x18 + i]

    def set_ev(self, i, v):
        self.d[0x18 + i] = max(0, min(255, v))

    def get_iv(self, i):
        return (self._u32(0x38) >> (5 * i)) & 31

    def set_iv(self, i, v):
        w = self._u32(0x38) & ~(31 << (5 * i))
        self._u32(0x38, w | ((max(0, min(31, v))) << (5 * i)))

    @property
    def is_egg(self):
        return bool(self._u32(0x38) >> 30 & 1)

    @property
    def is_nicknamed(self):
        return bool(self._u32(0x38) >> 31)

    @is_nicknamed.setter
    def is_nicknamed(self, v):
        self._u32(0x38, (self._u32(0x38) & 0x7FFFFFFF) | (int(bool(v)) << 31))

    @property
    def nickname(self):
        return decode_string(self.d[0x48:0x5E])

    @nickname.setter
    def nickname(self, s):
        self.d[0x48:0x5E] = encode_string(s, 11)

    @property
    def ot_name(self):
        return decode_string(self.d[0x68:0x78])

    @ot_name.setter
    def ot_name(self, s):
        self.d[0x68:0x78] = encode_string(s, 8)

    # original trainer's gender (0 male, 1 female), kept in the top bit of the met level
    ot_gender = property(lambda s: s.d[0x84] >> 7, lambda s, v: s._u8(0x84, (s.d[0x84] & 0x7F) | (v & 1) << 7))

    @property
    def is_shiny(self):
        p = self.pid
        return (self.tid ^ self.sid ^ (p >> 16) ^ (p & 0xFFFF)) < 8

    def make_shiny(self):
        p = self.pid
        low = p & 0xFFFF
        high = self.tid ^ self.sid ^ low  # xor == 0
        self.pid = (high << 16) | low  # keeps low bits so nature/gender mostly stay

    def set_gender_from_ratio(self, ratio):
        """Update the gender bits to match the species gender ratio and PID."""
        g = self.d[0x40] & ~0x06
        if ratio == 255:
            g |= 0x04
        elif ratio == 254 or (ratio != 0 and (self.pid & 0xFF) < ratio):
            g |= 0x02
        self.d[0x40] = g

    def set_gender(self, want, ratio):
        """want: 0 male, 1 female. Rewrites the PID's low byte so the gender sticks
        (the game derives gender from it). Genderless/single-gender species can't change."""
        import random
        if ratio in (0, 254, 255):
            return
        low = self.pid & 0xFF
        is_female = low < ratio
        if bool(want) != is_female:
            low = random.randrange(0, ratio) if want else random.randrange(ratio, 256)
            self.pid = (self.pid & 0xFFFFFF00) | low
        self.set_gender_from_ratio(ratio)

    @property
    def gender_symbol(self):
        if self.d[0x40] & 0x04:
            return "-"
        return "♀" if self.d[0x40] & 0x02 else "♂"

    # ---- party-only data (0x88-0xDB) ----
    def as_party(self):
        if not self.party:
            self.d = bytearray(self.d) + bytearray(SIZE_PARTY - SIZE_STORED)
            self.party = True

    def as_stored(self):
        self.d = bytearray(self.d[:SIZE_STORED])
        self.party = False

    def set_party_stats(self, level, stats):
        """stats = [HP, Atk, Def, Spe, SpA, SpD]; heals to full and clears status."""
        self.as_party()
        self._u32(0x88, 0)  # status
        self.d[0x8C] = level
        self._u16(0x8E, stats[0])
        for i, v in enumerate(stats):
            self._u16(0x90 + i * 2, v)

    def copy(self):
        c = PK5(None)
        c.d = bytearray(self.d)
        c.party = self.party
        return c

    def to_bytes(self):
        self._u16(6, checksum(self.d))
        return bytes(encrypt(self.d))
