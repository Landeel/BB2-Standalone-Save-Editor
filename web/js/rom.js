"use strict";
/* Read data out of an NDS ROM (a File/Blob, read in slices): file system, NARCs, Gen 5 text. */
(function () {
  const { u16, u32 } = BB2;

  class NDSRom {
    constructor(blob) { this.blob = blob; }
    async read(off, size) { return new Uint8Array(await this.blob.slice(off, off + size).arrayBuffer()); }
    async init() {
      const hdr = (this.hdr = await this.read(0, 0x200));
      this.gameCode = BB2.ascii(hdr, 0x0c, 4);
      const fntOff = u32(hdr, 0x40), fntSize = u32(hdr, 0x44), fatOff = u32(hdr, 0x48), fatSize = u32(hdr, 0x4c);
      if (!fntSize || fntSize > 0x1000000 || !fatSize || fatSize > 0x1000000) throw new Error("This doesn't look like a Nintendo DS ROM.");
      const fnt = await this.read(fntOff, fntSize), fat = await this.read(fatOff, fatSize);
      this.fat = [];
      for (let i = 0; i < fatSize / 8; i++) this.fat.push([u32(fat, i * 8), u32(fat, i * 8 + 4)]);
      this.paths = {};
      this._walk(fnt, 0xf000, "");
      return this;
    }
    _walk(fnt, dirId, prefix) {
      let pos = u32(fnt, (dirId & 0xfff) * 8), fid = u16(fnt, (dirId & 0xfff) * 8 + 4);
      for (;;) {
        const b = fnt[pos++];
        if (!b) break;
        const name = BB2.ascii(fnt, pos, b & 0x7f);
        pos += b & 0x7f;
        if (b & 0x80) { const sub = u16(fnt, pos); pos += 2; this._walk(fnt, sub, prefix + name + "/"); }
        else this.paths[prefix + name] = fid++;
      }
    }
    async file(path) {
      if (!(path in this.paths)) throw new Error("The ROM has no " + path + ".");
      const [s, e] = this.fat[this.paths[path]];
      return this.read(s, e - s);
    }
    /** ARM9 overlay n, decompressed. */
    async overlay(n) {
      const ovt = await this.read(u32(this.hdr, 0x50) + n * 32, 32), fid = u32(ovt, 0x18);
      const [s, e] = this.fat[fid], data = await this.read(s, e - s);
      return blzDecompress(data) || data;
    }
    async arm9() {
      const off = u32(this.hdr, 0x20), size = u32(this.hdr, 0x2c);
      const data = await this.read(off, size);
      return blzDecompress(data) || data;
    }
  }

  /** Nintendo 'backwards LZ' (ARM9/overlays). Returns null if not compressed. */
  function blzDecompress(data) {
    if (data.length < 8) return null;
    const a = u32(data, data.length - 8), inc = u32(data, data.length - 4);
    const hdr = a >>> 24, enc = a & 0xffffff;
    if (inc === 0 || hdr < 8 || enc > data.length) return null;
    const out = new Uint8Array(data.length + inc);
    out.set(data);
    let src = data.length - hdr, dst = out.length;
    const end = data.length - enc;
    while (src > end) {
      let flags = data[--src];
      for (let k = 0; k < 8; k++) {
        if (src <= end) break;
        if (flags & 0x80) {
          const x = data[src - 1], y = data[src - 2];
          src -= 2;
          const ln = (x >> 4) + 3, disp = (((x & 0xf) << 8) | y) + 3;
          for (let n = 0; n < ln; n++) { dst--; out[dst] = out[dst + disp]; }
        } else { src--; dst--; out[dst] = data[src]; }
        flags = (flags << 1) & 0xff;
      }
    }
    return out;
  }

  function parseNarc(data) {
    if (BB2.ascii(data, 0, 4) !== "NARC") throw new Error("not a NARC");
    let pos = u16(data, 0x0c), entries = [], gmif = 0;
    for (let s = 0; s < 3; s++) {
      const magic = BB2.ascii(data, pos, 4), size = u32(data, pos + 4);
      if (magic === "BTAF") {
        const count = u16(data, pos + 8);
        for (let i = 0; i < count; i++) entries.push([u32(data, pos + 12 + i * 8), u32(data, pos + 16 + i * 8)]);
      } else if (magic === "GMIF") gmif = pos + 8;
      pos += size;
    }
    return entries.map(([s, e]) => data.subarray(gmif + s, gmif + e));
  }

  const SPECIAL = { 0x246d: "♂", 0x246e: "♀", 0x2486: "PK", 0x2487: "MN", 0x2467: "×" };

  function decodeLine(chars) {
    let out = "";
    for (let i = 0; i < chars.length; i++) {
      const c = chars[i];
      if (c === 0xffff) break;
      if (c === 0xfffe) out += "\n";
      else if (c === 0xf000) { if (i + 2 < chars.length) i += 2 + chars[i + 2]; }
      else if (SPECIAL[c]) out += SPECIAL[c];
      else out += String.fromCharCode(c);
    }
    return out;
  }

  /** Lines of a Gen 5 text file (decrypted, first section only). */
  function parseGen5Text(data) {
    const numLines = u16(data, 2), secOff = u32(data, 12), lines = [];
    for (let i = 0; i < numLines; i++) {
      const rel = u32(data, secOff + 4 + i * 8), count = u16(data, secOff + 8 + i * 8), start = secOff + rel;
      if (!count) { lines.push(""); continue; }
      const dec = new Array(count);
      let key = u16(data, start + (count - 1) * 2) ^ 0xffff;
      for (let j = count - 1; j >= 0; j--) {
        dec[j] = u16(data, start + j * 2) ^ key;
        key = ((key >> 3) | (key << 13)) & 0xffff;
      }
      lines.push(decodeLine(dec));
    }
    return lines;
  }

  Object.assign(BB2, { NDSRom, blzDecompress, parseNarc, parseGen5Text });
})();
