"""Boundless Black 2 save file (expanded Black 2 layout).

Layout worked out from a real Boundless Black 2 save:
  * the save image is 1 MB (DeSmuME .dsv adds a 122-byte footer after it)
  * the main save lives at 0x00000 and an identical mirror copy at 0xC5000
  * boxes 1-24 are where vanilla B2 has them; boxes 25-40 were added at 0x25F00
  * the block checksum table moved to 0x36200 and holds 90 entries
  * data at 0x80000-0xC2000 (B2DEXEXT / B2DEXNAV) is the hack's own
Every block ends in [u16 counter][u16 CRC16-CCITT]; the CRC is also kept in the table.

Integrity seal (found by disassembling the hack's ARM9 code at 0x22031A6 / 0x2202C34):
  B2DEXEXT has two 128 KB slots (0x80000, 0xA0000). The live slot is the one whose
  header counter (u32 @0x14) equals the main save counter (u32 @0x362B4). Its header holds
    @0x34  binding = SHA256("B2DEX-native-v2\\0" + for each of the 90 blocks:
                            le32(index) + le32(length) + block bytes
                            + save[0x36200:0x362C4])
    @0x54  self    = SHA256(header with @0x54..0x74 zeroed + payload[u32 @0x0C])
  If the binding doesn't match the main save, the game reports the save as corrupted.
  B2DEXNAV is tied only to B2DEXEXT header fields that never change here.
"""
import hashlib
import struct
from pk5 import PK5, SIZE_STORED, SIZE_PARTY, decode_string, encode_string

RAW_SIZE = 0x100000
COPY_BASES = (0x00000, 0xC5000)
COPY_SPAN = 0x36300

TABLE_OFF = 0x36200
TABLE_ENTRIES = 90
TABLE_CRC_OFF = TABLE_OFF + TABLE_ENTRIES * 2 + 0x0E  # 0x362C2
TABLE_COUNTER_OFF = TABLE_OFF + TABLE_ENTRIES * 2      # 0x362B4

BOX_COUNT = 40
BOX_SLOTS = 30
BOX_LEN = BOX_SLOTS * SIZE_STORED  # 0xFF0

PARTY_OFF, PARTY_LEN, PARTY_IDX = 0x18E00, 0x534, 26
BAG_OFF, BAG_LEN, BAG_IDX = 0x18400, 0x9EC, 25
TRAINER_OFF = 0x19400
MONEY_OFF, MONEY_IDX, MONEY_MAX = 0x21100, 52, 9_999_999  # u32
BADGE_OFF = 0x21104                                        # u8 bit flags, one per Unova gym badge
BP_OFF, BP_IDX, BP_MAX = 0x21B00, 57, 9_999                # u16 (Battle Subway / PWT points)
BOXNAMES = [(0x00000, 0x3E0, 0), (0x35F00, 0x290, 89)]

POCKETS = [  # name, offset in bag block, slot count, max quantity
    ("Items", 0x000, 310, 999),
    ("Key Items", 0x4D8, 83, 1),
    ("TMs & HMs", 0x624, 109, 1),
    ("Medicine", 0x7D8, 48, 999),
    ("Berries", 0x898, 64, 999),
]


# (offset, length) of all 90 checksummed blocks, in table order.
BLOCKS = [(0x0, 0x3E0), *[(0x400 + i * 0x1000, 0xFF0) for i in range(24)],
          (0x18400, 0x9EC), (0x18E00, 0x534), (0x19400, 0xB0), (0x19500, 0xA8), (0x19600, 0x1338),
          (0x1AA00, 0x7C4), (0x1B200, 0xD54), (0x1C000, 0x94), (0x1C100, 0x658), (0x1C800, 0xA94),
          (0x1D300, 0x1AC), (0x1D500, 0x3EC), (0x1D900, 0x5C), (0x1DA00, 0x1E0), (0x1DC00, 0xA8),
          (0x1DD00, 0x460), (0x1E200, 0x1400), (0x1F700, 0x2A4), (0x1FA00, 0xE0), (0x1FB00, 0x34C),
          (0x1FF00, 0x4E0), (0x20400, 0xF8), (0x20500, 0x2FC), (0x20800, 0x94), (0x20900, 0x35C),
          (0x20D00, 0x1D4), (0x20F00, 0x1E0), (0x21100, 0xF0), (0x21200, 0x1B4), (0x21400, 0x4DC),
          (0x21900, 0x34), (0x21A00, 0x3C), (0x21B00, 0x1AC), (0x21D00, 0xB90), (0x22900, 0xAC),
          (0x22A00, 0x850), (0x23300, 0x284), (0x23600, 0x10), (0x23700, 0xA8), (0x23800, 0x16C),
          (0x23A00, 0x80), (0x23B00, 0xFC), (0x23C00, 0x16A8), (0x25300, 0x498), (0x25800, 0x60),
          (0x25900, 0xFC), (0x25A00, 0x3E4), (0x25E00, 0xF0),
          *[(0x25F00 + i * 0x1000, 0xFF0) for i in range(16)], (0x35F00, 0x290)]
