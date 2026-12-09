"use strict";
/* Gen 5 Pokemon data structure (136 bytes stored, 220 bytes in party). Port of pk5.py. */
(function () {
  const { u16, u32, w16, w32 } = BB2;
  const SIZE_STORED = 136, SIZE_PARTY = 220;
  const ORDERS = ["ABCD", "ABDC", "ACBD", "ACDB", "ADBC", "ADCB", "BACD", "BADC", "BCAD", "BCDA",
    "BDAC", "BDCA", "CABD", "CADB", "CBAD", "CBDA", "CDAB", "CDBA", "DABC", "DACB",
    "DBAC", "DBCA", "DCAB", "DCBA"];

  function crypt(data, seed, start, end) {
    const out = new Uint8Array(data);
    seed >>>= 0;
    for (let i = start; i < end; i += 2) {
      seed = (Math.imul(seed, 0x41c64e6d) + 0x6073) >>> 0;
      w16(out, i, u16(out, i) ^ (seed >>> 16));
    }
    return out;
  }

  function shuffle(data, sv, unshuffle) {
    const order = ORDERS[sv], out = new Uint8Array(data);
    "ABCD".split("").forEach((letter, i) => {
      const pos = order.indexOf(letter);
      const [src, dst] = unshuffle ? [8 + pos * 32, 8 + i * 32] : [8 + i * 32, 8 + pos * 32];
      out.set(data.subarray(src, src + 32), dst);
    });
    return out;
  }

  function decrypt(raw) {
    const pid = u32(raw, 0), chk = u16(raw, 6);
    let data = crypt(raw, chk, 8, SIZE_STORED);
    if (raw.length > SIZE_STORED) data = crypt(data, pid, SIZE_STORED, raw.length);
    return shuffle(data, ((pid >>> 13) & 31) % 24, true);
  }

  function encrypt(dec) {
    const pid = u32(dec, 0), chk = u16(dec, 6);
    let data = shuffle(dec, ((pid >>> 13) & 31) % 24, false);
    data = crypt(data, chk, 8, SIZE_STORED);
    if (dec.length > SIZE_STORED) data = crypt(data, pid, SIZE_STORED, dec.length);
    return data;
  }

  function checksum(dec) {
    let s = 0;
    for (let i = 8; i < 136; i += 2) s += u16(dec, i);
    return s & 0xffff;
  }

  function decodeString(b, off, len) {
    let out = "";
    for (let i = off; i + 1 < off + len; i += 2) {
      const c = u16(b, i);
      if (c === 0xffff) break;
      out += c === 0x246d ? "♂" : c === 0x246e ? "♀" : String.fromCharCode(c);
    }
    return out;
  }

  function encodeString(s, maxChars) {
    const chars = Array.from(s).slice(0, maxChars - 1);
    const out = new Uint8Array(maxChars * 2).fill(0xff);
    chars.forEach((ch, i) => w16(out, i * 2, ch === "♂" ? 0x246d : ch === "♀" ? 0x246e : ch.charCodeAt(0)));
    return out;
  }

  class PK5 {
    constructor(raw) {
      this.d = raw ? decrypt(raw) : new Uint8Array(SIZE_STORED);
      this.party = this.d.length > SIZE_STORED;
    }
    get isEmpty() { return this.species === 0; }
    get checksumOk() { return checksum(this.d) === u16(this.d, 6); }
    get pid() { return u32(this.d, 0); } set pid(v) { w32(this.d, 0, v >>> 0); }
    get species() { return u16(this.d, 8); } set species(v) { w16(this.d, 8, v); }
    get heldItem() { return u16(this.d, 0x0a); } set heldItem(v) { w16(this.d, 0x0a, v); }
    get tid() { return u16(this.d, 0x0c); } set tid(v) { w16(this.d, 0x0c, v); }
    get sid() { return u16(this.d, 0x0e); } set sid(v) { w16(this.d, 0x0e, v); }
    get exp() { return u32(this.d, 0x10); } set exp(v) { w32(this.d, 0x10, v >>> 0); }
    get friendship() { return this.d[0x14]; } set friendship(v) { this.d[0x14] = v & 255; }
    get nature() { return this.d[0x41]; } set nature(v) { this.d[0x41] = v & 255; }
    get ball() { return this.d[0x83]; } set ball(v) { this.d[0x83] = v & 255; }

    // Boundless Black 2 abilities above 255: 01 'B2A' <high byte> in bytes 0x43-0x47.
    get ability() {
      const d = this.d;
      return d[0x44] === 0x42 && d[0x45] === 0x32 && d[0x46] === 0x41 ? d[0x15] | (d[0x47] << 8) : d[0x15];
    }
    set ability(v) {
      this.d[0x15] = v & 255;
      this.d.set(v > 255 ? [1, 0x42, 0x32, 0x41, v >> 8] : [0, 0, 0, 0, 0], 0x43);
    }
    get form() { return this.d[0x40] >> 3; } set form(v) { this.d[0x40] = (this.d[0x40] & 7) | ((v & 31) << 3); }
    get hiddenAbility() { return !!(this.d[0x42] & 1); } set hiddenAbility(v) { this.d[0x42] = (this.d[0x42] & ~1) | (v ? 1 : 0); }

    getMove(i) { return u16(this.d, 0x28 + i * 2); } setMove(i, v) { w16(this.d, 0x28 + i * 2, v); }
    getPP(i) { return this.d[0x30 + i]; } setPP(i, v) { this.d[0x30 + i] = v & 255; }
    getPPUp(i) { return this.d[0x34 + i]; } setPPUp(i, v) { this.d[0x34 + i] = BB2.clamp(v, 0, 3); }
    getEV(i) { return this.d[0x18 + i]; } setEV(i, v) { this.d[0x18 + i] = BB2.clamp(v, 0, 255); }
    getIV(i) { return (u32(this.d, 0x38) >>> (5 * i)) & 31; }
    setIV(i, v) {
      const w = (u32(this.d, 0x38) & ~(31 << (5 * i))) >>> 0;
      w32(this.d, 0x38, (w | (BB2.clamp(v, 0, 31) << (5 * i))) >>> 0);
    }
    get isEgg() { return !!((u32(this.d, 0x38) >>> 30) & 1); }
    get isNicknamed() { return !!(u32(this.d, 0x38) >>> 31); }
    set isNicknamed(v) { w32(this.d, 0x38, ((u32(this.d, 0x38) & 0x7fffffff) | ((v ? 1 : 0) << 31)) >>> 0); }
    get nickname() { return decodeString(this.d, 0x48, 0x16); }
    set nickname(s) { this.d.set(encodeString(s, 11), 0x48); }
    get otName() { return decodeString(this.d, 0x68, 0x10); }
    set otName(s) { this.d.set(encodeString(s, 8), 0x68); }
    /** Original trainer's gender (0 male, 1 female), kept in the top bit of the met level. */
    get otGender() { return this.d[0x84] >> 7; } set otGender(v) { this.d[0x84] = (this.d[0x84] & 0x7f) | ((v & 1) << 7); }
    get isShiny() { const p = this.pid; return (this.tid ^ this.sid ^ (p >>> 16) ^ (p & 0xffff)) < 8; }
    makeShiny() {
      const low = this.pid & 0xffff, high = this.tid ^ this.sid ^ low;
      this.pid = ((high << 16) | low) >>> 0;
    }
    setGenderFromRatio(ratio) {
      let g = this.d[0x40] & ~0x06;
      if (ratio === 255) g |= 0x04;
      else if (ratio === 254 || (ratio !== 0 && (this.pid & 0xff) < ratio)) g |= 0x02;
      this.d[0x40] = g;
    }
    /** want: 0 male, 1 female. Rewrites the PID's low byte so the gender sticks. */
    setGender(want, ratio) {
      if (ratio === 0 || ratio === 254 || ratio === 255) return;
      let low = this.pid & 0xff;
      if (!!want !== low < ratio) {
        low = want ? Math.floor(Math.random() * ratio) : ratio + Math.floor(Math.random() * (256 - ratio));
        this.pid = ((this.pid & 0xffffff00) | low) >>> 0;
      }
      this.setGenderFromRatio(ratio);
    }
    get genderSymbol() { return this.d[0x40] & 4 ? "-" : this.d[0x40] & 2 ? "♀" : "♂"; }

    asParty() {
      if (!this.party) { const d = new Uint8Array(SIZE_PARTY); d.set(this.d); this.d = d; this.party = true; }
    }
    asStored() { this.d = this.d.slice(0, SIZE_STORED); this.party = false; }
    /** stats = [HP, Atk, Def, Spe, SpA, SpD]; heals to full and clears status. */
    setPartyStats(level, stats) {
      this.asParty();
      w32(this.d, 0x88, 0);
      this.d[0x8c] = level;
      w16(this.d, 0x8e, stats[0]);
      stats.forEach((v, i) => w16(this.d, 0x90 + i * 2, v));
    }
    copy() { const c = new PK5(null); c.d = new Uint8Array(this.d); c.party = this.party; return c; }
    toBytes() { w16(this.d, 6, checksum(this.d)); return encrypt(this.d); }
  }

  Object.assign(BB2, { PK5, encodeString, SIZE_STORED, SIZE_PARTY, decodeString, pkChecksum: checksum });
})();
