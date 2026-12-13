"use strict";
/* Name lists and species data from the Boundless Black 2 ROM. Port of gamedata.py.
   extractRom() pulls just the parts the editor needs (~50 MB of a 537 MB ROM) so they can be
   cached in the browser; GameData is built from that bundle. */
(function () {
  const { u16, parseNarc, parseGen5Text, parseNclr, parseNcgr, assemble96, toDataURL } = BB2;

  const TEXT_NARC = "a/0/0/2";
  const TXT = { species: 90, moves: 403, abilities: 374, items: 64, natures: 27, itemDesc: 63, moveDesc: 402 };
  const NARCS = { personal: "a/0/1/6", moves: "a/0/2/1", itemData: "a/0/2/4", itemIcons: "a/0/2/5", sprites: "a/0/0/4", icons: "a/0/0/7",
    levelup: "a/0/1/8", evos: "a/0/1/9", eggs: "a/1/2/4" };
  const TUTOR_OVERLAY = 36;
  // Personal 0x28: bits 0-94 TM01-TM95, 95-100 HM01-HM06. TM96+ that teach tutor moves follow the tutor bits.
  const SPECIAL_TUTORS = ["Grass Pledge", "Fire Pledge", "Water Pledge", "Frenzy Plant", "Blast Burn", "Hydro Cannon", "Draco Meteor"];
  const ITEM_POCKET_MAP = { 0: 0, 1: 3, 2: 2, 3: 4, 4: 1 };  // ROM pocket id -> POCKETS index
  const NEW_ITEM_FIRST = 639, NEW_ITEM_LAST = 823, NEW_ICON_FIRST = 1029;
  const VANILLA_FORM_FIRST_BLOCK = 685, FORM_SPRITE_FIRST_BLOCK = 1127;
  const UNOWN = 201, ARCEUS = 493, ARCEUS_TYPE_FORMS = 16;
  // Personal 685-709 are the original game's alternate forms; the hack's species run 710-1221
  // and its alternate forms start at 1222.
  const VANILLA_FORMS_FIRST = 685, HACK_SPECIES_FIRST = 710, HACK_FORMS_FIRST = 1222;
  const BALL_ITEM_IDS = [0, ...Array.from({ length: 16 }, (_, i) => i + 1), ...Array.from({ length: 8 }, (_, i) => 492 + i), 576];
  const BUNDLE_VERSION = 3;  // 2: learnsets, egg moves, evolutions, tutor table; 3: reload for game v1.1.0

  /** Read the needed files out of the ROM. progress(fraction, text) is optional. */
  async function extractRom(blob, progress = () => {}) {
    const rom = await new BB2.NDSRom(blob).init();
    if (!(TEXT_NARC in rom.paths) || !(NARCS.personal in rom.paths)) throw new Error("This ROM doesn't have the Pokémon Black 2 file layout.");
    const bundle = { version: BUNDLE_VERSION, gameCode: rom.gameCode, size: blob.size, name: blob.name || "", texts: {}, narcs: {} };
    progress(0.05, "Reading text…");
    const texts = parseNarc(await rom.file(TEXT_NARC));
    for (const [k, i] of Object.entries(TXT)) bundle.texts[k] = texts[i].slice();
    const names = Object.keys(NARCS);
    for (let n = 0; n < names.length; n++) {
      progress(0.1 + 0.75 * (n / names.length), "Reading " + names[n] + "…");
      bundle.narcs[names[n]] = await rom.file(NARCS[names[n]]);
    }
    progress(0.9, "Reading game code…");
    bundle.arm9 = await rom.arm9();
    try { bundle.tutorOverlay = await rom.overlay(TUTOR_OVERLAY); } catch (e) { bundle.tutorOverlay = new Uint8Array(0); }
    const sp = parseGen5Text(bundle.texts.species);
    if (sp.length < 900) throw new Error("This looks like a normal Black 2 ROM, not Boundless Black 2 (it has only " + sp.length + " species).");
    progress(1, "Done");
    return bundle;
  }

  class Personal {
    constructor(raw) {
      this.raw = raw;
      this.base = Array.from(raw.subarray(0, 6));  // HP, Atk, Def, Spe, SpA, SpD
      this.gender = raw[0x12];
      this.growth = raw[0x15];
      this.formIndex = u16(raw, 0x1c);
      this.formCount = raw[0x20];
      this.formSprite = u16(raw, 0x1e);
      const lo = [raw[0x18], raw[0x19], raw[0x1a]];
      let hi = [0, 0, 0];
      // Hack extension for abilities > 255: "B2" at 0x39, then one flag byte per slot at 0x35-0x37.
      if (raw[0x39] === 0x42 && raw[0x3a] === 0x32) hi = [0, 1, 2].map((k) => raw[0x35 + k] & 1);
      this.abilities = lo.map((v, k) => v | (hi[k] << 8));
    }
    get bst() { return this.base.reduce((a, b) => a + b, 0); }
  }

  function expForLevel(growth, n) {
    if (n <= 1) return 0;
    const c = n ** 3, fl = Math.floor;
    switch (growth) {
      case 0: return c;
      case 1:
        if (n < 50) return fl((c * (100 - n)) / 50);
        if (n < 68) return fl((c * (150 - n)) / 100);
        if (n < 98) return fl((c * fl((1911 - 10 * n) / 3)) / 500);
        return fl((c * (160 - n)) / 100);
      case 2:
        if (n < 15) return fl((c * (fl((n + 1) / 3) + 24)) / 50);
        if (n < 36) return fl((c * (n + 14)) / 50);
        return fl((c * (fl(n / 2) + 32)) / 50);
      case 3: return Math.max(0, fl((6 * c) / 5) - 15 * n * n + 100 * n - 140);
      case 4: return fl((4 * c) / 5);
      case 5: return fl((5 * c) / 4);
      default: return c;
    }
  }
  function levelForExp(growth, exp) {
    let lv = 1;
    while (lv < 100 && expForLevel(growth, lv + 1) <= exp) lv++;
    return lv;
  }

  class GameData {
    constructor(bundle) {
      const T = (k) => parseGen5Text(bundle.texts[k]);
      this.species = T("species"); this.moves = T("moves"); this.abilities = T("abilities");
      this.items = T("items"); this.natures = T("natures").slice(0, 25);
      this.itemDesc = T("itemDesc"); this.moveDesc = T("moveDesc");
      this.personal = parseNarc(bundle.narcs.personal).map((p) => new Personal(p));
      const moveData = parseNarc(bundle.narcs.moves);
      this.movePP = moveData.map((m) => (m.length > 5 ? m[5] : 0));
      this.moveType = moveData.map((m) => (m.length ? m[0] : 0));
      this.movePower = moveData.map((m) => (m.length > 3 ? m[3] : 0));
      this.itemPocket = parseNarc(bundle.narcs.itemData).map((d) => (d.length >= 10 ? ITEM_POCKET_MAP[(u16(d, 8) >> 7) & 0xf] ?? 0 : 0));
      this.itemIconFiles = parseNarc(bundle.narcs.itemIcons);
      this.spriteFiles = parseNarc(bundle.narcs.sprites);
      this.iconFiles = parseNarc(bundle.narcs.icons);
      this.iconPals = parseNclr(this.iconFiles[0]);
      this.tmMoves = new Map(); this.stones = []; this.itemIconTable = [];
      try { this._loadCodeTables(bundle.arm9); } catch (e) { console.warn("code tables", e); }
      try { this._loadLearnsets(bundle); } catch (e) { console.warn("learnsets", e); this.levelup = []; this.evos = []; this.eggs = []; this.tutorGroups = [[], [], [], []]; }
      this.balls = BALL_ITEM_IDS.map((i) => (i ? this.itemName(i) : "(none)"));
      this.cache = new Map();
    }

    _loadCodeTables(arm9) {
      const mv = {};
      this.moves.forEach((n, i) => { if (!(n in mv)) mv[n] = i; });
      const hm = BB2.packU16(...["Cut", "Fly", "Surf", "Strength", "Waterfall", "Dive"].map((x) => mv[x]));
      const hmOff = BB2.indexOf(arm9, hm), tmOff = hmOff - 92 * 2;
      const table = Array.from({ length: 101 }, (_, i) => u16(arm9, tmOff + i * 2));
      const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
      const power = (i) => (i < this.movePower.length ? this.movePower[i] : 0);
      const byDesc = new Map();
      this.moveDesc.forEach((d, i) => {
        if (i && d) {
          const k = norm(d);
          if (!byDesc.has(k) || power(i) > power(byDesc.get(k))) byDesc.set(k, i);
        }
      });
      const descs = [...byDesc.keys()];
      this.items.forEach((name, it) => {
        const m = /^(TM|HM)(\d+)$/.exec(name || "");
        if (!m) return;
        const num = parseInt(m[2], 10), isHM = m[1] === "HM";
        let idx = null;
        if (isHM && num <= 6) idx = 92 + num - 1;
        else if (!isHM && num <= 92) idx = num - 1;
        else if (!isHM && num <= 95) idx = 98 + num - 93;
        if (idx !== null) { this.tmMoves.set(it, table[idx]); return; }
        const d = it < this.itemDesc.length ? norm(this.itemDesc[it]) : "";
        if (byDesc.has(d)) this.tmMoves.set(it, byDesc.get(d));
        else {
          const close = BB2.getCloseMatches(d, descs, 1, 0.8);
          if (close.length) this.tmMoves.set(it, byDesc.get(close[0]));
        }
      });
      // v1.1.0+: the game's own table for TM96 on, (u16 item, u16 move, u16 TM number, u16 index)
      const first = this.items.indexOf("TM96");
      if (first >= 0) {
        for (let o = 0; o + 8 <= arm9.length; o += 2) {
          if (u16(arm9, o) !== first || u16(arm9, o + 4) !== 96) continue;
          for (; o + 8 <= arm9.length; o += 8) {
            const it = u16(arm9, o), m = u16(arm9, o + 2), num = u16(arm9, o + 4);
            if (!(it > 0 && it < this.items.length && m > 0 && m < this.moves.length && new RegExp("^(TM|HM)0*" + num + "$").test(this.items[it] || ""))) break;
            this.tmMoves.set(it, m);
          }
          break;
        }
      }
      // Mega Stone / Orb / G-Max stone -> species: (u16 item, u16 species) pairs
      let so = BB2.indexOf(arm9, BB2.packU16(534, 383, 535, 382));
      if (so >= 0) {
        while (so + 4 <= arm9.length) {
          const it = u16(arm9, so), sp = u16(arm9, so + 2);
          if (!(it > 0 && it < this.items.length && sp > 0 && sp < this.species.length)) break;
          if (!this.stones.some(([a, b]) => a === it && b === sp)) this.stones.push([it, sp]);
          so += 4;
        }
      }
      // item icon table: (u16 gfx, u16 pal) per item, right after the TM table
      let off = tmOff + 101 * 2;
      off += (4 - (off % 4)) % 4;
      if (!(u16(arm9, off + 4) === 2 && u16(arm9, off + 6) === 3)) off = BB2.indexOf(arm9, BB2.packU16(2, 3, 4, 5, 6, 7)) - 4;
      for (let i = 0; i < NEW_ITEM_FIRST; i++) this.itemIconTable.push([u16(arm9, off + 4 * i), u16(arm9, off + 4 * i + 2)]);
    }

    /* ---- learnsets ---- */
    _loadLearnsets(bundle) {
      this.levelup = parseNarc(bundle.narcs.levelup).map((d) => {
        const out = [];
        for (let k = 0; k + 3 < d.length; k += 4) { const mv = u16(d, k); if (mv === 0xffff) break; out.push([mv, u16(d, k + 2)]); }
        return out;
      });
      this.evos = parseNarc(bundle.narcs.evos).map((d) => Array.from({ length: Math.floor(d.length / 6) }, (_, k) => [u16(d, k * 6), u16(d, k * 6 + 2), u16(d, k * 6 + 4)]));
      this.eggs = parseNarc(bundle.narcs.eggs).map((d) => {
        const n = d.length >= 2 ? u16(d, 0) : 0;
        return n && d.length >= 2 + 2 * n ? Array.from({ length: n }, (_, k) => u16(d, 2 + 2 * k)) : [];
      });
      this.tutorGroups = GameData.findTutorGroups(bundle.tutorOverlay || new Uint8Array(0), this.moves);
    }
    /** Tutor moves in personal-bit order [Driftveil 15, Lentimas 17, Humilau 13, Nacrene 15];
        the overlay lists Humilau, Driftveil, Nacrene, Lentimas in 12-byte entries. */
    static findTutorGroups(ov, moves) {
      const bug = moves.indexOf("Bug Bite"), covet = moves.indexOf("Covet");
      let j = BB2.indexOf(ov, BB2.packU16(bug));
      while (j >= 0) {
        if (u16(ov, j + 12) === covet && j >= 13 * 12) {
          const base = j - 13 * 12, t = Array.from({ length: 60 }, (_, k) => u16(ov, base + k * 12));
          return [t.slice(13, 28), t.slice(43, 60), t.slice(0, 13), t.slice(28, 43)];
        }
        j = BB2.indexOf(ov, BB2.packU16(bug), j + 1);
      }
      return [[], [], [], []];
    }
    personalIndex(species, form = 0) {
      const p = this.personal[species];
      return p && form && p.formIndex && form < p.formCount ? p.formIndex + form - 1 : species;
    }
    _ownSources(species, form) {
      const out = [], pi = this.personalIndex(species, form);
      for (const [mv, lv] of this.levelup[pi] || []) out.push([mv, "Lv " + Math.max(1, lv)]);
      const p = this.personal[pi];
      if (!p) return out;
      if (!this._tmlab) { this._tmlab = new Map(); for (const [it, m] of this.tmMoves) this._tmlab.set(this.items[it], m); }
      const raw = p.raw, tml = this._tmlab;
      for (let i = 0; i < 101; i++) {
        if (!((raw[0x28 + (i >> 3)] >> (i & 7)) & 1)) continue;
        const lab = i < 95 ? "TM" + String(i + 1).padStart(2, "0") : "HM" + String(i - 94).padStart(2, "0");
        if (tml.has(lab)) out.push([tml.get(lab), lab]);
      }
      const tutorTM = new Map();
      for (const [lab, m] of tml) if (lab.startsWith("TM") && parseInt(lab.slice(2), 10) > 95) tutorTM.set(m, lab);
      this.tutorGroups.forEach((group, gi) => {
        const w = BB2.u32(raw, 0x3c + gi * 4);
        group.forEach((m, k) => { if ((w >>> k) & 1) out.push([m, tutorTM.get(m) || "Tutor"]); });
      });
      SPECIAL_TUTORS.forEach((name, k) => { const m = this.moves.indexOf(name); if ((raw[0x38] >> k) & 1 && m > 0) out.push([m, "Tutor"]); });
      return out;
    }
    /** Pre-evolutions, nearest first. */
    prevos(species) {
      if (!this._prevo) {
        this._prevo = new Map();
        this.evos.forEach((evs, s) => evs.forEach(([method, , target]) => { if (method && target && target !== s && !this._prevo.has(target)) this._prevo.set(target, s); }));
      }
      const out = [];
      let s = species;
      while (this._prevo.has(s) && out.length < 4) { s = this._prevo.get(s); out.push(s); }
      return out;
    }
    /** "TM128" etc. when `move` is taught by a TM whose compatibility can't be read (TM96 on, HM07), else null. */
    uncheckedTm(move) {
      for (const [it, m] of this.tmMoves) {
        const r = /^(TM|HM)(\d+)$/.exec(this.items[it] || "");
        if (m === move && r && +r[2] > (r[1] === "HM" ? 6 : 95)) return this.items[it];
      }
      return null;
    }
    /** Map move -> note for moves this Pokémon can normally have. */
    learnable(species, form = 0) {
      const key = `learn${species},${form}`;
      if (this.cache.has(key)) return this.cache.get(key);
      const notes = new Map();
      const add = (mv, note) => {
        if (!mv || mv >= this.moves.length) return;
        if (!notes.has(mv)) notes.set(mv, []);
        if (!notes.get(mv).includes(note)) notes.get(mv).push(note);
      };
      for (const [mv, note] of this._ownSources(species, form)) add(mv, note);
      const chain = this.prevos(species);
      for (const pre of chain) for (const [mv, note] of this._ownSources(pre, 0)) if (note.startsWith("Lv")) add(mv, `${note} (as ${this.speciesName(pre)})`);
      for (const s of [species, ...chain]) for (const mv of this.eggs[s] || []) add(mv, "Egg");  // v1.1.0: evolved Pokémon have their own egg moves
      const out = new Map([...notes].map(([mv, v]) => [mv, v.slice(0, 2).join(" · ")]));
      this.cache.set(key, out);
      return out;
    }
    /** [[ability, 'Ability 1' | 'Ability 2' | 'Hidden ability']] */
    legalAbilities(species, form = 0) {
      const p = this.personalFor(species, form);
      if (!p) return [];
      const out = [];
      p.abilities.forEach((a, k) => { if (a && !out.some(([x]) => x === a)) out.push([a, ["Ability 1", "Ability 2", "Hidden ability"][k]]); });
      return out;
    }

    _name(t, i) { return i >= 0 && i < t.length && t[i] ? t[i] : "#" + i; }
    speciesName(i) { return this._name(this.species, i); }
    moveName(i) { return this._name(this.moves, i); }
    abilityName(i) { return this._name(this.abilities, i); }
    itemName(i) { return this._name(this.items, i); }
    itemLabel(i) { const mv = this.tmMoves.get(i); return mv ? this.itemName(i) + " " + this.moveName(mv) : this.itemName(i); }
    itemDescText(i) { return i > 0 && i < this.itemDesc.length ? this.itemDesc[i].replace(/\n/g, " ") : ""; }
    pocketOf(i) { return i < this.itemPocket.length ? this.itemPocket[i] : 0; }

    personalFor(species, form = 0) {
      if (species >= this.personal.length) return null;
      const p = this.personal[species];
      if (form && p.formIndex && form < p.formCount) {
        const idx = p.formIndex + form - 1;
        if (idx < this.personal.length) return this.personal[idx];
      }
      return p;
    }
    maxPP(move, ppups = 0) {
      if (!move || move >= this.movePP.length) return 0;
      const b = this.movePP[move];
      return b + Math.floor((b * ppups) / 5);
    }
    /** [HP, Atk, Def, Spe, SpA, SpD] at a level. */
    calcStats(pk, level) {
      const p = this.personalFor(pk.species, pk.form);
      if (!p) return null;
      const up = Math.floor(pk.nature / 5), down = pk.nature % 5, out = [];
      for (let i = 0; i < 6; i++) {
        const core = Math.floor(((2 * p.base[i] + pk.getIV(i) + Math.floor(pk.getEV(i) / 4)) * level) / 100);
        if (i === 0) { out.push(p.base[0] === 1 ? 1 : core + level + 10); continue; }
        let v = core + 5;
        if (pk.nature < 25 && up !== down) {
          if (i - 1 === up) v = Math.floor((v * 110) / 100);
          else if (i - 1 === down) v = Math.floor((v * 90) / 100);
        }
        out.push(v);
      }
      return out;
    }
    levelOf(pk) { const p = this.personalFor(pk.species, pk.form); return p ? levelForExp(p.growth, pk.exp) : 1; }

    /** [form, kind] the held item turns this species into in battle, or null. */
    megaForm(species, item) {
      if (!this.stones.some(([i, s]) => i === item && s === species) || species >= this.personal.length) return null;
      if (this.stones.filter(([i]) => i === item).length > 1) return null;  // e.g. Booster Energy
      const p = this.personal[species], base = p.bst;
      const stones = this.stones.filter(([, s]) => s === species).map(([i]) => i).sort((a, b) => a - b);
      const forms = [];
      for (let f = 1; f < p.formCount; f++) {
        const q = this.personalFor(species, f);
        if (q && q !== p && q.bst === base + 100) forms.push(f);
      }
      const k = stones.indexOf(item);
      let form;
      if (k < forms.length) form = forms[k];
      else {
        let best = null;
        for (let f = 1; f < p.formCount; f++) {
          const q = this.personalFor(species, f);
          if (q && (!best || q.bst > best[0] || (q.bst === best[0] && f > best[1]))) best = [q.bst, f];
        }
        if (!best) return null;
        form = best[1];
      }
      const name = this.itemName(item);
      return [form, name.endsWith(" G") ? "Gigantamax" : name.endsWith("Orb") ? "Primal" : "Mega"];
    }

    /* ---- graphics ---- */
    static gfxBlock(species) { return species >= 1 && species < 650 ? species : species >= 710 ? species + 41 : null; }
    spriteFile(block) { return 20 * block + (block >= 751 ? 45 : 0); }
    /** Personal indices that are species (not alternate-form entries or blank slots). */
    speciesIds() {
      const out = [];
      for (let sp = 1; sp < Math.min(this.personal.length, HACK_FORMS_FIRST); sp++)
        if (sp < VANILLA_FORMS_FIRST || sp >= HACK_SPECIES_FIRST) out.push(sp);
      return out;
    }
    formCount(species) {
      if (!(species > 0 && species < this.personal.length) || (species >= VANILLA_FORMS_FIRST && species < HACK_SPECIES_FIRST) ||
          species >= HACK_FORMS_FIRST) return 1;
      return Math.max(1, this.personal[species].formCount);
    }
    formName(species, form) {
      if (!form) return this.speciesName(species);
      return (BB2.FORM_NAMES || {})[`${species}-${form}`] || `Form ${form}`;
    }
    /** Form number of e.g. the Hisuian form (region "hisui" / "hisuian"), or null. */
    regionalForm(species, region) {
      const adj = { alola: "Alolan", alolan: "Alolan", galar: "Galarian", galarian: "Galarian", hisui: "Hisuian", hisuian: "Hisuian",
        paldea: "Paldean", paldean: "Paldean" }[region.toLowerCase()];
      const hit = adj && this.formChoices(species).slice(1).find(([, n]) => n.startsWith(adj));
      return hit ? hit[0] : null;
    }
    /** [[form, name]] for every form this species has; [[0, name]] when it has none. */
    formChoices(species) {
      return Array.from({ length: this.formCount(species) }, (_, f) => [f, this.formName(species, f)]);
    }
    /** Map "species,form" -> sprite block. The hack's form sprites start at block 1127 and follow its
        form personal entries in order, except forms with no sprite of their own: Arceus's 16 type
        forms and forms the original game already drew (e.g. Blue-Striped Basculin, Zen Darmanitan). */
    _buildFormBlocks() {
      const table = new Map(), starts = [];
      for (const sp of this.speciesIds()) {
        const fs = this.personal[sp].formSprite;
        if (fs || sp === UNOWN) starts.push([sp, fs]);
      }
      starts.sort((a, b) => a[1] - b[1]);
      const vanilla = new Map();
      starts.forEach(([sp, fs], k) => {
        const end = k + 1 < starts.length ? starts[k + 1][1] : 751 - VANILLA_FORM_FIRST_BLOCK;
        vanilla.set(sp, end - fs);
        for (let f = 1; f < Math.min(end - fs + 1, this.personal[sp].formCount); f++)
          table.set(`${sp},${f}`, VANILLA_FORM_FIRST_BLOCK + fs + f - 1);
      });
      const hack = this.speciesIds().filter((sp) => this.personal[sp].formIndex >= HACK_FORMS_FIRST && this.personal[sp].formCount > 1)
        .sort((a, b) => this.personal[a].formIndex - this.personal[b].formIndex);
      let b = FORM_SPRITE_FIRST_BLOCK;
      for (const sp of hack) {
        const done = vanilla.get(sp) || 0;
        for (let f = 1; f < this.personal[sp].formCount; f++) {
          if (f <= done || (sp === ARCEUS && f <= ARCEUS_TYPE_FORMS)) continue;
          table.set(`${sp},${f}`, b++);
        }
      }
      for (const [k, v] of table) if (this.spriteFile(v) + 19 >= this.spriteFiles.length) table.delete(k);
      return table;
    }
    formBlock(species, form) {
      if (!form) return null;
      if (!this._formBlocks) this._formBlocks = this._buildFormBlocks();
      const b = this._formBlocks.get(`${species},${form}`);
      return b === undefined ? null : b;
    }
    _cached(key, fn) {
      if (!this.cache.has(key)) { let v = null; try { v = fn(); } catch (e) { v = null; } this.cache.set(key, v); }
      return this.cache.get(key);
    }
    /** Data URL of the 96x96 front battle sprite, or null. */
    sprite(species, shiny = false, female = false, form = 0) {
      return this._cached(`s${species},${+shiny},${+female},${form}`, () => {
        const b = this.formBlock(species, form) || GameData.gfxBlock(species);
        if (b === null) return null;
        const f = this.spriteFile(b), S = this.spriteFiles;
        const img = female && S[f + 1] && S[f + 1].length ? S[f + 1] : S[f];
        const { w, h, px } = assemble96(img);
        return toDataURL(w, h, px, parseNclr(S[f + (shiny ? 19 : 18)])[0]);
      });
    }
    /** Data URL of the 32x32 party icon, or null. */
    icon(species, female = false) {
      return this._cached(`i${species},${+female}`, () => {
        const b = GameData.gfxBlock(species);
        if (b === null) return null;
        const idx = 8 + 2 * b, F = this.iconFiles;
        const data = female && F[idx + 1] && F[idx + 1].length ? F[idx + 1] : F[idx];
        const px = parseNcgr(data, 32).px.subarray(0, 32 * 32);
        return toDataURL(32, 32, px, this.iconPals[this._iconPalette(b, px)]);
      });
    }
    /** Pick the icon palette whose colours best match the species' battle-sprite palette. */
    _iconPalette(block, px) {
      let spal;
      try { spal = parseNclr(this.spriteFiles[this.spriteFile(block) + 18])[0].slice(1); } catch (e) { return 0; }
      const counts = new Map();
      for (const v of px) if (v) counts.set(v, (counts.get(v) || 0) + 1);
      let best = null, bestK = 0;
      this.iconPals.forEach((pal, k) => {
        let score = 0;
        for (const [v, n] of counts) {
          const [r, g, b] = pal[v];
          let m = Infinity;
          for (const [R, G, B] of spal) m = Math.min(m, (r - R) ** 2 + (g - G) ** 2 + (b - B) ** 2);
          score += n * m;
        }
        if (best === null || score < best) { best = score; bestK = k; }
      });
      return bestK;
    }
    _itemIconFiles(item) {
      if (item < NEW_ITEM_FIRST && item < this.itemIconTable.length) return this.itemIconTable[item];
      if (item >= NEW_ITEM_FIRST && item <= NEW_ITEM_LAST) { const g = NEW_ICON_FIRST + 2 * (item - NEW_ITEM_FIRST); return [g, g + 1]; }
      if (item > NEW_ITEM_LAST) {  // later items: their icons follow, in item order, for items that have names
        if (!this._laterItems) {
          this._laterItems = new Map(); let k = 0;
          for (let i = NEW_ITEM_LAST + 1; i < this.items.length; i++) if (this.items[i] && this.items[i] !== "???") this._laterItems.set(i, k++);
        }
        if (this._laterItems.has(item)) {
          const g = NEW_ICON_FIRST + 2 * (NEW_ITEM_LAST + 1 - NEW_ITEM_FIRST + this._laterItems.get(item));
          if (this.itemIconFiles && g + 1 < this.itemIconFiles.length) return [g, g + 1];
        }
      }
      const mv = this.tmMoves.get(item);
      if (mv !== undefined) {  // hack-added TM: borrow a vanilla TM disc of the same type (else Normal)
        const t = mv < this.moveType.length ? this.moveType[mv] : 0;
        for (const want of [t, 0])
          for (const [it, m] of this.tmMoves) if (it < NEW_ITEM_FIRST && this.moveType[m] === want) return this.itemIconTable[it];
      }
      return null;
    }
    /** Data URL of a 32x32 item icon, or null. */
    itemIcon(item) {
      return this._cached("item" + item, () => {
        const files = item ? this._itemIconFiles(item) : null, F = this.itemIconFiles;
        if (!files) return null;
        const [g, p] = files;
        if (BB2.ascii(F[g], 0, 4) !== "RGCN" || BB2.ascii(F[p], 0, 4) !== "RLCN") return null;
        const { w, h, px } = parseNcgr(F[g], 32);
        return toDataURL(w, h, px.subarray(0, w * h), parseNclr(F[p])[0]);
      });
    }
  }

  Object.assign(BB2, { extractRom, GameData, Personal, expForLevel, levelForExp, BUNDLE_VERSION });
})();