assert len(BLOCKS) == TABLE_ENTRIES

DEXEXT_SLOTS = (0x80000, 0xA0000)
DEXEXT_MAGIC = b"B2DEXEXT"
DIGEST_SALT = b"B2DEX-native-v2\0"

# ---- Pokedex ----
# The original dex block (species 1-649) and the hack's dex in the live B2DEXEXT payload (all species)
# hold the same flags, and the payload also keeps a copy of the original block; all three must agree.
# Original block: bit (species - 1), 9 fields of 0x54 bytes from 0x08, then language flags.
# Payload: bit (species), 9 fields of 0x200 bytes, 7 language fields from 0x1200, the form shown for
# each species (u16, FFFF = not seen) at 0x2000, and the copy of the original block at 0x4000.
DEX_OFF, DEX_LEN = 0x21400, 0x4DC
DEX_IDX = BLOCKS.index((DEX_OFF, DEX_LEN))
DEX_FIELD, DEX_FIELD_LEN, DEX_LANG, DEX_LAST, DEX_LANG_LAST = 0x08, 0x54, 0x328, 649, 493
EXT_FIELD_LEN, EXT_LANG, EXT_FORMS, EXT_DEX_COPY, EXT_MAX = 0x200, 0x1200, 0x2000, 0x4000, 0x1000
F_CAUGHT, F_SEEN, F_SHOWN = 0, 1, 5  # seen / shown are 4 fields each: male, female, shiny male, shiny female
LANG_INDEX = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 7: 5, 8: 6}
UNSEEN, SEEN, CAUGHT = 0, 1, 2

TRAINER_IDX = BLOCKS.index((TRAINER_OFF, 0xB0))
RIVAL_OFF, RIVAL_IDX = 0x23BA4, BLOCKS.index((0x23B00, 0xFC))
NAME_MAX = 7


def crc16(data):
    c = 0xFFFF
    for x in data:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def box_block(box):
    """(offset, length, table index) of a box's data block."""
    if box < 24:
        return 0x400 + box * 0x1000, BOX_LEN, 1 + box
    return 0x25F00 + (box - 24) * 0x1000, BOX_LEN, 73 + (box - 24)


class SaveError(Exception):
    pass


