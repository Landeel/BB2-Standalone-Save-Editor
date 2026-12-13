"use strict";
/* BB2 Save Editor (web) — UI. Mirrors the behaviour of the desktop app.py. */
(function () {
  const { PK5, POCKETS, BOX_COUNT, BOX_SLOTS, MONEY_MAX, BP_MAX, NAME_MAX, NATIONAL, DEX, expForLevel, levelForExp, esc } = BB2;
  const $ = (id) => document.getElementById(id);
  const VERSION = window.BB2_VERSION || "dev";
  const ROM_KEY = "rom-bundle";

  const STAT_LABELS = ["HP", "Atk", "Def", "SpA", "SpD", "Spe"];  // display order
  const DISPLAY_TO_STORE = [0, 1, 2, 4, 5, 3];
  const GENDERS = ["Male ♂", "Female ♀", "Genderless"];
  // Boundless Black 2 level caps by badge count: [cap, battle that raises it]
  const LEVEL_CAPS = [[15, "Cheren"], [21, "Roxie"], [28, "Burgh"], [34, "Elesa"], [38, "Clay"],
    [45, "Skyla"], [53, "Drayden"], [58, "Marlon"], [74, "Iris"]];
  const HP_TYPES = ["Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel",
    "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon", "Dark"];

  function hiddenPower(ivs) {  // ivs in store order -> [type, power]
    let t = 0, p = 0;
    ivs.forEach((iv, i) => { t += (iv & 1) << i; p += ((iv >> 1) & 1) << i; });
    return [Math.floor((t * 15) / 63), Math.floor((p * 40) / 63) + 30];
  }
  const HP_SPREADS = (() => {  // per type: the 30/31 spread with the most 31s; ties keep SpA, Spe, HP, SpD, Def, Atk
    const prio = [4, 3, 0, 5, 2, 1], best = {};
    for (let mask = 0; mask < 64; mask++) {
      const ivs = [0, 1, 2, 3, 4, 5].map((i) => ((mask >> i) & 1 ? 31 : 30));
      const [t] = hiddenPower(ivs), key = [ivs.reduce((a, b) => a + b), ...prio.map((i) => ivs[i])];
      if (!best[t] || BB2.cmpKeys(key, best[t][0]) > 0) best[t] = [key, ivs];
    }
    return Object.fromEntries(Object.entries(best).map(([t, v]) => [t, v[1]]));
  })();

  /* ---------------- state ---------------- */
  const S = {
    gd: null, save: null, party: [], modified: false, view: 0, current: null, clipboard: null,
    shownSpecies: null, editingEgg: false, shownMoves: [0, 0, 0, 0], editingPPUps: [0, 0, 0, 0],
    pocket: 0, bagSel: null, combos: {},
  };

  /* ---------------- small UI helpers ---------------- */
  function status(msg) { $("status").textContent = msg; }
  function mark(msg) {
    S.modified = true;
    $("status").innerHTML = esc(msg) + ' <span class="dirty">· not downloaded yet</span>';
    $("btnSave").textContent = "Download edited save •";
  }
  function ask(title, text, buttons = [["ok", "OK", true]]) {
    return new Promise((resolve) => {
      const d = $("dlgAsk");
      $("askTitle").textContent = title;
      $("askText").textContent = text;
      $("askBtns").replaceChildren(...buttons.map(([val, label, primary]) => {
        const b = document.createElement("button");
        b.value = val; b.textContent = label; if (primary) b.className = "primary";
        return b;
      }));
      d.returnValue = "";
      d.onclose = () => resolve(d.returnValue || null);
      d.showModal();
      const p = d.querySelector("button.primary"); if (p) p.focus();
    });
  }
  const info = (title, text) => ask(title, text);
  const confirmYN = async (title, text) => (await ask(title, text, [["no", "No"], ["yes", "Yes", true]])) === "yes";
  function intOf(input, lo, hi, name) {
    const v = Number(input.value);
    if (input.value.trim() === "" || !Number.isInteger(v)) throw new Error(`${name} must be a whole number.`);
    if (v < lo || v > hi) throw new Error(`${name} must be between ${lo} and ${hi}.`);
    return v;
  }
  const entries = (pairs) => pairs.map(([id, label]) => ({ id, label }));
  const alpha = (pairs) => entries(pairs.sort((a, b) => BB2.naturalCmp(a[1], b[1])));

  /* ---------------- ROM ---------------- */
  async function loadCachedRom() {
    let bundle = null;
    try { bundle = await BB2.idb.get(ROM_KEY); } catch (e) { /* storage blocked */ }
    if (bundle && bundle.version === BB2.BUNDLE_VERSION) {
      try { useBundle(bundle); return true; } catch (e) { console.warn(e); }
    }
    if (bundle) S.romOutdated = true;  // stored by an older version that kept less of the ROM
    return false;
  }
  function useBundle(bundle) {
    const gd = new BB2.GameData(bundle);
    S.gd = gd;
    S.romName = bundle.name;
    buildLists();
    const st = $("romState");
    st.className = "state good";
    st.textContent = `✓ ${bundle.name || "ROM"} ready: ${gd.species.length} species, ${gd.moves.length} moves, ${gd.items.length} items.`;
    $("romCard").classList.add("done");
    $("saveCard").classList.remove("disabled");
    status("ROM ready. Open your save to begin.");
  }
  async function loadRomFile(file) {
    const st = $("romState"), bar = $("romProgress");
    st.className = "state"; st.textContent = "Reading " + file.name + "…";
    bar.hidden = false;
    try {
      const bundle = await BB2.extractRom(file, (f, t) => { bar.firstElementChild.style.width = Math.round(f * 100) + "%"; st.textContent = t; });
      useBundle(bundle);
      try { await BB2.idb.put(ROM_KEY, bundle); }
      catch (e) { st.textContent += "\n(Couldn't store it in this browser, so you'll need to pick the ROM again next time.)"; }
    } catch (e) {
      st.className = "state bad"; st.textContent = "Couldn't read that ROM: " + e.message;
    } finally { bar.hidden = true; }
  }

  function buildLists() {
    const gd = S.gd;
    S.lists = {
      species: entries(gd.species.map((n, i) => [i, n]).filter(([i, n]) => n && i > 0 && (i < 650 || i >= 710))),
      moves: [{ id: 0, label: "(none)" }, ...alpha(gd.moves.map((n, i) => [i, n]).filter(([i, n]) => i > 0 && n && !n.startsWith("---")))],
      abilities: alpha(gd.abilities.map((n, i) => [i, n]).filter(([i, n]) => i > 0 && n && n !== "--")),
      items: [{ id: 0, label: "(none)" }, ...alpha(gd.items.map((n, i) => [i, n]).filter(([i, n]) => i > 0 && n && n !== "???").map(([i]) => [i, gd.itemLabel(i)]))],
      natures: entries(gd.natures.map((n, i) => [i, n])),
      balls: entries(gd.balls.map((n, i) => [i, n])),
    };
  }

  /* ---------------- save ---------------- */
  async function openSaveFile(file) {
    if (!S.gd) { await info("ROM needed", "Choose your Boundless Black 2 ROM first (step 1)."); return; }
    if (S.modified && !(await confirmYN("Unsaved changes", "Discard the changes you haven't downloaded?"))) return;
    let s;
    try { s = new BB2.BB2Save(new Uint8Array(await file.arrayBuffer()), file.name); }
    catch (e) { await info("Can't open save", e.message); return; }
    const bad = s.verify();
    if (bad.length) await info("Checksum warning", "Some blocks already had bad checksums before editing:\n" + bad.join(", "));
    if (!s.sealOk()) await info("Seal warning", "This save's B2DEXEXT seal doesn't match its main data, so the game may call it corrupted. Downloading from this editor re-seals it.");
    S.save = s; S.party = s.getParty(); S.modified = false; S.current = null;
    if (!S.editorBuilt) buildEditor();
    $("setup").hidden = true; $("editor").hidden = false;
    ["btnOpen", "btnSave", "capBox"].forEach((id) => ($(id).hidden = false));
    $("btnSave").textContent = "Download edited save";
    showTrainer();
    const src = $("source");
    src.replaceChildren(...Array.from({ length: BOX_COUNT }, (_, b) => new Option(`Box ${b + 1}: ${s.boxName(b)}`, b + 1)));
    const lb = parseInt(BB2.store.get("box", "1"), 10);
    S.box = lb >= 1 && lb <= BOX_COUNT ? lb : 1;
    S.view = 0;
    refreshCap(); refreshSlots(); refreshBag(); refreshTrainer(); resetDex();
    selectSlot(0, 0);
    status(`Opened ${file.name}. Edit, then click “Download edited save” and put the file back in DeSmuME's Battery folder.`);
  }
  async function downloadSave() {
    if (!S.save) return;
    try {
      S.save.setParty(S.party);
      const bytes = S.save.build();
      BB2.download(bytes, S.save.name || "Boundless Black 2.dsv");
      S.modified = false;
      $("btnSave").textContent = "Download edited save";
      status(`Downloaded ${S.save.name}. Replace the save in DeSmuME's Battery folder with it (close the game first), then load the ROM.`);
    } catch (e) { await info("Save failed", e.message); }
  }

  /* ---------------- level cap ---------------- */
  const capOn = () => BB2.store.get("levelcap", "1") === "1";
  function levelCap() { return S.save && capOn() ? LEVEL_CAPS[Math.min(S.save.badges, 8)][0] : null; }
  function refreshCap() {
    const b = Math.min(S.save.badges, 8), [cap, next] = LEVEL_CAPS[b];
    $("capToggle").checked = capOn();
    $("capText").textContent = capOn() ? `Level cap ${cap} (${b} badge${b === 1 ? "" : "s"}, until you beat ${next})` : "Level cap off";
    $("capHint").textContent = levelCap() ? "max " + levelCap() : "";
  }
  async function checkLevelCap(level, name) {
    const cap = levelCap();
    if (cap === null || level <= cap) return level;
    const b = Math.min(S.save.badges, 8);
    const after = b === 8 ? "After you beat the Champion there's no cap, so you can untick “Enforce level cap”."
      : `The cap rises to ${LEVEL_CAPS[b + 1][0]} after you beat ${LEVEL_CAPS[b][1]}.`;
    const ans = await ask("Level cap", `${name} would be level ${level}, but your level cap is ${cap} (${b} badge${b === 1 ? "" : "s"}).\n${after}`,
      [["cancel", "Change nothing"], ["cap", `Use level ${cap}`, true], ["over", "Go above the cap"]]);
    return ans === "over" ? level : ans === "cap" ? cap : null;
  }

  /* ---------------- slots ---------------- */
  const inParty = () => S.view === 0;
  function describe(pk) {
    const gd = S.gd, lv = gd.levelOf(pk), cap = levelCap();
    return { name: pk.isEgg ? "Egg" : gd.speciesName(pk.species), nick: pk.isNicknamed && !pk.isEgg ? pk.nickname : "", lv, shiny: pk.isShiny, over: cap && lv > cap };
  }
  function iconFor(pk) {
    if (!pk || pk.isEmpty || pk.isEgg) return null;
    return S.gd.icon(pk.species, pk.genderSymbol === "♀");
  }
  /* The PC: the party row and one box (6 x 5) are shown together, like in game. S.view says where the
     selected slot is (0 = party, 1..BOX_COUNT = box); S.box is the box on screen. */
  const slotCount = (v) => (v === 0 ? Math.min(6, S.party.length + 1) : BOX_SLOTS);
  function monAt(v, i) {
    if (v === 0) return i < S.party.length ? S.party[i] : null;
    const pk = S.save.getBoxMon(v - 1, i);
    return pk && !pk.isEmpty ? pk : null;
  }
  function cellHTML(pk) {
    if (!pk || pk.isEmpty) return "";
    const d = describe(pk), ic = iconFor(pk);
    return (ic ? `<img src="${ic}" alt="" draggable="false">` : `<span class="egg">Egg</span>`) +
      (d.shiny ? '<span class="star">★</span>' : "") + (d.over ? '<span class="over" title="Over the level cap">▲</span>' : "") +
      `<span class="lvl">${d.lv}</span>`;
  }
  function cellTitle(pk) {
    if (!pk || pk.isEmpty) return "Empty";
    const d = describe(pk);
    return `${d.name}${d.nick && d.nick !== d.name ? ` “${d.nick}”` : ""} · Lv ${d.lv}${d.shiny ? " · shiny" : ""}`;
  }
  function renderGrid(el, v) {
    const cells = [];
    for (let i = 0; i < (v === 0 ? 6 : BOX_SLOTS); i++) {
      const pk = monAt(v, i), c = document.createElement("div");
      c.className = "cell" + (pk ? "" : " empty") + (v === 0 && i >= slotCount(0) ? " off" : "");
      c.dataset.v = v; c.dataset.i = i;
      c.title = v === 0 && i >= slotCount(0) ? "" : cellTitle(pk);
      c.innerHTML = cellHTML(pk);
      cells.push(c);
    }
    el.replaceChildren(...cells);
  }
  function refreshSlots(keep) {
    renderGrid($("partyGrid"), 0);
    renderGrid($("boxGrid"), S.box);
    $("source").value = S.box;
    if (keep !== undefined && keep !== null && keep < slotCount(S.view)) markSel(keep);
    else S.current = null;
  }
  function markSel(i) {
    document.querySelectorAll(".pc .cell.sel").forEach((r) => r.classList.remove("sel"));
    const grid = S.view === 0 ? $("partyGrid") : S.view === S.box ? $("boxGrid") : null;
    const r = grid && grid.querySelector(`.cell[data-i="${i}"]`);
    if (r) r.classList.add("sel");
    S.sel = i;
    const pk = monAt(S.view, i);
    $("slotInfo").textContent = (S.view === 0 ? `Party ${i + 1}` : `Box ${S.view} · slot ${i + 1}`) + (pk ? " · " + cellTitle(pk) : " · empty");
  }
  function selectSlot(i, v = S.view) { S.view = v; markSel(i); onSlotSelect(); }
  function getSelectedMon() {
    const i = S.sel;
    if (i === null || i === undefined) return null;
    if (inParty()) return i < S.party.length ? S.party[i] : null;
    return S.save.getBoxMon(S.view - 1, i);
  }
  function recalcParty(pk) { const lv = S.gd.levelOf(pk); pk.setPartyStats(lv, S.gd.calcStats(pk, lv)); }
  function putMon(i, pk, v = S.view) {
    if (v === 0) {
      if (!pk) {
        if (S.party.length <= 1) throw new Error("The party can't be empty.");
        if (i < S.party.length) S.party.splice(i, 1);
        return;
      }
      pk = pk.copy(); recalcParty(pk);
      if (i < S.party.length) S.party[i] = pk; else S.party.push(pk);
    } else S.save.setBoxMon(v - 1, i, pk);
  }
  /** Show box b (1..BOX_COUNT). A selection in the old box moves to the same slot of the new one. */
  function setBox(b) {
    b = ((b - 1 + BOX_COUNT) % BOX_COUNT) + 1;
    S.box = b; BB2.store.set("box", b);
    refreshSlots();
    if (S.view !== 0) selectSlot(S.sel ?? 0, b); else markSel(S.sel ?? 0);
  }
  function setView(v) { if (v === 0) { refreshSlots(); selectSlot(0, 0); } else { S.view = v; setBox(v); } }

  /** Move the Pokémon at (fv, fi) to (tv, ti); if that slot holds one, the two swap. Returns its new place. */
  function moveMon(fv, fi, tv, ti) {
    if (fv === tv && fi === ti) return null;
    const a = monAt(fv, fi), b = monAt(tv, ti);
    if (!a) return null;
    if (fv === 0 && tv === 0) {
      if (b) { S.party[fi] = b; S.party[ti] = a; return [0, ti]; }
      S.party.splice(fi, 1); S.party.push(a); return [0, S.party.length - 1];
    }
    if (fv === 0 && !b && S.party.length <= 1) throw new Error("The party needs at least one Pokémon. Swap it with one in a box instead.");
    if (fv === 0) {                     // party -> box
      if (b) putMon(fi, b, 0); else S.party.splice(fi, 1);
      putMon(ti, a, tv);
      return [tv, ti];
    }
    if (tv === 0) {                     // box -> party
      putMon(fi, b, fv);
      putMon(ti, a, 0);
      return [0, Math.min(ti, S.party.length - 1)];
    }
    putMon(ti, a, tv); putMon(fi, b, fv);  // box -> box
    return [tv, ti];
  }
  async function dropMon(fv, fi, tv, ti) {
    const a = monAt(fv, fi), b = monAt(tv, ti);
    let to;
    try { to = moveMon(fv, fi, tv, ti); } catch (e) { await info("Can't move", e.message); return; }
    if (!to) return;
    refreshSlots();
    selectSlot(to[1], to[0]);
    const name = (pk) => (pk.isEgg ? "the Egg" : S.gd.speciesName(pk.species));
    const where = (v) => (v === 0 ? "the party" : `Box ${v}`);
    mark(b ? `Swapped ${name(a)} and ${name(b)}.` : `Moved ${name(a)} to ${where(tv)}.`);
  }

  /* Drag with pointer events, so it works with a mouse and on touch screens. */
  function initDrag() {
    const pc = document.querySelector(".pc");
    let drag = null;
    const cellAt = (x, y) => { const e = document.elementFromPoint(x, y); return e && e.closest(".pc .cell:not(.off), #boxPrev, #boxNext"); };
    const clearHover = () => document.querySelectorAll(".pc .over-target").forEach((e) => e.classList.remove("over-target"));
    pc.addEventListener("pointerdown", (e) => {
      const c = e.target.closest(".cell");
      if (!c || e.button !== 0 || c.classList.contains("empty")) return;
      drag = { v: +c.dataset.v, i: +c.dataset.i, x: e.clientX, y: e.clientY, src: c, ghost: null, flip: null };
    });
    window.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (!drag.ghost) {
        if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
        drag.ghost = document.createElement("div");
        drag.ghost.className = "drag-ghost";
        drag.ghost.innerHTML = drag.src.querySelector("img, .egg").outerHTML;
        document.body.appendChild(drag.ghost);
        drag.src.classList.add("dragging");
        document.body.classList.add("is-dragging");
      }
      e.preventDefault();
      drag.ghost.style.left = e.clientX + "px"; drag.ghost.style.top = e.clientY + "px";
      const t = cellAt(e.clientX, e.clientY);
      clearHover();
      if (t) t.classList.add("over-target");
      const arrow = t && (t.id === "boxPrev" ? -1 : t.id === "boxNext" ? 1 : 0);
      if (arrow && !drag.flip) drag.flip = setInterval(() => { setBox(S.box + arrow); if (drag) drag.src = findSrc(); }, 650);
      if (!arrow && drag.flip) { clearInterval(drag.flip); drag.flip = null; }
    }, { passive: false });
    // After a box flip the dragged cell may not be on screen; keep a handle to it if it is.
    const findSrc = () => document.querySelector(`.pc .cell[data-v="${drag.v}"][data-i="${drag.i}"]`) || drag.src;
    const end = (e, cancel) => {
      if (!drag) return;
      const d = drag; drag = null;
      if (d.flip) clearInterval(d.flip);
      clearHover();
      document.body.classList.remove("is-dragging");
      document.querySelectorAll(".pc .dragging").forEach((x) => x.classList.remove("dragging"));
      if (!d.ghost) return;  // a plain click: the click handler selects
      d.ghost.remove();
      suppressClick = true; setTimeout(() => (suppressClick = false), 0);
      if (cancel) return;
      const t = cellAt(e.clientX, e.clientY);
      if (t && t.classList.contains("cell")) dropMon(d.v, d.i, +t.dataset.v, +t.dataset.i);
    };
    window.addEventListener("pointerup", (e) => end(e, false));
    window.addEventListener("pointercancel", (e) => end(e, true));
  }
  let suppressClick = false;

  function copySlot() {
    const pk = getSelectedMon();
    if (pk && !pk.isEmpty) { S.clipboard = pk.copy(); status("Copied " + S.gd.speciesName(pk.species) + "."); }
  }
  async function pasteSlot() {
    const i = S.sel;
    if (i === null || i === undefined || !S.clipboard) return;
    const cur = getSelectedMon();
    if (cur && !cur.isEmpty && !(await confirmYN("Overwrite?", "Replace the Pokémon in this slot?"))) return;
    try { putMon(i, S.clipboard); } catch (e) { await info("Can't paste", e.message); return; }
    refreshSlots(); selectSlot(Math.min(i, slotCount(S.view) - 1));
    mark("Pasted " + S.gd.speciesName(S.clipboard.species) + ".");
  }
  async function clearSlot() {
    const i = S.sel, pk = getSelectedMon();
    if (i === null || !pk || pk.isEmpty) return;
    if (!(await confirmYN("Clear slot", `Remove ${S.gd.speciesName(pk.species)} from this slot?`))) return;
    try { putMon(i, null); } catch (e) { await info("Can't clear", e.message); return; }
    refreshSlots(); selectSlot(Math.min(i, slotCount(S.view) - 1));
    mark("Slot cleared.");
  }

  /* ---------------- editor ---------------- */
  function buildEditor() {
    const gd = S.gd, L = S.lists, C = S.combos;
    const itemIcon = (id) => (id ? gd.itemIcon(id) : null);
    C.species = new BB2.Combo($("f-species"), L.species, { name: "Species", showId: true, onChange: previewSprite, icon: (id) => gd.icon(id) });
    C.nature = new BB2.Combo($("f-nature"), L.natures, { name: "Nature", onChange: showStatsFromForm });
    C.ability = new BB2.Combo($("f-ability"), L.abilities, { name: "Ability", unknown: (id) => gd.abilityName(id), onChange: syncHiddenFlag });
    C.item = new BB2.Combo($("f-item"), L.items, { name: "Held item", icon: itemIcon, onChange: previewSprite, unknown: (id) => gd.itemLabel(id) });
    C.ball = new BB2.Combo($("f-ball"), L.balls, { name: "Ball", icon: (id) => itemIcon([0, ...Array.from({ length: 16 }, (_, i) => i + 1), 492, 493, 494, 495, 496, 497, 498, 499, 576][id]) });
    const mv = $("moves");
    C.moves = []; S.ppInputs = []; S.ppMax = []; S.ppUps = [];
    for (let i = 0; i < 4; i++) {
      const lab = document.createElement("label"); lab.textContent = "Move " + (i + 1);
      const host = document.createElement("div");
      const ppl = document.createElement("label"); ppl.textContent = "PP";
      const pp = Object.assign(document.createElement("input"), { type: "number", min: 0, max: 99, className: "num" });
      const upl = document.createElement("label"); upl.textContent = "PP Ups";
      const ups = document.createElement("select");
      ups.className = "ppups";
      [0, 1, 2, 3].forEach((n) => ups.appendChild(new Option(n, n)));
      ups.onchange = () => onPPUpsChanged(i);
      const mx = document.createElement("span"); mx.className = "ppmax";
      mv.append(lab, host, ppl, pp, upl, ups, mx);
      C.moves.push(new BB2.Combo(host, L.moves, { name: "Move " + (i + 1), onChange: () => onMoveChanged(i), unknown: (id) => gd.moveName(id) }));
      S.ppInputs.push(pp); S.ppMax.push(mx); S.ppUps.push(ups);
    }
    const tb = $("statRows");
    S.ivIn = []; S.evIn = []; S.statOut = [];
    STAT_LABELS.forEach((name) => {
      const tr = document.createElement("tr");
      const iv = Object.assign(document.createElement("input"), { type: "number", min: 0, max: 31 });
      const ev = Object.assign(document.createElement("input"), { type: "number", min: 0, max: 252, step: 4 });
      const st = document.createElement("td"); st.className = "st";
      const cells = [name, iv, ev].map((x) => { const td = document.createElement("td"); td.append(x); return td; });
      tr.append(...cells, st); tb.appendChild(tr);
      S.ivIn.push(iv); S.evIn.push(ev); S.statOut.push(st);
      [iv, ev].forEach((x) => x.addEventListener("input", () => { updateHPLabel(); showStatsFromForm(); }));
    });
    HP_TYPES.forEach((t, i) => $("hpPreset").appendChild(new Option(t, i)));
    $("f-level").addEventListener("input", showStatsFromForm);
    $("f-form").addEventListener("input", previewSprite);
    $("f-shiny").addEventListener("change", previewSprite);
    $("f-gender").addEventListener("change", previewSprite);
    S.editorBuilt = true;
  }

  function onSlotSelect() {
    const pk = getSelectedMon();
    showSprite(pk);
    if (!pk || pk.isEmpty) {
      S.current = null;
      $("pkFields").hidden = true; $("pkEmpty").hidden = false;
      return;
    }
    $("pkFields").hidden = false; $("pkEmpty").hidden = true;
    S.current = S.sel;
    const gd = S.gd, C = S.combos;
    C.species.set(pk.species);
    $("f-nick").value = pk.nickname;
    $("f-level").value = gd.levelOf(pk);
    C.nature.set(pk.nature);
    C.ability.set(pk.ability);
    $("f-hidden").checked = pk.hiddenAbility;
    C.item.set(pk.heldItem);
    C.ball.set(pk.ball);
    $("f-friend").value = pk.friendship;
    setFormChoices(pk.species, pk.form);
    $("f-shiny").checked = pk.isShiny;
    $("f-gender").selectedIndex = { "♂": 0, "♀": 1 }[pk.genderSymbol] ?? 2;
    S.editingPPUps = [0, 1, 2, 3].map((i) => pk.getPPUp(i));
    S.editingPPUps.forEach((v, i) => (S.ppUps[i].value = BB2.clamp(v, 0, 3)));
    for (let i = 0; i < 4; i++) {
      const m = pk.getMove(i);
      C.moves[i].set(m); S.ppInputs[i].value = pk.getPP(i); S.shownMoves[i] = m;
      updatePPMax(i);
    }
    DISPLAY_TO_STORE.forEach((si, di) => { S.ivIn[di].value = pk.getIV(si); S.evIn[di].value = pk.getEV(si); });
    $("hpPreset").value = "";
    updateHPLabel();
    $("infoLine").textContent = `Gender ${pk.genderSymbol} · OT ${pk.otName} · PID ${pk.pid.toString(16).toUpperCase().padStart(8, "0")}${pk.isEgg ? " · EGG" : ""}`;
    S.shownSpecies = pk.species;
    previewSprite();
    showStatsFromForm();
  }

  /** Fill the Form list with this species' forms (Mega, G-Max, regional...) and select one. */
  function setFormChoices(species, form) {
    const sel = $("f-form"), ch = S.gd.formChoices(species);
    if (!(form >= 0 && form < ch.length)) ch.push([BB2.clamp(form | 0, 0, 31), "(unknown form)"]);  // keep, don't lose it
    sel.replaceChildren(...ch.map(([f, n]) => { const o = document.createElement("option"); o.value = f; o.textContent = `${f} · ${n}`; return o; }));
    sel.value = String(ch.some(([f]) => f === form) ? form : ch[ch.length - 1][0]);
    S.formSpecies = species;
  }

  /** A PK5 built from the form's current numbers, only for showing stats. */
  function showStatsFromForm() {
    const pk = getSelectedMon();
    if (!pk || pk.isEmpty || S.current === null) return;
    const t = pk.copy(), C = S.combos;
    try {
      t.species = C.species.get(); t.form = intOf($("f-form"), 0, 31, "Form"); t.nature = C.nature.get();
      DISPLAY_TO_STORE.forEach((si, di) => { t.setIV(si, +S.ivIn[di].value || 0); t.setEV(si, +S.evIn[di].value || 0); });
      const lv = BB2.clamp(+$("f-level").value || 1, 1, 100), st = S.gd.calcStats(t, lv);
      DISPLAY_TO_STORE.forEach((si, di) => (S.statOut[di].textContent = st ? st[si] : ""));
      const tot = S.evIn.reduce((a, x) => a + (+x.value || 0), 0);
      $("evTotal").innerHTML = `${tot}/510`;
      $("evTotal").className = tot > 510 ? "cap small" : "muted small";
    } catch (e) { /* half-typed value */ }
  }

  function showSprite(pk) {
    $("megaCaption").textContent = ""; $("megaBox").hidden = true;
    S.editingEgg = !!(pk && !pk.isEmpty && pk.isEgg);
    const img = $("sprite"), note = $("spriteNote");
    if (!pk || pk.isEmpty || pk.isEgg) { img.removeAttribute("src"); note.textContent = pk && pk.isEgg ? "Egg" : ""; return; }
    const u = S.gd.sprite(pk.species, pk.isShiny, pk.genderSymbol === "♀", pk.form);
    if (u) { img.src = u; note.textContent = ""; } else { img.removeAttribute("src"); note.textContent = "(no sprite)"; }
  }

  /** Sprites for what's picked right now (before Apply), plus Mega/Primal/G-Max preview.
      Also refills the nickname when the species changes (unless it's custom). */
  function previewSprite() {
    if (S.current === null || S.editingEgg) return;
    const gd = S.gd, C = S.combos, species = C.species.tryGet();
    if (species === null || !(species > 0 && species < gd.species.length)) return;
    if (S.shownSpecies !== null && species !== S.shownSpecies) {
      const old = gd.speciesName(S.shownSpecies).slice(0, 10), nick = $("f-nick").value.trim();
      if (!nick || nick === old) $("f-nick").value = gd.speciesName(species).slice(0, 10);
      setFormChoices(species, 0);  // forms differ per species
    }
    S.shownSpecies = species;
    if (S.formSpecies !== species) setFormChoices(species, +$("f-form").value || 0);
    const form = BB2.clamp(parseInt($("f-form").value, 10) || 0, 0, 31);
    const shiny = $("f-shiny").checked, female = $("f-gender").selectedIndex === 1;
    const u = gd.sprite(species, shiny, female, form), img = $("sprite");
    if (u) { img.src = u; $("spriteNote").textContent = ""; } else { img.removeAttribute("src"); $("spriteNote").textContent = "(no sprite)"; }
    const item = C.item.tryGet(0), mega = item ? gd.megaForm(species, item) : null;
    if (mega) {
      const [mform, kind] = mega, mu = gd.sprite(species, shiny, female, mform);
      $("megaCaption").textContent = `${kind} form (holding ${gd.itemName(item)})`;
      $("megaBox").hidden = false;
      if (mu) $("megaSprite").src = mu; else $("megaSprite").removeAttribute("src");
    } else { $("megaCaption").textContent = ""; $("megaBox").hidden = true; }
    const p = gd.personalFor(species, 0);
    if (p) $("genderHint").textContent = { 0: "This species is always male.", 254: "This species is always female.", 255: "This species is genderless." }[p.gender] || "";
    updateLegal(species, form);
    showStatsFromForm();
  }

  /* ---------------- legal moves / abilities ---------------- */
  function updateLegal(species, form) {
    const key = species + "," + form;
    if (key !== S.legalKey) {
      S.legalKey = key;
      S.legalMoves = S.gd.learnable(species, form);
      S.combos.moves.forEach((c) => c.setPreferred(S.legalMoves));
      S.legalAbils = S.gd.legalAbilities(species, form);
      S.combos.ability.setPreferred(new Map(S.legalAbils));
    }
    for (let i = 0; i < 4; i++) updatePPMax(i);
    updateAbilityHint();
  }
  function updateAbilityHint() {
    const ab = S.legalAbils || [], el = $("abilityHint");
    if (!ab.length) { el.textContent = ""; return; }
    const names = ab.map(([a, lab]) => S.gd.abilityName(a) + (lab.startsWith("Hidden") ? " (hidden)" : "")).join(" / ");
    const cur = S.combos.ability.tryGet();
    const bad = cur !== null && !ab.some(([a]) => a === cur);
    el.textContent = (bad ? "⚠ Not one of its normal abilities: " : "Normal abilities: ") + names;
    el.className = "hint span3 " + (bad ? "legal-warn" : "legal-ok");
  }
  function syncHiddenFlag() {
    const cur = S.combos.ability.tryGet(), hit = (S.legalAbils || []).find(([a]) => a === cur);
    if (hit) $("f-hidden").checked = hit[1].startsWith("Hidden");
    updateAbilityHint();
  }

  const ppUpsOf = (i) => BB2.clamp(+S.ppUps[i].value || 0, 0, 3);
  function ppMaxFor(i, move) { return S.gd.maxPP(move, ppUpsOf(i)); }
  /** New PP Ups: if PP was full (or is now too high), make it the new max. */
  function onPPUpsChanged(i) {
    const m = S.combos.moves[i].tryGet();
    if (m === null) return;
    if (!m) S.ppUps[i].value = 0;
    const oldMax = S.gd.maxPP(m, S.editingPPUps[i]), newMax = ppMaxFor(i, m), pp = parseInt(S.ppInputs[i].value, 10);
    if (Number.isNaN(pp) || pp >= oldMax || pp > newMax) S.ppInputs[i].value = newMax;
    S.editingPPUps[i] = ppUpsOf(i);
    updatePPMax(i);
  }
  function maxPPUps() {
    for (let i = 0; i < 4; i++) {
      const m = S.combos.moves[i].tryGet();
      if (!m) continue;
      S.ppUps[i].value = 3; onPPUpsChanged(i); S.ppInputs[i].value = ppMaxFor(i, m);
    }
    status("PP Ups set to 3 and PP filled. Click Apply to keep them.");
  }
  function updatePPMax(i) {
    const m = S.combos.moves[i].tryGet();
    if (m === null) { S.ppMax[i].textContent = ""; return; }
    const mx = ppMaxFor(i, m), legal = S.legalMoves, el = S.ppMax[i];
    el.className = "ppmax";
    if (!m) el.textContent = "";
    else if (!legal) el.textContent = "/ " + mx;
    else if (legal.has(m)) { el.textContent = `/ ${mx}  ✓ ${legal.get(m)}`; el.classList.add("legal-ok"); }
    else {
      const tm = S.gd.uncheckedTm(m);
      el.textContent = tm ? `/ ${mx}  ? only if it can use ${tm}` : `/ ${mx}  ⚠ not normally learnable`;
      el.classList.add(tm ? "legal-maybe" : "legal-warn");
    }
    S.ppInputs[i].max = Math.max(mx, 0);
  }
  function onMoveChanged(i) {
    const m = S.combos.moves[i].tryGet();
    if (m === null) return;
    if (m !== S.shownMoves[i]) { S.editingPPUps[i] = 0; S.ppUps[i].value = 0; S.shownMoves[i] = m; S.ppInputs[i].value = S.gd.maxPP(m); }
    updatePPMax(i);
  }
  function refillPP() {
    for (let i = 0; i < 4; i++) {
      const m = S.combos.moves[i].tryGet();
      if (m === null) continue;
      onMoveChanged(i); S.ppInputs[i].value = ppMaxFor(i, m);
    }
  }
  function updateHPLabel() {
    const ivs = [0, 0, 0, 0, 0, 0];
    for (let di = 0; di < 6; di++) {
      const v = parseInt(S.ivIn[di].value, 10);
      if (Number.isNaN(v)) { $("hpNow").textContent = ""; return; }
      ivs[DISPLAY_TO_STORE[di]] = BB2.clamp(v, 0, 31);
    }
    const [t, power] = hiddenPower(ivs);
    $("hpNow").textContent = `Current: ${HP_TYPES[t]} (${power})`;
  }
  function applyHPPreset() {
    const t = $("hpPreset").value;
    if (t === "") return;
    const ivs = HP_SPREADS[t];
    DISPLAY_TO_STORE.forEach((si, di) => (S.ivIn[di].value = ivs[si]));
    updateHPLabel(); showStatsFromForm();
    status(`IVs set for Hidden Power ${HP_TYPES[t]}. Click Apply to keep them.`);
  }

  async function applyMon() {
    const i = S.current;
    let pk = i !== null ? getSelectedMon() : null;
    if (!pk || pk.isEmpty) { await info("Nothing selected", "Select a Pokémon first."); return; }
    pk = pk.copy();
    const gd = S.gd, C = S.combos;
    try {
      const oldSpecies = pk.species, species = C.species.get();
      pk.species = species;
      pk.form = intOf($("f-form"), 0, 31, "Form");
      const p = gd.personalFor(species, pk.form);
      if (!p) throw new Error("No species data for #" + species);
      let level = intOf($("f-level"), 1, 100, "Level");
      const op = gd.personalFor(oldSpecies, pk.form), oldLevel = op ? levelForExp(op.growth, pk.exp) : null;
      if (level !== oldLevel) {
        level = await checkLevelCap(level, gd.speciesName(species));
        if (level === null) return;
        $("f-level").value = level;
      }
      if (levelForExp(p.growth, pk.exp) !== level || species !== oldSpecies) pk.exp = expForLevel(p.growth, level);
      let nick = $("f-nick").value;
      if (!pk.isNicknamed && (nick === gd.speciesName(oldSpecies) || !nick)) nick = gd.speciesName(species);
      pk.nickname = Array.from(nick).slice(0, 10).join("");
      pk.isNicknamed = Array.from(nick).slice(0, 10).join("") !== gd.speciesName(species).slice(0, 10);
      pk.nature = C.nature.get();
      pk.ability = C.ability.get();
      pk.hiddenAbility = $("f-hidden").checked;
      pk.heldItem = C.item.get();
      pk.ball = C.ball.get();
      pk.friendship = intOf($("f-friend"), 0, 255, "Friendship");
      for (let m = 0; m < 4; m++) {
        const move = C.moves[m].get();
        let pp = intOf(S.ppInputs[m], 0, 99, "PP");
        const ups = move ? ppUpsOf(m) : 0;
        if (move !== pk.getMove(m) && move !== S.shownMoves[m]) pp = gd.maxPP(move, ups);  // a new move starts with full PP
        pk.setPPUp(m, ups);
        pp = Math.min(pp, gd.maxPP(move, ups));
        pk.setMove(m, move); pk.setPP(m, pp);
      }
      let evTotal = 0;
      for (let di = 0; di < 6; di++) {
        const si = DISPLAY_TO_STORE[di];
        pk.setIV(si, intOf(S.ivIn[di], 0, 31, STAT_LABELS[di] + " IV"));
        const ev = intOf(S.evIn[di], 0, 255, STAT_LABELS[di] + " EV");
        pk.setEV(si, ev); evTotal += ev;
      }
      if (evTotal > 510 && !(await confirmYN("EVs", `EV total is ${evTotal} (normal max is 510). Keep it?`))) return;
      const want = $("f-gender").selectedIndex;
      if (want < 2) pk.setGender(want, p.gender);
      if ($("f-shiny").checked && !pk.isShiny) pk.makeShiny();
      else if (!$("f-shiny").checked && pk.isShiny) pk.pid = (pk.pid ^ 0x10000000) >>> 0;
      pk.setGenderFromRatio(p.gender);
    } catch (e) { await info("Can't apply", e.message); return; }
    putMon(i, pk);
    refreshSlots(i); selectSlot(i);
    mark("Updated " + gd.speciesName(pk.species) + ".");
  }

  /* ---------------- Showdown import ---------------- */
  function templateMon() {
    const src = S.party.find((p) => !p.isEmpty);
    if (!src) throw new Error("Couldn't find a Pokémon in your party to copy trainer details from.");
    const pk = src.copy(); pk.asStored();
    const d = pk.d;
    d[0x16] = 0; d.fill(0, 0x1e, 0x28); d.fill(0, 0x3c, 0x40); d.fill(0, 0x60, 0x64);
    d[0x40] &= ~0x01; d[0x82] = 0;
    BB2.w32(d, 0x38, BB2.u32(d, 0x38) & 0x3fffffff);
    pk.pid = crypto.getRandomValues(new Uint32Array(1))[0];
    return pk;
  }
  function buildFromSet(text, current, evMode, defaultLevel) {
    const gd = S.gd, s = BB2.parseSet(text), notes = [];
    const pk = current && !current.isEmpty ? current.copy() : templateMon();
    pk.asStored();
    if (!S.idx) S.idx = {
      species: new BB2.NameIndex(gd.species, (i, n) => (i < 650 || i >= 710) && n !== "Egg" && n !== "Bad Egg"),
      items: new BB2.NameIndex(gd.items, (i, n) => n !== "???"),
      moves: new BB2.NameIndex(gd.moves, (i, n) => !n.startsWith("---")),
      abilities: new BB2.NameIndex(gd.abilities, (i, n) => n !== "--"),
      natures: new BB2.NameIndex(gd.natures),
    };
    const idx = S.idx;
    const [base, battle] = BB2.splitSpecies(s.species || "");
    let [sp, formWords, why] = BB2.resolveSpecies(idx.species, base);
    if (sp === null) throw new Error("Species: " + why);
    if (why) notes.push(why);
    pk.species = sp;
    let p = gd.personalFor(sp, 0), form = 0;
    if (formWords.length) {
      const f = BB2.matchForm(gd.formChoices(sp), gd.speciesName(sp), formWords);
      if (f !== null) { form = f; notes.push(`Set the ${gd.formName(sp, f)} form.`); }
      else notes.push(`'${base}' isn't a form this ROM has, so it was imported as ${gd.speciesName(sp)}; set Form by hand if needed.`);
    }
    if (battle) notes.push(`${s.species} is a battle-only form, so it was imported as ${gd.formName(sp, form)}.`);
    pk.form = form;
    p = gd.personalFor(sp, form) || p;
    pk.exp = expForLevel(p.growth, BB2.clamp(s.level || defaultLevel, 1, 100));
    let item = 0;
    if (s.item) {
      [item, why] = idx.items.find(s.item);
      if (item === null) { notes.push(`Item: ${why}, so no item was given.`); item = 0; }
      else if (why) notes.push("Item: " + why);
    }
    pk.heldItem = item;
    const sa = p.abilities.slice();
    let ab;
    if (s.ability) {
      [ab, why] = idx.abilities.find(s.ability);
      if (ab === null) { notes.push(`Ability: ${why}; kept ${gd.abilityName(sa[0])}.`); ab = sa[0]; }
      else if (why) notes.push("Ability: " + why);
    } else ab = sa[0];
    if (battle && !sa.includes(ab)) {
      notes.push(`${gd.abilityName(ab)} is the ${battle[0].toUpperCase() + battle.slice(1)} form's ability; the base Pokémon got ${gd.abilityName(sa[0])} instead (it changes ability when it transforms in battle).`);
      ab = sa[0];
    }
    pk.ability = ab;
    pk.hiddenAbility = ab === sa[2] && !sa.slice(0, 2).includes(ab);
    let [nat, nwhy] = idx.natures.find(s.nature || "Serious");
    if (nat === null) { notes.push(`Nature: ${nwhy}; set to Serious.`); [nat] = idx.natures.find("Serious"); }
    pk.nature = nat || 0;
    for (let m = 0; m < 4; m++) {
      let mid = 0;
      if (m < s.moves.length) {
        [mid, why] = idx.moves.find(s.moves[m]);
        if (mid === null) { notes.push(`Move ${m + 1}: ${why}, left empty.`); mid = 0; }
        else if (why) notes.push(`Move ${m + 1}: ${why}`);
      }
      pk.setMove(m, mid); pk.setPPUp(m, 0); pk.setPP(m, gd.maxPP(mid));
    }
    const [evs, evNote] = BB2.evsFromSet(s.evs, evMode);
    if (evNote) notes.push(evNote);
    evs.forEach((v, si) => pk.setEV(si, v));
    let ivs;
    if (Object.keys(s.ivs).length) ivs = [0, 1, 2, 3, 4, 5].map((si) => s.ivs[si] ?? 31);
    else if (HP_TYPES.includes(s.hpType)) { ivs = HP_SPREADS[HP_TYPES.indexOf(s.hpType)]; notes.push(`IVs set for Hidden Power ${s.hpType}.`); }
    else ivs = [31, 31, 31, 31, 31, 31];
    ivs.forEach((v, si) => pk.setIV(si, v));
    const nick = s.nickname || gd.speciesName(sp), n10 = Array.from(nick).slice(0, 10).join("");
    pk.nickname = n10;
    pk.isNicknamed = !!s.nickname && n10 !== gd.speciesName(sp).slice(0, 10);
    pk.friendship = s.happiness === null ? 255 : BB2.clamp(s.happiness, 0, 255);
    if (s.gender) pk.setGender(s.gender === "F" ? 1 : 0, p.gender);
    if (s.shiny && !pk.isShiny) pk.makeShiny();
    else if (!s.shiny && pk.isShiny) pk.pid = (pk.pid ^ 0x10000000) >>> 0;
    pk.setGenderFromRatio(p.gender);
    return [pk, notes];
  }
  async function importDialog() {
    if (!S.save) return;
    const i = S.sel;
    if (i === null || i === undefined) { await info("Import set", "Select the slot to import into first (an empty slot works)."); return; }
    const cur = getSelectedMon(), d = $("dlgImport");
    $("impTarget").textContent = cur && !cur.isEmpty ? `It will replace ${S.gd.speciesName(cur.species)} in this slot.` : "It will go into this empty slot.";
    $("impLevel").value = cur && !cur.isEmpty ? S.gd.levelOf(cur) : levelCap() || 100;
    d.showModal();
    $("impText").focus();
    $("impCancel").onclick = () => d.close();
    $("impGo").onclick = async () => {
      let pk, notes;
      try {
        const level = intOf($("impLevel"), 1, 100, "Level");
        [pk, notes] = buildFromSet($("impText").value, cur, d.querySelector("input[name=evmode]:checked").value, level);
      } catch (e) { await info("Import set", e.message); return; }
      const growth = S.gd.personalFor(pk.species, pk.form).growth, got = levelForExp(growth, pk.exp);
      const use = await checkLevelCap(got, S.gd.speciesName(pk.species));
      if (use === null) return;
      if (use !== got) { pk.exp = expForLevel(growth, use); notes.push(`Level set to your level cap (${use}) instead of ${got}.`); }
      try { putMon(i, pk); } catch (e) { await info("Import set", e.message); return; }
      d.close();
      refreshSlots(); selectSlot(Math.min(i, slotCount(S.view) - 1));
      const name = S.gd.speciesName(pk.species);
      mark("Imported " + name + ".");
      if (notes.length) await info("Imported " + name, "Imported, with these notes:\n\n• " + notes.join("\n• "));
    };
  }

  /* ---------------- bag ---------------- */
  function refreshPocketTabs() {
    $("pockets").replaceChildren(...POCKETS.map(([name], p) => {
      const b = document.createElement("button");
      b.innerHTML = `${esc(name)}<small>${S.save ? S.save.getPocket(p).length : 0}</small>`;
      if (p === S.pocket) b.className = "on";
      b.onclick = () => { S.pocket = p; S.bagSel = null; refreshBag(); };
      return b;
    }));
  }
  function refreshBag(keep) {
    refreshPocketTabs();
    const list = $("bagList"), flt = $("bagFilter").value.trim().toLowerCase(), gd = S.gd;
    const head = document.createElement("div");
    head.className = "listhead";
    head.innerHTML = '<span></span><span data-sort="name">Item (click to sort A–Z)</span><span></span><span data-sort="qty">Qty</span>';
    head.querySelectorAll("[data-sort]").forEach((s) => (s.onclick = () => bagSort(s.dataset.sort)));
    const rows = [head];
    S.save.getPocket(S.pocket).forEach(([item, qty], n) => {
      const label = gd.itemLabel(item);
      if (flt && !label.toLowerCase().includes(flt)) return;
      const r = document.createElement("div");
      r.className = "irow"; r.dataset.n = n;
      const ic = gd.itemIcon(item);
      r.innerHTML = `${ic ? `<img src="${ic}" alt="">` : "<span></span>"}<span>${esc(label)}</span><span></span><span class="q">${qty}</span>`;
      rows.push(r);
    });
    list.replaceChildren(...rows);
    S.bagSel = keep !== undefined && keep !== null && list.querySelector(`.irow[data-n="${keep}"]`) ? keep : null;
    if (S.bagSel !== null) { const r = list.querySelector(`.irow[data-n="${keep}"]`); r.classList.add("sel"); r.scrollIntoView({ block: "nearest" }); }
    showBagItem();
  }
  function showBagItem() {
    const gd = S.gd, list = S.save.getPocket(S.pocket), it = S.bagSel !== null ? list[S.bagSel] : null;
    const ic = it && gd.itemIcon(it[0]);
    if (ic) $("bagIcon").src = ic; else $("bagIcon").removeAttribute("src");
    $("bagName").textContent = it ? gd.itemLabel(it[0]) : "Select an item in the list";
    $("bagDesc").textContent = it ? gd.itemDescText(it[0]) : "";
    $("bagQty").value = it ? it[1] : "";
    $("bagQty").max = POCKETS[S.pocket][3];
    ["bagUpdate", "bagRemove", "bagQty", "bagMax"].forEach((id) => ($(id).disabled = !it));
  }
  function bagSort(how) {
    const items = S.save.getPocket(S.pocket), gd = S.gd;
    const key = (it) => BB2.naturalKey(gd.itemLabel(it[0]));
    items.sort(how === "name" ? (a, b) => BB2.cmpKeys(key(a), key(b)) : (a, b) => b[1] - a[1] || BB2.cmpKeys(key(a), key(b)));
    S.save.setPocket(S.pocket, items);
    S.bagSel = null; refreshBag();
    mark(`${POCKETS[S.pocket][0]} pocket sorted ${how === "name" ? "A–Z" : "by quantity"}.`);
  }
  async function bagUpdate() {
    if (S.bagSel === null) return;
    const items = S.save.getPocket(S.pocket);
    try { items[S.bagSel][1] = intOf($("bagQty"), 1, POCKETS[S.pocket][3], "Quantity"); }
    catch (e) { await info("Bag", e.message); return; }
    S.save.setPocket(S.pocket, items);
    refreshBag(S.bagSel); mark("Bag updated.");
  }
  function bagRemove() {
    if (S.bagSel === null) return;
    const items = S.save.getPocket(S.pocket);
    const [gone] = items.splice(S.bagSel, 1);
    S.save.setPocket(S.pocket, items);
    refreshBag(Math.min(S.bagSel, items.length - 1));
    mark(`Removed ${S.gd.itemLabel(gone[0])}.`);
  }
  /** Add qty to the item's pocket (topping up a stack, capped). Returns [pocket, new qty]. */
  function bagGive(item, qty) {
    const p = S.gd.pocketOf(item), [name, , slots, maxq] = POCKETS[p], items = S.save.getPocket(p);
    let now;
    const have = items.find((it) => it[0] === item);
    if (have) { have[1] = Math.min(maxq, have[1] + qty); now = have[1]; }
    else {
      if (items.length >= slots) throw new Error(`The ${name} pocket is full (${slots} items).`);
      now = Math.min(maxq, qty); items.push([item, now]);
    }
    S.save.setPocket(p, items);
    return [p, now];
  }

  /* ---------------- Add Items window ---------------- */
  const AD = { sel: new Set(), anchor: null, order: [], last: null };
  function openAddItems() {
    if (!S.save) return;
    const gd = S.gd;
    AD.all = gd.items.map((n, i) => [i, n]).filter(([i, n]) => i > 0 && n && n !== "???").map(([i]) => [i, gd.itemLabel(i)]);
    AD.sel.clear(); AD.last = null;
    $("addPocket").replaceChildren(new Option("All pockets", -1), ...POCKETS.map(([n], p) => new Option(n, p)));
    $("addPocket").value = S.pocket;
    $("addSearch").value = ""; $("addStatus").textContent = "";
    renderAdd();
    $("dlgAdd").showModal();
    $("addSearch").focus();
  }
  function ownedCounts() {
    const have = new Map();
    for (let p = 0; p < POCKETS.length; p++) for (const [i, q] of S.save.getPocket(p)) have.set(i, (have.get(i) || 0) + q);
    return have;
  }
  function renderAdd() {
    const gd = S.gd, text = $("addSearch").value.trim().toLowerCase(), pk = +$("addPocket").value;
    const hide = $("addHide").checked, how = $("addSort").value, have = ownedCounts();
    let rows = AD.all.filter(([i, l]) => (!text || l.toLowerCase().includes(text) || text === String(i)) && (pk < 0 || gd.pocketOf(i) === pk) && !(hide && have.get(i)));
    const nk = (r) => BB2.naturalKey(r[1]);
    if (how === "Item number") rows.sort((a, b) => a[0] - b[0]);
    else if (how === "Pocket, then A–Z") rows.sort((a, b) => gd.pocketOf(a[0]) - gd.pocketOf(b[0]) || BB2.cmpKeys(nk(a), nk(b)));
    else rows.sort((a, b) => (how === "Z–A" ? -1 : 1) * BB2.cmpKeys(nk(a), nk(b)));
    AD.order = rows.map((r) => r[0]);
    for (const id of [...AD.sel]) if (!AD.order.includes(id)) AD.sel.delete(id);
    const list = $("addList"), head = document.createElement("div");
    head.className = "listhead";
    head.innerHTML = '<span></span><span>Item</span><span>Pocket</span><span>In bag</span>';
    const frag = [head];
    for (const [i, l] of rows) {
      const r = document.createElement("div");
      r.className = "irow" + (AD.sel.has(i) ? " sel" : ""); r.dataset.id = i;
      r.innerHTML = `<img data-icon="${i}" alt=""><span>${esc(l)}</span><span class="pk">${POCKETS[gd.pocketOf(i)][0]}</span><span class="q">${have.get(i) || ""}</span>`;
      frag.push(r);
    }
    list.replaceChildren(...frag);
    lazyIcons(list);
    showAddInfo();
  }
  let iconObserver = null;
  function lazyIcons(root) {
    if (!("IntersectionObserver" in window)) { root.querySelectorAll("img[data-icon]").forEach(setIcon); return; }
    if (iconObserver) iconObserver.disconnect();
    iconObserver = new IntersectionObserver((ents) => ents.forEach((e) => { if (e.isIntersecting) { setIcon(e.target); iconObserver.unobserve(e.target); } }), { root, rootMargin: "200px" });
    root.querySelectorAll("img[data-icon]").forEach((im) => iconObserver.observe(im));
  }
  function setIcon(im) { const u = S.gd.itemIcon(+im.dataset.icon); if (u) im.src = u; im.removeAttribute("data-icon"); }
  function showAddInfo() {
    const gd = S.gd, sel = AD.order.filter((i) => AD.sel.has(i));
    const icon = sel.length ? gd.itemIcon(sel[0]) : null;
    if (icon) $("addIcon").src = icon; else $("addIcon").removeAttribute("src");
    if (!sel.length) { $("addName").textContent = "Pick one or more items (Ctrl/Shift-click to pick several)"; $("addDesc").textContent = ""; }
    else if (sel.length === 1) { $("addName").textContent = `${gd.itemLabel(sel[0])} · ${POCKETS[gd.pocketOf(sel[0])][0]} pocket`; $("addDesc").textContent = gd.itemDescText(sel[0]); }
    else { $("addName").textContent = `${sel.length} items selected`; $("addDesc").textContent = sel.slice(0, 12).map((i) => gd.itemLabel(i)).join(", ") + (sel.length > 12 ? " …" : ""); }
    $("addGo").disabled = !sel.length;
  }
  function addClick(e) {
    const r = e.target.closest(".irow");
    if (!r) return;
    const id = +r.dataset.id;
    if (e.shiftKey && AD.anchor !== null) {
      const a = AD.order.indexOf(AD.anchor), b = AD.order.indexOf(id);
      if (!e.ctrlKey && !e.metaKey) AD.sel.clear();
      AD.order.slice(Math.min(a, b), Math.max(a, b) + 1).forEach((x) => AD.sel.add(x));
    } else if (e.ctrlKey || e.metaKey) { if (AD.sel.has(id)) AD.sel.delete(id); else AD.sel.add(id); AD.anchor = id; }
    else { AD.sel.clear(); AD.sel.add(id); AD.anchor = id; }
    $("addList").querySelectorAll(".irow").forEach((x) => x.classList.toggle("sel", AD.sel.has(+x.dataset.id)));
    showAddInfo();
  }
  async function addSelected() {
    const sel = AD.order.filter((i) => AD.sel.has(i));
    if (!sel.length) return;
    let qty;
    try { qty = intOf($("addQty"), 1, 999, "Quantity"); } catch (e) { await info("Add items", e.message); return; }
    const done = [], errors = new Set();
    for (const i of sel) {
      try { const [p, now] = bagGive(i, qty); AD.last = [p, i]; done.push(`${S.gd.itemLabel(i)} ×${now}`); }
      catch (e) { errors.add(e.message); }
    }
    if (done.length) {
      mark(`Added ${done.length} item${done.length === 1 ? "" : "s"} to the bag.`);
      $("addStatus").textContent = "In bag now: " + done.slice(0, 6).join(", ") + (done.length > 6 ? " …" : "");
      const scroll = $("addList").scrollTop; renderAdd(); $("addList").scrollTop = scroll;
    }
    if (errors.size) await info("Add items", [...errors].join("\n"));
  }
  function closeAddItems() {
    $("dlgAdd").close();
  }
  function afterAddClosed() {
    if (AD.last) {
      const [p, item] = AD.last;
      S.pocket = p; $("bagFilter").value = "";
      const n = S.save.getPocket(p).findIndex((it) => it[0] === item);
      refreshBag(n);
    } else refreshBag();
  }

  /* ---------------- Pokédex ---------------- */
  const REGIONS = [["Kanto", 1, 151], ["Johto", 152, 251], ["Hoenn", 252, 386], ["Sinnoh", 387, 493], ["Unova", 494, 649],
    ["Kalos", 650, 721], ["Alola", 722, 809], ["Galar & Hisui", 810, 905], ["Paldea", 906, 1025]];
  const TYPE_NAMES = ["Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel",
    "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon", "Dark", "Fairy"];
  const STATE_NAMES = ["not seen", "seen", "caught"], STATE_CLASS = ["unseen", "seen", "caught"];
  const DX = { built: false, sel: 1, shown: [] };  // sel and shown are National numbers
  const dexNo = (n) => "No. " + String(n).padStart(4, "0");
  const dexSp = (n) => NATIONAL[n - 1];
  const dexGet = (n) => S.save.dexState(dexSp(n));
  function dexSet(n, state) { return S.save.setDexState(dexSp(n), state, S.gd.personal[dexSp(n)].gender === 254); }
  const dexCard = (n) => $("dexGrid").querySelector(`.dexcard[data-n="${n}"]`);

  /** A new save was opened. */
  function resetDex() { DX.built = false; if (S.tab === "dex") openDex(); }
  function openDex() {
    const why = S.save.dexProblem();
    $("dexProblem").hidden = !why; $("dexMain").hidden = !!why;
    if (why) { $("dexProblem").textContent = why + " To be safe, its Pokédex can't be edited here."; return; }
    if (!DX.built) buildDex();
  }
  function buildDex() {
    DX.built = true;
    const gd = S.gd;
    $("dexGrid").replaceChildren(...NATIONAL.map((sp, i) => {
      const c = document.createElement("div");
      c.className = "dexcard"; c.dataset.n = i + 1;
      c.innerHTML = `<button class="ballbtn" tabindex="-1" aria-label="Switch ${esc(gd.speciesName(sp))} between not seen, seen and caught"><span class="ball"></span></button>` +
        `<span class="no">${String(i + 1).padStart(4, "0")}</span><img data-sp="${sp}" alt=""><span class="nm">${esc(gd.speciesName(sp))}</span>`;
      return c;
    }));
    if (DX.obs) DX.obs.disconnect();
    DX.obs = new IntersectionObserver((ents) => ents.forEach((e) => {
      if (!e.isIntersecting) return;
      DX.obs.unobserve(e.target);
      const u = S.gd.icon(+e.target.dataset.sp); if (u) e.target.src = u;
    }), { root: $("dexGrid"), rootMargin: "300px" });
    $("dexGrid").querySelectorAll("img").forEach((im) => DX.obs.observe(im));
    filterDex();
    selectDex(DX.shown.includes(DX.sel) ? DX.sel : DX.shown[0] || 1);
  }
  function paintDex(n) {
    const c = dexCard(n), st = dexGet(n);
    if (!c) return;
    c.className = `dexcard ${STATE_CLASS[st]}${n === DX.sel ? " sel" : ""}`;
    c.hidden = !DX.shownSet.has(n);
    c.title = `${dexNo(n)} ${S.gd.speciesName(dexSp(n))}: ${STATE_NAMES[st]}`;
  }
  function countDex() {
    let seen = 0, caught = 0;
    for (let n = 1; n <= NATIONAL.length; n++) { const st = dexGet(n); if (st) seen++; if (st === DEX.CAUGHT) caught++; }
    $("dexSeen").textContent = seen; $("dexCaught").textContent = caught;
    $("dexTotal").textContent = `of ${NATIONAL.length}`;
  }
  function filterDex() {
    const q = $("dexSearch").value.trim().toLowerCase(), show = $("dexShow").value, g = $("dexGen").value, r = g === "" ? null : REGIONS[+g];
    const num = /^#?\d+$/.test(q) ? parseInt(q.replace("#", ""), 10) : null;
    DX.shown = [];
    for (let n = 1; n <= NATIONAL.length; n++) {
      if (r && (n < r[1] || n > r[2])) continue;
      if (num !== null ? n !== num : q && !S.gd.speciesName(dexSp(n)).toLowerCase().includes(q)) continue;
      const st = dexGet(n);
      if (show !== "all" && (show === "x" ? st === DEX.CAUGHT : st !== +show)) continue;
      DX.shown.push(n);
    }
    DX.shownSet = new Set(DX.shown);
    for (let n = 1; n <= NATIONAL.length; n++) paintDex(n);
    $("dexShown").textContent = DX.shown.length;
    $("dexBulk").querySelectorAll("button").forEach((b) => (b.disabled = !DX.shown.length));
    countDex();
  }
  function showDexEntry() {
    const n = DX.sel, sp = dexSp(n), gd = S.gd, st = dexGet(n), raw = gd.personal[sp].raw;
    $("dexNo").textContent = dexNo(n);
    $("dexName").textContent = gd.speciesName(sp);
    $("dexEntry").className = "dexentry " + STATE_CLASS[st];
    const u = gd.sprite(sp, false, gd.personal[sp].gender === 254); if (u) $("dexSprite").src = u; else $("dexSprite").removeAttribute("src");
    $("dexTypes").innerHTML = [...new Set([raw[6], raw[7]])].map((t) => `<span class="ty ty-${(TYPE_NAMES[t] || "").toLowerCase()}">${TYPE_NAMES[t] || "?"}</span>`).join("");
    $("dexState").querySelectorAll("button").forEach((b) => { b.classList.toggle("on", +b.dataset.state === st); b.setAttribute("aria-pressed", +b.dataset.state === st); });
  }
  function selectDex(n, scroll) {
    const old = DX.sel;
    DX.sel = n;
    paintDex(old); paintDex(n);
    const c = dexCard(n); if (c && scroll) c.scrollIntoView({ block: "nearest" });
    showDexEntry();
  }
  function setDex(n, state) {
    if (dexSet(n, state)) { countDex(); mark(`${S.gd.speciesName(dexSp(n))} set to ${STATE_NAMES[state]}.`); }
    paintDex(n); if (n === DX.sel) showDexEntry();
  }
  async function bulkDex(state) {
    const list = DX.shown.filter((n) => dexGet(n) !== state);
    if (!list.length) { status(`All ${DX.shown.length} shown are already ${STATE_NAMES[state]}.`); return; }
    if (!(await confirmYN("Change the Pokédex?", `Set ${list.length} Pokémon to ${STATE_NAMES[state]}?`))) return;
    list.forEach((n) => dexSet(n, state));
    filterDex(); showDexEntry();
    mark(`${list.length} Pokédex entries set to ${STATE_NAMES[state]}.`);
  }
  function dexOwned() {
    const own = new Set(), add = (pk) => { if (!pk.isEmpty && !pk.isEgg) own.add(pk.species); };
    S.party.forEach(add);
    for (let b = 0; b < BOX_COUNT; b++) for (let i = 0; i < BOX_SLOTS; i++) add(S.save.getBoxMon(b, i));
    let k = 0;
    for (let n = 1; n <= NATIONAL.length; n++) if (own.has(dexSp(n)) && dexSet(n, DEX.CAUGHT)) k++;
    filterDex(); showDexEntry();
    if (k) mark(`${k} Pokémon you own marked as caught.`); else status("Every Pokémon you own is already marked as caught.");
  }
  function wireDex() {
    $("dexGen").replaceChildren(new Option("All regions", ""), ...REGIONS.map(([t], i) => new Option(t, i)));
    $("dexSearch").oninput = $("dexGen").onchange = $("dexShow").onchange = () => {
      filterDex(); $("dexGrid").scrollTop = 0;
      if (DX.shown.length && !DX.shownSet.has(DX.sel)) selectDex(DX.shown[0]);
    };
    const next = (n) => (dexGet(n) + 1) % 3;
    $("dexGrid").onclick = (e) => {
      const c = e.target.closest(".dexcard"); if (!c) return;
      const n = +c.dataset.n;
      selectDex(n);
      if (e.target.closest(".ballbtn")) setDex(n, next(n));
      $("dexGrid").focus({ preventScroll: true });
    };
    $("dexGrid").onkeydown = (e) => {
      if (e.key === " " || e.key === "Enter") { if (!e.ctrlKey && !e.metaKey && DX.shown.length) { e.preventDefault(); setDex(DX.sel, next(DX.sel)); } return; }
      const cols = getComputedStyle($("dexGrid")).gridTemplateColumns.split(" ").length;
      const d = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -cols, ArrowDown: cols }[e.key];
      if (!d || !DX.shown.length) return;
      e.preventDefault();
      const k = DX.shown.indexOf(DX.sel) + d;
      if (k >= 0 && k < DX.shown.length) selectDex(DX.shown[k], true);
    };
    $("dexState").onclick = (e) => { const b = e.target.closest("button"); if (b) setDex(DX.sel, +b.dataset.state); };
    $("dexBulk").onclick = (e) => { const b = e.target.closest("button"); if (b) bulkDex(+b.dataset.state); };
    $("dexOwned").onclick = dexOwned;
  }

  /* ---------------- trainer ---------------- */
  const BADGES = [["Basic", "Cheren"], ["Toxic", "Roxie"], ["Insect", "Burgh"], ["Bolt", "Elesa"], ["Quake", "Clay"], ["Jet", "Skyla"], ["Legend", "Drayden"], ["Wave", "Marlon"]];
  const pad5 = (n) => String(n).padStart(5, "0");
  function showTrainer() {
    const s = S.save;
    $("trainer").innerHTML = `Trainer <b>${esc(s.trainerName)}</b> · TID ${pad5(s.tid)} · SID ${pad5(s.sid)} · <span class="muted">${esc(s.name)}</span>`;
  }
  function refreshTrainer() {
    const s = S.save, [h, m, sec] = s.playTime;
    $("trName").value = s.trainerName; $("trRival").value = s.rivalName; $("trGender").value = s.trainerGender;
    $("trTid").value = s.tid; $("trSid").value = s.sid;
    $("trH").value = h; $("trM").value = m; $("trS").value = sec;
    $("money").value = s.money; $("bp").value = s.bp;
    $("trBadges").replaceChildren(...BADGES.map(([b, leader], i) => {
      const l = document.createElement("label");
      l.className = "check";
      l.innerHTML = `<input type="checkbox" ${s.badgeFlags & (1 << i) ? "checked" : ""}> ${b} Badge <span class="muted small">${leader}</span>`;
      return l;
    }));
  }
  function nameOf(el, what) {
    const v = el.value.trim();
    if (!v) throw new Error(`${what} can't be empty.`);
    if (v.length > NAME_MAX) throw new Error(`${what} can be at most ${NAME_MAX} characters.`);
    return v;
  }
  async function applyTrainer() {
    const s = S.save;
    let name, rival, tid, sid, time, money, bp;
    try {
      name = nameOf($("trName"), "Your name"); rival = nameOf($("trRival"), "Your rival's name");
      tid = intOf($("trTid"), 0, 65535, "Trainer ID"); sid = intOf($("trSid"), 0, 65535, "Secret ID");
      time = [intOf($("trH"), 0, 999, "Hours"), intOf($("trM"), 0, 59, "Minutes"), intOf($("trS"), 0, 59, "Seconds")];
      money = intOf($("money"), 0, MONEY_MAX, "Money"); bp = intOf($("bp"), 0, BP_MAX, "BP");
    } catch (e) { await info("Trainer", e.message); return; }
    const gender = +$("trGender").value, old = [s.trainerName, s.tid, s.sid], oldGender = s.trainerGender;
    const who = name !== old[0] || tid !== old[1] || sid !== old[2] || gender !== oldGender;
    if (name !== old[0]) s.trainerName = name;
    if (rival !== s.rivalName) s.rivalName = rival;
    if (tid !== s.tid) s.tid = tid;
    if (sid !== s.sid) s.sid = sid;
    if (gender !== oldGender) s.trainerGender = gender;
    if (time.join() !== s.playTime.join()) s.playTime = time;
    if (money !== s.money) s.money = money;
    if (bp !== s.bp) s.bp = bp;
    const flags = [...$("trBadges").querySelectorAll("input")].reduce((f, c, i) => f | (c.checked ? 1 << i : 0), 0);
    if (flags !== s.badgeFlags) s.badgeFlags = flags;
    let k = 0;
    if (who && $("trOwn").checked) {
      for (const pk of S.party) if (s.changeOwner(pk, old)) k++;
      for (let b = 0; b < BOX_COUNT; b++) for (let i = 0; i < BOX_SLOTS; i++) {
        const pk = s.getBoxMon(b, i);
        if (s.changeOwner(pk, old)) { s.setBoxMon(b, i, pk); k++; }
      }
    }
    showTrainer(); refreshTrainer(); refreshCap(); refreshSlots(S.sel);
    if (k) onSlotSelect();
    mark("Trainer updated" + (k ? `, along with ${k} of your Pokémon.` : "."));
  }

  /* ---------------- wiring ---------------- */
  function showTab(name) {
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
    ["pk", "bag", "dex", "cur"].forEach((t) => ($("tab-" + t).hidden = t !== name));
    S.tab = name;
    if (name === "dex" && S.save) openDex();
  }
  const isROM = (f) => /\.nds$/i.test(f.name) || f.size > 8 * 1024 * 1024;
  async function handleFiles(files) {
    for (const f of files) {
      if (isROM(f)) await loadRomFile(f);
      else await openSaveFile(f);
    }
  }
  function wire() {
    $("ver").textContent = VERSION === "dev" ? "dev build" : "v" + VERSION;
    $("romInput").onchange = (e) => { if (e.target.files[0]) loadRomFile(e.target.files[0]); e.target.value = ""; };
    $("saveInput").onchange = (e) => { if (e.target.files[0]) openSaveFile(e.target.files[0]); e.target.value = ""; };
    $("btnOpen").onclick = () => $("saveInput").click();
    $("btnSave").onclick = downloadSave;
    $("romLink").onclick = (e) => { e.preventDefault(); $("romInput").click(); };
    const drop = $("drop");
    document.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) drop.classList.remove("over"); });
    document.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); handleFiles([...e.dataTransfer.files]); });
    $("capToggle").onchange = (e) => { BB2.store.set("levelcap", e.target.checked ? "1" : "0"); refreshCap(); refreshSlots(S.sel); };
    document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));

    // Pokémon tab
    $("source").onchange = (e) => setBox(+e.target.value);
    $("boxPrev").onclick = () => setBox(S.box - 1);
    $("boxNext").onclick = () => setBox(S.box + 1);
    document.querySelector(".pc").addEventListener("click", (e) => {
      const c = e.target.closest(".cell");
      if (!c || suppressClick || c.classList.contains("off")) return;
      const v = +c.dataset.v, i = +c.dataset.i;
      if (v !== S.view || i !== S.current) selectSlot(i, v); else markSel(i);
      $("pcFocus").focus({ preventScroll: true });
    });
    initDrag();
    $("pcFocus").onkeydown = (e) => {
      if (e.target.closest("select, button")) return;  // the box picker keeps its own keys
      const k = e.key, i = S.sel ?? 0;
      if (k.startsWith("Arrow")) {
        e.preventDefault();
        if (S.view === 0) {
          if (k === "ArrowLeft") selectSlot(Math.max(0, i - 1), 0);
          else if (k === "ArrowRight") selectSlot(Math.min(slotCount(0) - 1, i + 1), 0);
          else if (k === "ArrowDown") selectSlot(Math.min(i, 5), S.box);
        } else {
          const col = i % 6, row = Math.floor(i / 6);
          if (k === "ArrowLeft" && col > 0) selectSlot(i - 1);
          else if (k === "ArrowRight" && col < 5) selectSlot(i + 1);
          else if (k === "ArrowDown" && row < 4) selectSlot(i + 6);
          else if (k === "ArrowUp") { if (row > 0) selectSlot(i - 6); else selectSlot(Math.min(col, slotCount(0) - 1), 0); }
        }
      }
      else if (k === "PageUp") { e.preventDefault(); setBox(S.box - 1); }
      else if (k === "PageDown") { e.preventDefault(); setBox(S.box + 1); }
      else if (k === "Delete") { e.preventDefault(); clearSlot(); }
      else if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "c") { e.preventDefault(); copySlot(); }
      else if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "v") { e.preventDefault(); pasteSlot(); }
    };
    $("btnCopy").onclick = copySlot; $("btnPaste").onclick = pasteSlot; $("btnClear").onclick = clearSlot;
    $("btnImport").onclick = importDialog;
    $("btnApply").onclick = applyMon;
    $("btnMaxIV").onclick = () => { S.ivIn.forEach((x) => (x.value = 31)); updateHPLabel(); showStatsFromForm(); };
    $("btnClearEV").onclick = () => { S.evIn.forEach((x) => (x.value = 0)); showStatsFromForm(); };
    $("btnRefillPP").onclick = refillPP;
    $("btnMaxPPUps").onclick = maxPPUps;
    $("hpPreset").onchange = applyHPPreset;

    // Bag tab
    $("bagFilter").oninput = () => { S.bagSel = null; refreshBag(); };
    $("bagSortName").onclick = () => bagSort("name");
    $("bagSortQty").onclick = () => bagSort("qty");
    $("bagList").onclick = (e) => {
      const r = e.target.closest(".irow"); if (!r) return;
      $("bagList").querySelectorAll(".irow.sel").forEach((x) => x.classList.remove("sel"));
      r.classList.add("sel"); S.bagSel = +r.dataset.n; showBagItem();
    };
    $("bagList").ondblclick = (e) => { if (e.target.closest(".irow")) { $("bagQty").focus(); $("bagQty").select(); } };
    $("bagList").onkeydown = (e) => {
      const rows = [...$("bagList").querySelectorAll(".irow")];
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        let k = rows.findIndex((r) => +r.dataset.n === S.bagSel);
        k = BB2.clamp(k + (e.key === "ArrowDown" ? 1 : -1), 0, rows.length - 1);
        if (rows[k]) rows[k].click(), rows[k].scrollIntoView({ block: "nearest" });
      } else if (e.key === "Delete") { e.preventDefault(); bagRemove(); }
      else if (e.key === "Enter") { e.preventDefault(); $("bagQty").focus(); $("bagQty").select(); }
    };
    $("bagQty").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); bagUpdate(); } };
    $("bagMax").onclick = () => ($("bagQty").value = POCKETS[S.pocket][3]);
    $("bagUpdate").onclick = bagUpdate; $("bagRemove").onclick = bagRemove;
    $("btnAddItems").onclick = openAddItems;

    // Add Items
    $("addSearch").oninput = renderAdd; $("addPocket").onchange = renderAdd; $("addSort").onchange = renderAdd; $("addHide").onchange = renderAdd;
    $("addSearch").onkeydown = (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); const f = $("addList").querySelector(".irow"); if (f) { if (!AD.sel.size) f.click(); $("addList").focus(); } }
    };
    $("addList").onclick = addClick;
    $("addList").ondblclick = (e) => { if (e.target.closest(".irow")) addSelected(); };
    $("addList").onkeydown = (e) => {
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      const cur = AD.anchor !== null ? AD.order.indexOf(AD.anchor) : -1;
      const k = BB2.clamp(cur + (e.key === "ArrowDown" ? 1 : -1), 0, AD.order.length - 1), id = AD.order[k];
      const r = $("addList").querySelector(`.irow[data-id="${id}"]`);
      if (r) { addClick({ target: r, shiftKey: e.shiftKey, ctrlKey: false, metaKey: false }); r.scrollIntoView({ block: "nearest" }); }
    };
    $("dlgAdd").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.tagName !== "BUTTON") { e.preventDefault(); addSelected(); }
    });
    $("addMax").onclick = () => ($("addQty").value = 999);
    $("addGo").onclick = addSelected;
    $("addClose").onclick = closeAddItems;
    $("dlgAdd").addEventListener("close", afterAddClosed);

    wireDex();

    // Trainer
    $("btnCur").onclick = applyTrainer;
    document.querySelectorAll("[data-max]").forEach((b) => (b.onclick = () => ($(b.dataset.max).value = b.dataset.max === "money" ? MONEY_MAX : BP_MAX)));

    // global shortcuts
    document.addEventListener("keydown", (e) => {
      if (!S.save || document.querySelector("dialog[open]")) return;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
      if (mod && k === "s") { e.preventDefault(); downloadSave(); }
      else if (mod && k === "enter" && S.tab === "pk") { e.preventDefault(); applyMon(); }
      else if (mod && k === "enter" && S.tab === "cur") { e.preventDefault(); applyTrainer(); }
      else if (mod && k === "i") { e.preventDefault(); showTab("pk"); importDialog(); }
      else if (e.key === "Insert" && S.tab === "bag") { e.preventDefault(); openAddItems(); }
    });
    window.addEventListener("beforeunload", (e) => { if (S.modified) { e.preventDefault(); e.returnValue = ""; } });
  }

  async function start() {
    wire();
    showTab("pk");
    $("saveCard").classList.add("disabled");
    status("Checking for a stored ROM…");
    if (!(await loadCachedRom())) {
      $("romState").textContent = S.romOutdated
        ? "The editor was updated and needs to read your ROM once more (for move learnsets). Choose your .nds file again."
        : "No ROM yet. Choose your Boundless Black 2 .nds file (or drop it on the page).";
      status("Choose your ROM to begin.");
    }
  }
  BB2.app = { S, buildFromSet, bagGive, openSaveFile, loadRomFile, useBundle, applyMon, selectSlot, setView, setBox, moveMon, dropMon, downloadSave, refreshSlots, refreshBag };
  start();
})();
