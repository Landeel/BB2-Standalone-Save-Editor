"use strict";
/* Decode Nintendo DS graphics (LZ10/LZ11, NCLR palettes, NCGR tiles) and render them to data URLs. */
(function () {
  const { u16, u32 } = BB2;

  function lzDecompress(data) {
    if (!data || !data.length || (data[0] !== 0x10 && data[0] !== 0x11)) return data;
    const kind = data[0];
    let size = data[1] | (data[2] << 8) | (data[3] << 16), pos = 4;
    if (size === 0) { size = u32(data, 4); pos = 8; }
    const out = new Uint8Array(size);
    let n = 0;
    while (n < size) {
      const flags = data[pos++];
      for (let bit = 0; bit < 8 && n < size; bit++) {
        if (flags & (0x80 >> bit)) {
          let length, disp;
          if (kind === 0x10) {
            const b1 = data[pos], b2 = data[pos + 1];
            pos += 2; length = (b1 >> 4) + 3; disp = (((b1 & 0xf) << 8) | b2) + 1;
          } else {
            const b1 = data[pos], ind = b1 >> 4;
            if (ind === 0) {
              const b2 = data[pos + 1], b3 = data[pos + 2];
              length = (((b1 & 0xf) << 4) | (b2 >> 4)) + 0x11; disp = (((b2 & 0xf) << 8) | b3) + 1; pos += 3;
            } else if (ind === 1) {
              const b2 = data[pos + 1], b3 = data[pos + 2], b4 = data[pos + 3];
              length = (((b1 & 0xf) << 12) | (b2 << 4) | (b3 >> 4)) + 0x111; disp = (((b3 & 0xf) << 8) | b4) + 1; pos += 4;
            } else {
              const b2 = data[pos + 1];
              length = ind + 1; disp = (((b1 & 0xf) << 8) | b2) + 1; pos += 2;
            }
          }
          for (let k = 0; k < length && n < size; k++) { out[n] = out[n - disp]; n++; }
        } else out[n++] = data[pos++];
      }
    }
    return out;
  }

  function chunk(data, magic) {
    let pos = u16(data, 0x0c);
    while (pos + 8 <= data.length) {
      const size = u32(data, pos + 4);
      if (BB2.ascii(data, pos, 4) === magic) return pos;
      if (!size) break;
      pos += size;
    }
    throw new Error("chunk " + magic + " not found");
  }

  /** List of palettes; each a list of [r, g, b]. */
  function parseNclr(data) {
    data = lzDecompress(data);
    const c = chunk(data, "TTLP"), depth = u32(data, c + 8), size = u32(data, c + 16);
    const raw = data.subarray(c + 0x18, c + 0x18 + size), colors = [];
    for (let i = 0; i + 1 < raw.length; i += 2) {
      const v = u16(raw, i), r = v & 31, g = (v >> 5) & 31, b = (v >> 10) & 31;
      colors.push([(r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)]);
    }
    const per = depth === 4 ? 256 : 16, pals = [];
    for (let i = 0; i < colors.length; i += per) pals.push(colors.slice(i, i + per));
    return pals;
  }

  /** {w, h, px} — 4bpp or 8bpp, tiled or linear. */
  function parseNcgr(data, widthPx) {
    data = lzDecompress(data);
    const c = chunk(data, "RAHC");
    const ty = u16(data, c + 8), tx = u16(data, c + 10), depth = u32(data, c + 12);
    const tiled = u32(data, c + 0x14), size = u32(data, c + 0x18);
    const raw = data.subarray(c + 0x20, c + 0x20 + size), bpp4 = depth === 3;
    const px = new Uint8Array(bpp4 ? raw.length * 2 : raw.length);
    if (bpp4) for (let i = 0; i < raw.length; i++) { px[i * 2] = raw[i] & 15; px[i * 2 + 1] = raw[i] >> 4; }
    else px.set(raw);
    let w, h;
    if (ty === 0xffff || tx === 0xffff) { w = widthPx || 32; h = Math.floor(px.length / w); }
    else { w = tx * 8; h = ty * 8; }
    if (tiled & 0xff) return { w, h, px: px.subarray(0, w * h) };
    const out = new Uint8Array(w * h), tilesX = w >> 3;
    for (let t = 0; t < px.length >> 6; t++) {
      const tx0 = (t % tilesX) * 8, ty0 = Math.floor(t / tilesX) * 8;
      if (ty0 >= h) break;
      for (let y = 0; y < 8; y++) out.set(px.subarray(t * 64 + y * 8, t * 64 + y * 8 + 8), (ty0 + y) * w + tx0);
    }
    return { w, h, px: out };
  }

  /** Gen 5 static battle sprite: 144 tiles in four OAM blocks, assembled to 96x96. */
  function assemble96(data) {
    data = lzDecompress(data);
    const c = chunk(data, "RAHC"), size = u32(data, c + 0x18);
    const raw = data.subarray(c + 0x20, c + 0x20 + size);
    const px = new Uint8Array(raw.length * 2);
    for (let i = 0; i < raw.length; i++) { px[i * 2] = raw[i] & 15; px[i * 2 + 1] = raw[i] >> 4; }
    const out = new Uint8Array(96 * 96);
    let t = 0;
    for (const [bx, by, bw, bh] of [[0, 0, 8, 8], [64, 0, 4, 8], [0, 64, 8, 4], [64, 64, 4, 4]])
      for (let ty = 0; ty < bh; ty++)
        for (let tx = 0; tx < bw; tx++, t++)
          for (let y = 0; y < 8; y++)
            out.set(px.subarray(t * 64 + y * 8, t * 64 + y * 8 + 8), (by + ty * 8 + y) * 96 + bx + tx * 8);
    return { w: 96, h: 96, px: out };
  }

  let canvas = null;
  /** PNG data URL (index 0 transparent). */
  function toDataURL(w, h, px, palette) {
    canvas = canvas || document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d"), img = ctx.createImageData(w, h), d = img.data;
    for (let i = 0; i < w * h; i++) {
      const v = px[i];
      if (v && v < palette.length) { const c = palette[v]; d[i * 4] = c[0]; d[i * 4 + 1] = c[1]; d[i * 4 + 2] = c[2]; d[i * 4 + 3] = 255; }
    }
    ctx.putImageData(img, 0, 0);
    return canvas.toDataURL("image/png");
  }

  Object.assign(BB2, { lzDecompress, parseNclr, parseNcgr, assemble96, toDataURL });
})();