class BB2Save:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            data = f.read()
        if len(data) < RAW_SIZE:
            raise SaveError("This save is %d bytes. A Boundless Black 2 save should be at least 1 MB.\n"
                            "(A normal 512 KB Black 2 save can be opened with PKHeX.)" % len(data))
        self.raw = bytearray(data[:RAW_SIZE])
        self.trailer = data[RAW_SIZE:]  # DeSmuME footer, kept as-is
        self.base = self._pick_copy()
        self.dirty = set()  # table indexes of blocks we changed

    # ---------- low level ----------
    def _u16(self, o):
        return struct.unpack_from("<H", self.raw, self.base + o)[0]

    def _u32(self, o):
        return struct.unpack_from("<I", self.raw, self.base + o)[0]

    def _table_ok(self, base):
        tbl = self.raw[base + TABLE_OFF:base + TABLE_OFF + TABLE_ENTRIES * 2]
        stored = struct.unpack_from("<H", self.raw, base + TABLE_CRC_OFF)[0]
        return crc16(tbl) == stored

    def _pick_copy(self):
        ok = [b for b in COPY_BASES if self._table_ok(b)]
        if not ok:
            raise SaveError("Couldn't find a valid save checksum table at 0x36200.\n"
                            "This doesn't look like the Boundless Black 2 layout this editor knows.")
        counter = lambda b: struct.unpack_from("<I", self.raw, b + TABLE_COUNTER_OFF)[0]
        return max(ok, key=counter)

    def _read(self, off, n):
        return bytes(self.raw[self.base + off:self.base + off + n])

    def _write(self, off, data, table_index):
        self.raw[self.base + off:self.base + off + len(data)] = data
        self.dirty.add(table_index)

    def _block_list(self):
        return dict(enumerate(BLOCKS))

    # ---------- hack integrity seal (B2DEXEXT) ----------
    def main_digest(self):
        h = hashlib.sha256(DIGEST_SALT)
        for i, (off, ln) in enumerate(BLOCKS):
            h.update(struct.pack("<II", i, ln))
            h.update(self._read(off, ln))
        h.update(self._read(TABLE_OFF, 0xC4))
        return h.digest()

    def _live_dexext(self):
        counter = self._u32(TABLE_COUNTER_OFF)
        for slot in DEXEXT_SLOTS:
            hdr = self.raw[slot:slot + 0x80]
            if hdr[:8] == DEXEXT_MAGIC and struct.unpack_from("<I", hdr, 0x14)[0] == counter:
                return slot
        return None

    def seal_ok(self):
        slot = self._live_dexext()
        return slot is not None and bytes(self.raw[slot + 0x34:slot + 0x54]) == self.main_digest()

    def _reseal(self):
        slot = self._live_dexext()
        if slot is None:
            raise SaveError("Couldn't find the B2DEXEXT slot that matches this save's counter, "
                            "so the save can't be sealed. Nothing was written.")
        hdr = bytearray(self.raw[slot:slot + 0x80])
        plen = struct.unpack_from("<I", hdr, 0x0C)[0]
        hdr[0x34:0x54] = self.main_digest()
        hdr[0x54:0x74] = bytes(32)
        payload = bytes(self.raw[slot + 0x80:slot + 0x80 + plen])
        hdr[0x54:0x74] = hashlib.sha256(bytes(hdr) + payload).digest()
        self.raw[slot:slot + 0x80] = hdr

    def verify(self):
        """Return a list of blocks whose stored checksum doesn't match (should be empty)."""
        bad = []
        blocks = self._block_list()
        for idx, (off, ln) in blocks.items():
            c = crc16(self._read(off, ln))
            if c != self._u16(off + ln + 2) or c != self._u16(TABLE_OFF + idx * 2):
                bad.append((idx, hex(off)))
        if not self._table_ok(self.base):
            bad.append(("table", hex(TABLE_OFF)))
        return bad

    # ---------- Pokedex ----------
    def dex_problem(self):
        """None if this save's Pokedex can be edited, else why not."""
        slot = self._live_dexext()
        if slot is None:
            return "The hack's Pokédex data doesn't match this save's counter."
        plen, count = struct.unpack_from("<II", self.raw, slot + 0x0C)
        if plen < EXT_DEX_COPY + DEX_LEN or count != EXT_MAX:
            return "The hack's Pokédex data has a layout this editor doesn't know."
        if self._u32(DEX_OFF) != 0xBEEFCAFE or \
                bytes(self.raw[slot + 0x80 + EXT_DEX_COPY:slot + 0x80 + EXT_DEX_COPY + DEX_LEN]) != self._read(DEX_OFF, DEX_LEN):
            return "The two copies of this save's Pokédex don't agree."
        return None

    def _dex_bit(self, field, sp, on=None):
        """Read (on=None) or set one flag in the hack's dex, and in the original one for species 1-649."""
        o, mask = self._live_dexext() + 0x80 + field * EXT_FIELD_LEN + (sp >> 3), 1 << (sp & 7)
        if on is None:
            return bool(self.raw[o] & mask)
        self._put_bit(o, mask, on)
        if sp <= DEX_LAST:
            b = sp - 1
            self._put_bit(self.base + DEX_OFF + DEX_FIELD + field * DEX_FIELD_LEN + (b >> 3), 1 << (b & 7), on)

    def _put_bit(self, o, mask, on):
        self.raw[o] = self.raw[o] | mask if on else self.raw[o] & ~mask & 0xFF

    def _dex_lang(self, sp, lang, on):
        if sp > DEX_LANG_LAST:
            return
        self._put_bit(self._live_dexext() + 0x80 + EXT_LANG + lang * EXT_FIELD_LEN + (sp >> 3), 1 << (sp & 7), on)
        b = (sp - 1) * 7 + lang
        self._put_bit(self.base + DEX_OFF + DEX_LANG + (b >> 3), 1 << (b & 7), on)

    def dex_state(self, sp):
        if self._dex_bit(F_CAUGHT, sp):
            return CAUGHT
        return SEEN if any(self._dex_bit(F_SEEN + k, sp) for k in range(4)) else UNSEEN

    def set_dex_state(self, sp, state, female_only=False):
        """Make a species unseen, seen or caught, keeping what the dex already shows for it."""
        if state == self.dex_state(sp):
            return False
        ext = self._live_dexext() + 0x80
        if state == UNSEEN:
            for f in range(9):
                self._dex_bit(f, sp, False)
            struct.pack_into("<H", self.raw, ext + EXT_FORMS + sp * 2, 0xFFFF)
        else:
            if self.dex_state(sp) == UNSEEN:  # seen as the male (or only) kind, like a first encounter
                k = 1 if female_only else 0
                self._dex_bit(F_SEEN + k, sp, True)
                self._dex_bit(F_SHOWN + k, sp, True)
                struct.pack_into("<H", self.raw, ext + EXT_FORMS + sp * 2, 0)
            self._dex_bit(F_CAUGHT, sp, state == CAUGHT)
        if state == CAUGHT:
            self._dex_lang(sp, LANG_INDEX.get(self._read(TRAINER_OFF + 0x1E, 1)[0], 1), True)
        else:
            for lang in range(7):
                self._dex_lang(sp, lang, False)
        self.dirty.add(DEX_IDX)
        self.raw[ext + EXT_DEX_COPY:ext + EXT_DEX_COPY + DEX_LEN] = self._read(DEX_OFF, DEX_LEN)
        return True

    # ---------- trainer ----------
    def _name_bytes(self, s):
        return encode_string(s, 8)[:16]

    def _tr16(self, o, v):
        self._write(TRAINER_OFF + o, struct.pack("<H", v), TRAINER_IDX)

    def _tr8(self, o, v):
        self._write(TRAINER_OFF + o, bytes([v]), TRAINER_IDX)

    @property
    def trainer_name(self):
        return decode_string(self._read(TRAINER_OFF + 4, 16))

    @trainer_name.setter
    def trainer_name(self, s):
        self._write(TRAINER_OFF + 4, self._name_bytes(s), TRAINER_IDX)

    rival_name = property(lambda s: decode_string(s._read(RIVAL_OFF, 16)),
                          lambda s, v: s._write(RIVAL_OFF, s._name_bytes(v), RIVAL_IDX))
    tid = property(lambda s: s._u16(TRAINER_OFF + 0x14), lambda s, v: s._tr16(0x14, v))
    sid = property(lambda s: s._u16(TRAINER_OFF + 0x16), lambda s, v: s._tr16(0x16, v))
    trainer_gender = property(lambda s: s._read(TRAINER_OFF + 0x21, 1)[0] & 1, lambda s, v: s._tr8(0x21, v))

    @property
    def play_time(self):
        """(hours, minutes, seconds)"""
        return self._u16(TRAINER_OFF + 0x24), self.raw[self.base + TRAINER_OFF + 0x26], self.raw[self.base + TRAINER_OFF + 0x27]

    @play_time.setter
    def play_time(self, hms):
        self._write(TRAINER_OFF + 0x24, struct.pack("<HBB", *hms), TRAINER_IDX)

    def change_owner(self, pk, old):
        """If pk was caught by the trainer old = (name, tid, sid), make it belong to the current one.
        Keeps it shiny or not shiny. Returns True if pk changed."""
        if pk.is_empty or (pk.ot_name, pk.tid, pk.sid) != old:
            return False
        shiny = pk.is_shiny
        pk.ot_name, pk.tid, pk.sid, pk.ot_gender = self.trainer_name, self.tid, self.sid, self.trainer_gender
        if shiny and not pk.is_shiny:
            pk.make_shiny()
        elif pk.is_shiny and not shiny:
            pk.pid ^= 0x10000000
        return True

    # ---------- badges ----------
    @property
    def badge_flags(self):
        return self.raw[self.base + BADGE_OFF]

    @badge_flags.setter
    def badge_flags(self, v):
        self._write(BADGE_OFF, bytes([v & 0xFF]), MONEY_IDX)

    @property
    def badges(self):
        return bin(self.badge_flags).count("1")

    # ---------- currencies ----------
    @property
    def money(self):
        return self._u32(MONEY_OFF)

    @money.setter
    def money(self, v):
        self._write(MONEY_OFF, struct.pack("<I", max(0, min(MONEY_MAX, int(v)))), MONEY_IDX)

    @property
    def bp(self):
        return self._u16(BP_OFF)

    @bp.setter
    def bp(self, v):
        self._write(BP_OFF, struct.pack("<H", max(0, min(BP_MAX, int(v)))), BP_IDX)

    # ---------- boxes ----------
    def box_name(self, box):
        if box < 24:
            off = BOXNAMES[0][0] + 4 + box * 0x28
        else:
            off = BOXNAMES[1][0] + (box - 24) * 0x28
        return decode_string(self._read(off, 0x28)) or "Box %d" % (box + 1)

    def get_box_mon(self, box, slot):
        off, _, _ = box_block(box)
        return PK5(self._read(off + slot * SIZE_STORED, SIZE_STORED))

    def set_box_mon(self, box, slot, pk):
        off, _, idx = box_block(box)
        if pk is None:
            raw = PK5(None).to_bytes()
        else:
            pk = pk.copy()
            pk.as_stored()
            raw = pk.to_bytes()
        self._write(off + slot * SIZE_STORED, raw, idx)

    # ---------- party ----------
    @property
    def party_count(self):
        return min(6, self._u32(PARTY_OFF + 4))

    def get_party(self):
        return [PK5(self._read(PARTY_OFF + 8 + i * SIZE_PARTY, SIZE_PARTY)) for i in range(self.party_count)]

    def set_party(self, mons):
        """mons: list of up to 6 party-format PK5 objects (with battle stats filled in)."""
        if not 1 <= len(mons) <= 6:
            raise SaveError("The party must have between 1 and 6 Pokémon.")
        blob = bytearray()
        for pk in mons:
            if not pk.party:
                raise SaveError("Party Pokémon is missing battle stats.")
            blob += pk.to_bytes()
        blob += bytes(SIZE_PARTY * (6 - len(mons)))  # unused party slots are zero-filled
        self._write(PARTY_OFF + 4, struct.pack("<I", len(mons)), PARTY_IDX)
        self._write(PARTY_OFF + 8, bytes(blob), PARTY_IDX)

    # ---------- bag ----------
    def get_pocket(self, p):
        _, off, n, _ = POCKETS[p]
        out = []
        for i in range(n):
            item, qty = struct.unpack_from("<HH", self.raw, self.base + BAG_OFF + off + i * 4)
            if item:
                out.append([item, qty])
        return out

    def set_pocket(self, p, items):
        _, off, n, maxq = POCKETS[p]
        items = [(it, max(1, min(maxq, q))) for it, q in items if it][:n]
        blob = b"".join(struct.pack("<HH", it, q) for it, q in items)
        blob += bytes(4 * (n - len(items)))
        self._write(BAG_OFF + off, blob, BAG_IDX)

    # ---------- writing ----------
    def _fix_checksums(self):
        blocks = self._block_list()
        for idx in self.dirty:
            off, ln = blocks[idx]
            c = crc16(self._read(off, ln))
            struct.pack_into("<H", self.raw, self.base + off + ln + 2, c)
            struct.pack_into("<H", self.raw, self.base + TABLE_OFF + idx * 2, c)
        tbl = self._read(TABLE_OFF, TABLE_ENTRIES * 2)
        struct.pack_into("<H", self.raw, self.base + TABLE_CRC_OFF, crc16(tbl))
        self.dirty.clear()

    def save(self, path=None):
        self._fix_checksums()
        # keep both copies identical so the game sees the same data whichever it loads
        src = bytes(self.raw[self.base:self.base + COPY_SPAN])
        for b in COPY_BASES:
            self.raw[b:b + COPY_SPAN] = src
        self._reseal()
        if not self.seal_ok():
            raise SaveError("Sealing check failed after saving; nothing was written.")
        with open(path or self.path, "wb") as f:
            f.write(self.raw)
            f.write(self.trailer)
