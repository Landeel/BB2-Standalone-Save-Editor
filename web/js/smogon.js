"use strict";
/* Parse Smogon / Pokemon Showdown sets and match names to the ROM. Port of smogon.py. */
(function () {
  const STAT_KEYS = { hp: 0, atk: 1, def: 2, spe: 3, spa: 4, spd: 5 };  // -> PK5 store order
  const BATTLE_ONLY = /-(mega(-[xyz])?|primal|gmax|eternamax)$/i;
  const REGIONAL = /-(alola|alolan|galar|galarian|hisui|hisuian|paldea|paldean)(-\w+)?$/i;
  const ALIASES = { feintattack: "faintattack", highjumpkick: "hijumpkick", visegrip: "vicegrip", nidoranf: "nidoran♀", nidoranm: "nidoran♂" };

  function norm(s) {
    s = s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/♀/g, "f").replace(/♂/g, "m");
    return s.replace(/[^a-z0-9]/g, "");
  }

  class NameIndex {
    constructor(names, valid = () => true) {
      this.byNorm = new Map();
      names.forEach((n, i) => {
        if (i === 0 || !n || !valid(i, n)) return;
        const k = norm(n);
        if (!this.byNorm.has(k)) this.byNorm.set(k, i);
      });
      this.names = names;
    }
    /** [id, note] — note explains a fuzzy match; [null, reason] if nothing fits. */
    find(text) {
      let k = norm(text);
      if (!k) return [null, "empty name"];
      k = norm(ALIASES[k] || k);
      if (this.byNorm.has(k)) return [this.byNorm.get(k), null];
      // Gen 5 cuts long names ("Fletchindr"): accept a stored name that's a long-enough prefix
      let best = null;
      for (const n of this.byNorm.keys()) if (n.length >= 7 && k.startsWith(n) && (!best || n.length > best.length)) best = n;
      if (best) return [this.byNorm.get(best), null];
      const close = BB2.getCloseMatches(k, [...this.byNorm.keys()], 1, 0.82);
      if (close.length) { const i = this.byNorm.get(close[0]); return [i, `'${text}' matched to '${this.names[i]}'`]; }
      return [null, `'${text}' isn't in this ROM`];
    }
  }

  function parseSet(text) {
    const lines = text.trim().split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    if (!lines.length) throw new Error("Paste a set first.");
    const s = { nickname: null, species: null, gender: null, item: null, ability: null, level: null, shiny: false,
      happiness: null, nature: null, evs: {}, ivs: {}, moves: [], hpType: null };
    let head = lines[0];
    const at = head.lastIndexOf("@");
    if (at >= 0) { s.item = head.slice(at + 1).trim(); head = head.slice(0, at); }
    head = head.trim();
    let m = /\((M|F)\)\s*$/.exec(head);
    if (m) { s.gender = m[1]; head = head.slice(0, m.index).trim(); }
    m = /^(.*?)\s*\(([^()]+)\)\s*$/.exec(head);
    if (m) { s.nickname = m[1].trim() || null; s.species = m[2].trim(); } else s.species = head;
    for (const line of lines.slice(1)) {
      const low = line.toLowerCase();
      const after = () => line.slice(line.indexOf(":") + 1);
      if (line.startsWith("-")) {
        let mv = line.slice(1).trim();
        const hp = /hidden power\s*\[?\s*(\w+)\s*\]?/i.exec(mv);
        if (hp) { s.hpType = hp[1][0].toUpperCase() + hp[1].slice(1).toLowerCase(); mv = "Hidden Power"; }
        if (mv) s.moves.push(mv.split("/")[0].trim());
      } else if (low.startsWith("ability:")) s.ability = after().trim();
      else if (low.startsWith("level:")) s.level = parseInt(after().replace(/\D/g, "") || "100", 10);
      else if (low.startsWith("shiny:")) s.shiny = low.includes("yes");
      else if (low.startsWith("happiness:") || low.startsWith("friendship:")) s.happiness = parseInt(after().replace(/\D/g, "") || "255", 10);
      else if (low.startsWith("evs:") || low.startsWith("ivs:")) {
        const target = low.startsWith("evs:") ? s.evs : s.ivs;
        for (const part of after().split("/")) {
          const pm = /^\s*(\d+)\s*([A-Za-z]+)/.exec(part);
          if (pm && pm[2].toLowerCase() in STAT_KEYS) target[STAT_KEYS[pm[2].toLowerCase()]] = parseInt(pm[1], 10);
        }
      } else if (low.endsWith(" nature")) s.nature = line.slice(0, -" nature".length).trim();
    }
    s.moves = s.moves.slice(0, 4);
    return s;
  }

  /** 'Absol-Mega-Z' -> ['Absol', 'mega', null]; 'Zigzagoon-Galar' -> ['Zigzagoon', null, 'galar']. */
  function splitSpecies(name) {
    let battle = null, regional = null, m = BATTLE_ONLY.exec(name);
    if (m) { battle = m[1].toLowerCase(); name = name.slice(0, m.index); }
    m = REGIONAL.exec(name);
    if (m) { regional = m[1].toLowerCase(); name = name.slice(0, m.index); }
    return [name, battle, regional];
  }

  /** [evs in store order, note]. mode: 'auto', 'evs' or 'sp' (Champions stat points). */
  function evsFromSet(evs, mode) {
    const vals = [0, 1, 2, 3, 4, 5].map((i) => evs[i] || 0), sum = (a) => a.reduce((x, y) => x + y, 0);
    const has = Object.keys(evs).length > 0;
    const isSP = mode === "sp" || (mode === "auto" && has && Math.max(...vals) <= 32 && sum(vals) <= 66 && vals.some((v) => v !== 0 && v !== 4));
    if (isSP) {
      const out = vals.map((v) => (v > 0 ? Math.min(252, 8 * v - 4) : 0));
      while (sum(out) > 510) {
        let i = -1;
        out.forEach((v, k) => { if (v > 0 && (i < 0 || v < out[i])) i = k; });
        out[i] -= Math.min(out[i], sum(out) - 510);
      }
      return [out, "EVs read as Champions stat points and converted (1 point = 8 EVs; 32 = 252)."];
    }
    const out = vals.map((v) => BB2.clamp(v, 0, 252));
    return [out, sum(out) > 510 ? `EV total is ${sum(out)} (over 510).` : null];
  }

  Object.assign(BB2, { NameIndex, parseSet, splitSpecies, evsFromSet, normName: norm });
})();
