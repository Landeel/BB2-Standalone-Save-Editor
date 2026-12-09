"use strict";
/* Boundless Black 2 save file (expanded Black 2 layout). Port of save5.py; see docs/SAVE_FORMAT.md. */
(function () {
  const { u16, u32, w16, w32, crc16, PK5, SIZE_STORED, SIZE_PARTY, decodeString, encodeString } = BB2;

  const RAW_SIZE = 0x100000, COPY_BASES = [0x00000, 0xc5000], COPY_SPAN = 0x36300;
  const TABLE_OFF = 0x36200, TABLE_ENTRIES = 90;
  const TABLE_CRC_OFF = TABLE_OFF + TABLE_ENTRIES * 2 + 0x0e, TABLE_COUNTER_OFF = TABLE_OFF + TABLE_ENTRIES * 2;
  const BOX_COUNT = 40, BOX_SLOTS = 30, BOX_LEN = BOX_SLOTS * SIZE_STORED;
  const PARTY_OFF = 0x18e00, PARTY_IDX = 26, BAG_OFF = 0x18400, BAG_IDX = 25, TRAINER_OFF = 0x19400;
  const MONEY_OFF = 0x21100, MONEY_IDX = 52, MONEY_MAX = 9999999, BADGE_OFF = 0x21104;
  const BP_OFF = 0x21b00, BP_IDX = 57, BP_MAX = 9999;
  const POCKETS = [  // name, offset in bag block, slot count, max quantity
    ["Items", 0x000, 310, 999], ["Key Items", 0x4d8, 83, 1], ["TMs & HMs", 0x624, 109, 1],
    ["Medicine", 0x7d8, 48, 999], ["Berries", 0x898, 64, 999]];

  const BLOCKS = [[0x0, 0x3e0]];
  for (let i = 0; i < 24; i++) BLOCKS.push([0x400 + i * 0x1000, 0xff0]);
  BLOCKS.push([0x18400, 0x9ec], [0x18e00, 0x534], [0x19400, 0xb0], [0x19500, 0xa8], [0x19600, 0x1338],
    [0x1aa00, 0x7c4], [0x1b200, 0xd54], [0x1c000, 0x94], [0x1c100, 0x658], [0x1c800, 0xa94],
    [0x1d300, 0x1ac], [0x1d500, 0x3ec], [0x1d900, 0x5c], [0x1da00, 0x1e0], [0x1dc00, 0xa8],
    [0x1dd00, 0x460], [0x1e200, 0x1400], [0x1f700, 0x2a4], [0x1fa00, 0xe0], [0x1fb00, 0x34c],
    [0x1ff00, 0x4e0], [0x20400, 0xf8], [0x20500, 0x2fc], [0x20800, 0x94], [0x20900, 0x35c],
    [0x20d00, 0x1d4], [0x20f00, 0x1e0], [0x21100, 0xf0], [0x21200, 0x1b4], [0x21400, 0x4dc],
    [0x21900, 0x34], [0x21a00, 0x3c], [0x21b00, 0x1ac], [0x21d00, 0xb90], [0x22900, 0xac],
    [0x22a00, 0x850], [0x23300, 0x284], [0x23600, 0x10], [0x23700, 0xa8], [0x23800, 0x16c],
    [0x23a00, 0x80], [0x23b00, 0xfc], [0x23c00, 0x16a8], [0x25300, 0x498], [0x25800, 0x60],
    [0x25900, 0xfc], [0x25a00, 0x3e4], [0x25e00, 0xf0]);
  for (let i = 0; i < 16; i++) BLOCKS.push([0x25f00 + i * 0x1000, 0xff0]);
  BLOCKS.push([0x35f00, 0x290]);
  if (BLOCKS.length !== TABLE_ENTRIES) throw new Error("block table size");

  const DEXEXT_SLOTS = [0x80000, 0xa0000];
  /* Pokédex: the original block (species 1-649) and the hack's dex in the live B2DEXEXT payload hold the
     same flags, and the payload also keeps a copy of the original block. See the notes in save5.py. */
  const blockIdx = (off) => BLOCKS.findIndex(([o]) => o === off);
  const DEX_OFF = 0x21400, DEX_LEN = 0x4dc, DEX_IDX = blockIdx(DEX_OFF);
  const DEX_FIELD = 0x08, DEX_FIELD_LEN = 0x54, DEX_LANG = 0x328, DEX_LAST = 649, DEX_LANG_LAST = 493;
  const EXT_FIELD_LEN = 0x200, EXT_LANG = 0x1200, EXT_FORMS = 0x2000, EXT_DEX_COPY = 0x4000, EXT_MAX = 0x1000;
  const F_CAUGHT = 0, F_SEEN = 1, F_SHOWN = 5;  // seen / shown: male, female, shiny male, shiny female
  const LANG_INDEX = { 1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 7: 5, 8: 6 };
  const DEX = { UNSEEN: 0, SEEN: 1, CAUGHT: 2 };
  const TRAINER_IDX = blockIdx(TRAINER_OFF), RIVAL_OFF = 0x23ba4, RIVAL_IDX = blockIdx(0x23b00), NAME_MAX = 7;
  const DIGEST_SALT = new TextEncoder().encode("B2DEX-native-v2\0");

  const boxBlock = (box) => box < 24 ? [0x400 + box * 0x1000, BOX_LEN, 1 + box] : [0x25f00 + (box - 24) * 0x1000, BOX_LEN, 73 + (box - 24)];

  class SaveError extends Error {}

  class BB2Save {
    constructor(bytes, name) {
      if (bytes.length < RAW_SIZE)
        throw new SaveError(`This save is ${BB2.fmt(bytes.length)} bytes. A Boundless Black 2 save should be at least 1 MB.\n` +
          "(A normal 512 KB Black 2 save can be opened with PKHeX.)");
      this.name = name;
      this.raw = bytes.slice(0, RAW_SIZE);
      this.trailer = bytes.slice(RAW_SIZE);  // DeSmuME footer, kept as-is
      this.base = this._pickCopy();
      this.dirty = new Set();
    }
    _u16(o) { return u16(this.raw, this.base + o); }
    _u32(o) { return u32(this.raw, this.base + o); }
    _tableOk(base) {
      return crc16(this.raw.subarray(base + TABLE_OFF, base + TABLE_OFF + TABLE_ENTRIES * 2)) === u16(this.raw, base + TABLE_CRC_OFF);
    }
    _pickCopy() {
      const ok = COPY_BASES.filter((b) => this._tableOk(b));
      if (!ok.length) throw new SaveError("Couldn't find a valid save checksum table at 0x36200.\nThis doesn't look like the Boundless Black 2 layout this editor knows.");
      let best = ok[0];
      for (const b of ok) if (u32(this.raw, b + TABLE_COUNTER_OFF) > u32(this.raw, best + TABLE_COUNTER_OFF)) best = b;
      return best;
    }
    _read(off, n) { return this.raw.subarray(this.base + off, this.base + off + n); }
    _write(off, data, idx) { this.raw.set(data, this.base + off); this.dirty.add(idx); }

    /* ---- hack integrity seal (B2DEXEXT) ---- */
    mainDigest() {
      const h = new BB2.Sha256().update(DIGEST_SALT), hdr = new Uint8Array(8);
      BLOCKS.forEach(([off, ln], i) => { w32(hdr, 0, i); w32(hdr, 4, ln); h.update(hdr); h.update(this._read(off, ln)); });
      h.update(this._read(TABLE_OFF, 0xc4));
      return h.digest();
    }
    _liveDexext() {
      const counter = this._u32(TABLE_COUNTER_OFF);
      for (const slot of DEXEXT_SLOTS)
        if (BB2.ascii(this.raw, slot, 8) === "B2DEXEXT" && u32(this.raw, slot + 0x14) === counter) return slot;
      return null;
    }
    sealOk() {
      const slot = this._liveDexext();
      if (slot === null) return false;
      const d = this.mainDigest();
      return d.every((v, i) => this.raw[slot + 0x34 + i] === v);
    }
    _reseal() {
      const slot = this._liveDexext();
      if (slot === null) throw new SaveError("Couldn't find the B2DEXEXT slot that matches this save's counter, so the save can't be sealed. Nothing was written.");
      const hdr = this.raw.slice(slot, slot + 0x80), plen = u32(hdr, 0x0c);
      hdr.set(this.mainDigest(), 0x34);
      hdr.fill(0, 0x54, 0x74);
      hdr.set(BB2.sha256(hdr, this.raw.subarray(slot + 0x80, slot + 0x80 + plen)), 0x54);
      this.raw.set(hdr, slot);
    }
    verify() {
      const bad = [];
      BLOCKS.forEach(([off, ln], idx) => {
        const c = crc16(this._read(off, ln));
        if (c !== this._u16(off + ln + 2) || c !== this._u16(TABLE_OFF + idx * 2)) bad.push(`${idx} @0x${off.toString(16)}`);
      });
      if (!this._tableOk(this.base)) bad.push("table");
      return bad;
    }

    /* ---- Pokédex ---- */
    /** null if this save's Pokédex can be edited, else why not. */
    dexProblem() {
      const slot = this._liveDexext();
      if (slot === null) return "The hack's Pokédex data doesn't match this save's counter.";
      if (u32(this.raw, slot + 0x0c) < EXT_DEX_COPY + DEX_LEN || u32(this.raw, slot + 0x10) !== EXT_MAX)
        return "The hack's Pokédex data has a layout this editor doesn't know.";
      const copy = slot + 0x80 + EXT_DEX_COPY, main = this._read(DEX_OFF, DEX_LEN);
      if (this._u32(DEX_OFF) !== 0xbeefcafe || !main.every((v, i) => this.raw[copy + i] === v))
        return "The two copies of this save's Pokédex don't agree.";
      return null;
    }
    _putBit(o, mask, on) { if (on) this.raw[o] |= mask; else this.raw[o] &= ~mask; }
    /** Read (on undefined) or set one flag in the hack's dex, and in the original one for species 1-649. */
    _dexBit(field, sp, on) {
      const o = this._liveDexext() + 0x80 + field * EXT_FIELD_LEN + (sp >> 3), mask = 1 << (sp & 7);
      if (on === undefined) return !!(this.raw[o] & mask);
      this._putBit(o, mask, on);
      if (sp <= DEX_LAST) {
        const b = sp - 1;
        this._putBit(this.base + DEX_OFF + DEX_FIELD + field * DEX_FIELD_LEN + (b >> 3), 1 << (b & 7), on);
      }
    }
    _dexLang(sp, lang, on) {
      if (sp > DEX_LANG_LAST) return;
      this._putBit(this._liveDexext() + 0x80 + EXT_LANG + lang * EXT_FIELD_LEN + (sp >> 3), 1 << (sp & 7), on);
      const b = (sp - 1) * 7 + lang;
      this._putBit(this.base + DEX_OFF + DEX_LANG + (b >> 3), 1 << (b & 7), on);
    }
    dexState(sp) {
      if (this._dexBit(F_CAUGHT, sp)) return DEX.CAUGHT;
      return [0, 1, 2, 3].some((k) => this._dexBit(F_SEEN + k, sp)) ? DEX.SEEN : DEX.UNSEEN;
    }
    /** Make a species unseen, seen or caught, keeping what the dex already shows for it. */
    setDexState(sp, state, femaleOnly = false) {
      const was = this.dexState(sp);
      if (state === was) return false;
      const ext = this._liveDexext() + 0x80;
      if (state === DEX.UNSEEN) {
        for (let f = 0; f < 9; f++) this._dexBit(f, sp, false);
        w16(this.raw, ext + EXT_FORMS + sp * 2, 0xffff);
      } else {
        if (was === DEX.UNSEEN) {  // seen as the male (or only) kind, like a first encounter
          const k = femaleOnly ? 1 : 0;
          this._dexBit(F_SEEN + k, sp, true); this._dexBit(F_SHOWN + k, sp, true);
          w16(this.raw, ext + EXT_FORMS + sp * 2, 0);
        }
        this._dexBit(F_CAUGHT, sp, state === DEX.CAUGHT);
      }
      if (state === DEX.CAUGHT) this._dexLang(sp, LANG_INDEX[this._read(TRAINER_OFF + 0x1e, 1)[0]] ?? 1, true);
      else for (let l = 0; l < 7; l++) this._dexLang(sp, l, false);
      this.dirty.add(DEX_IDX);
      this.raw.set(this._read(DEX_OFF, DEX_LEN).slice(), ext + EXT_DEX_COPY);
      return true;
    }

    /* ---- trainer, badges, currencies ---- */
    get trainerName() { return decodeString(this._read(TRAINER_OFF + 4, 16), 0, 16); }
    set trainerName(v) { this._write(TRAINER_OFF + 4, encodeString(v, 8), TRAINER_IDX); }
    get rivalName() { return decodeString(this._read(RIVAL_OFF, 16), 0, 16); }
    set rivalName(v) { this._write(RIVAL_OFF, encodeString(v, 8), RIVAL_IDX); }
    _tr16(o, v) { const b = new Uint8Array(2); w16(b, 0, v); this._write(TRAINER_OFF + o, b, TRAINER_IDX); }
    get tid() { return this._u16(TRAINER_OFF + 0x14); } set tid(v) { this._tr16(0x14, v); }
    get sid() { return this._u16(TRAINER_OFF + 0x16); } set sid(v) { this._tr16(0x16, v); }
    get trainerGender() { return this._read(TRAINER_OFF + 0x21, 1)[0] & 1; }
    set trainerGender(v) { this._write(TRAINER_OFF + 0x21, [v & 1], TRAINER_IDX); }
    /** [hours, minutes, seconds] */
    get playTime() { const t = this._read(TRAINER_OFF + 0x24, 4); return [u16(t, 0), t[2], t[3]]; }
    set playTime([h, m, sec]) { const b = new Uint8Array([0, 0, m, sec]); w16(b, 0, h); this._write(TRAINER_OFF + 0x24, b, TRAINER_IDX); }
    /** If pk was caught by the trainer old = [name, tid, sid], make it belong to the current one.
        Keeps it shiny or not shiny. Returns true if pk changed. */
    changeOwner(pk, [name, tid, sid]) {
      if (pk.isEmpty || pk.otName !== name || pk.tid !== tid || pk.sid !== sid) return false;
      const shiny = pk.isShiny;
      pk.otName = this.trainerName; pk.tid = this.tid; pk.sid = this.sid; pk.otGender = this.trainerGender;
      if (shiny && !pk.isShiny) pk.makeShiny();
      else if (pk.isShiny && !shiny) pk.pid = (pk.pid ^ 0x10000000) >>> 0;
      return true;
    }
    get badgeFlags() { return this.raw[this.base + BADGE_OFF]; }
    set badgeFlags(v) { this._write(BADGE_OFF, [v & 0xff], MONEY_IDX); }
    get badges() { let n = 0, f = this.badgeFlags; while (f) { n += f & 1; f >>= 1; } return n; }
    get money() { return this._u32(MONEY_OFF); }
    set money(v) { const b = new Uint8Array(4); w32(b, 0, BB2.clamp(Math.trunc(v), 0, MONEY_MAX)); this._write(MONEY_OFF, b, MONEY_IDX); }
    get bp() { return this._u16(BP_OFF); }
    set bp(v) { const b = new Uint8Array(2); w16(b, 0, BB2.clamp(Math.trunc(v), 0, BP_MAX)); this._write(BP_OFF, b, BP_IDX); }

    /* ---- boxes ---- */
    boxName(box) {
      const off = box < 24 ? 4 + box * 0x28 : 0x35f00 + (box - 24) * 0x28;
      return decodeString(this._read(off, 0x28), 0, 0x28) || `Box ${box + 1}`;
    }
    getBoxMon(box, slot) { const [off] = boxBlock(box); return new PK5(this._read(off + slot * SIZE_STORED, SIZE_STORED)); }
    setBoxMon(box, slot, pk) {
      const [off, , idx] = boxBlock(box);
      let raw;
      if (!pk) raw = new PK5(null).toBytes();
      else { pk = pk.copy(); pk.asStored(); raw = pk.toBytes(); }
      this._write(off + slot * SIZE_STORED, raw, idx);
    }

    /* ---- party ---- */
    get partyCount() { return Math.min(6, this._u32(PARTY_OFF + 4)); }
    getParty() {
      const out = [];
      for (let i = 0; i < this.partyCount; i++) out.push(new PK5(this._read(PARTY_OFF + 8 + i * SIZE_PARTY, SIZE_PARTY)));
      return out;
    }
    setParty(mons) {
      if (mons.length < 1 || mons.length > 6) throw new SaveError("The party must have between 1 and 6 Pokémon.");
      const blob = new Uint8Array(SIZE_PARTY * 6);
      mons.forEach((pk, i) => {
        if (!pk.party) throw new SaveError("Party Pokémon is missing battle stats.");
        blob.set(pk.toBytes(), i * SIZE_PARTY);
      });
      const cnt = new Uint8Array(4); w32(cnt, 0, mons.length);
      this._write(PARTY_OFF + 4, cnt, PARTY_IDX);
      this._write(PARTY_OFF + 8, blob, PARTY_IDX);
    }

    /* ---- bag ---- */
    getPocket(p) {
      const [, off, n] = POCKETS[p], out = [];
      for (let i = 0; i < n; i++) {
        const o = this.base + BAG_OFF + off + i * 4, item = u16(this.raw, o);
        if (item) out.push([item, u16(this.raw, o + 2)]);
      }
      return out;
    }
    setPocket(p, items) {
      const [, off, n, maxq] = POCKETS[p];
      const list = items.filter(([it]) => it).map(([it, q]) => [it, BB2.clamp(q, 1, maxq)]).slice(0, n);
      const blob = new Uint8Array(4 * n);
      list.forEach(([it, q], i) => { w16(blob, i * 4, it); w16(blob, i * 4 + 2, q); });
      this._write(BAG_OFF + off, blob, BAG_IDX);
    }

    /* ---- writing ---- */
    _fixChecksums() {
      for (const idx of this.dirty) {
        const [off, ln] = BLOCKS[idx], c = crc16(this._read(off, ln));
        w16(this.raw, this.base + off + ln + 2, c);
        w16(this.raw, this.base + TABLE_OFF + idx * 2, c);
      }
      w16(this.raw, this.base + TABLE_CRC_OFF, crc16(this._read(TABLE_OFF, TABLE_ENTRIES * 2)));
      this.dirty.clear();
    }
    /** Fix checksums, mirror both copies, reseal; return the full file bytes. */
    build() {
      this._fixChecksums();
      const src = this.raw.slice(this.base, this.base + COPY_SPAN);
      for (const b of COPY_BASES) this.raw.set(src, b);
      this._reseal();
      if (!this.sealOk()) throw new SaveError("Sealing check failed after saving; nothing was written.");
      const out = new Uint8Array(this.raw.length + this.trailer.length);
      out.set(this.raw); out.set(this.trailer, this.raw.length);
      return out;
    }
  }

  Object.assign(BB2, { DEX, NAME_MAX, BB2Save, SaveError, POCKETS, BOX_COUNT, BOX_SLOTS, MONEY_MAX, BP_MAX });
})();
