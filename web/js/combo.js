"use strict";
/* Searchable dropdown over [{id, label}] entries. Typing filters; Enter/click picks; Esc closes. */
(function () {
  const MAX_ROWS = 120;

  class Combo {
    /** opts: {icon: id => dataURL|null, showId: bool, onChange: id => void, placeholder} */
    constructor(host, entries, opts = {}) {
      this.entries = entries;
      this.opts = opts;
      this.byLabel = new Map();
      for (const e of entries) { const k = e.label.toLowerCase(); if (!this.byLabel.has(k)) this.byLabel.set(k, e); }
      this.byId = new Map(entries.map((e) => [e.id, e]));
      this.sel = null;
      const el = (this.el = document.createElement("div"));
      el.className = "combo" + (opts.icon ? " has-icon" : "");
      this.input = Object.assign(document.createElement("input"), { autocomplete: "off", spellcheck: false, placeholder: opts.placeholder || "" });
      el.appendChild(this.input);
      if (opts.icon) { this.img = document.createElement("img"); this.img.alt = ""; el.appendChild(this.img); }
      this.list = document.createElement("ul");
      this.list.hidden = true;
      el.appendChild(this.list);
      host.replaceChildren(el);
      this.input.addEventListener("focus", () => { this.input.select(); this.open(""); this.justFocused = true; });
      this.input.addEventListener("mouseup", (e) => {
        // the mouse-up of the click that focused the box would drop the selection: keep it,
        // so typing replaces the old value
        if (this.justFocused) { e.preventDefault(); this.input.select(); }
        else if (this.list.hidden) this.open("");
        this.justFocused = false;
      });
      this.input.addEventListener("keydown", () => (this.justFocused = false));
      this.input.addEventListener("input", () => this.open(this.input.value));
      this.input.addEventListener("keydown", (e) => this._key(e));
      this.input.addEventListener("blur", () => setTimeout(() => this._commitText(), 120));
      this.list.addEventListener("mousedown", (e) => {
        const li = e.target.closest("li[data-id]");
        if (li) { e.preventDefault(); this.pick(+li.dataset.id); this.input.blur(); }
      });
    }
    open(text) {
      const t = text.trim().toLowerCase();
      let rows = t ? this.entries.filter((e) => e.label.toLowerCase().includes(t) || String(e.id) === t) : this.entries;
      // exact and prefix matches first when searching (stable sort keeps list order otherwise)
      if (t) rows = rows.map((e, i) => [rank(e.label, t), i, e]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map((r) => r[2]);
      const pref = this.pref;
      let nTop = 0;
      if (pref && pref.size) {  // this Pokémon's normal entries first
        const top = rows.filter((e) => pref.has(e.id) && e.id !== 0);
        nTop = top.length;
        rows = top.concat(rows.filter((e) => !(pref.has(e.id) && e.id !== 0)));
      }
      const total = rows.length;
      rows = rows.slice(0, Math.max(MAX_ROWS, nTop + 40));
      const lis = rows.map((e, k) => {
        const li = document.createElement("li");
        li.dataset.id = e.id;
        if (this.opts.icon) { const im = document.createElement("img"); im.alt = ""; const u = this.opts.icon(e.id); if (u) im.src = u; li.appendChild(im); }
        if (k < nTop) { li.classList.add("legal"); li.appendChild(document.createTextNode("✓ ")); }
        li.appendChild(document.createTextNode(e.label));
        if (k < nTop) { const s = document.createElement("small"); s.textContent = pref.get(e.id); li.appendChild(s); }
        else if (this.opts.showId) { const s = document.createElement("small"); s.textContent = "#" + e.id; li.appendChild(s); }
        if (this.sel && e.id === this.sel.id) li.classList.add("act");
        return li;
      });
      if (nTop && nTop < rows.length) {
        const div = document.createElement("li");
        div.className = "divider"; div.textContent = "All others";
        lis.splice(nTop, 0, div);
      }
      this.list.replaceChildren(...lis);
      if (nTop && this.sel && !pref.has(this.sel.id)) this.list.scrollTop = 0;
      if (total > rows.length) {
        const li = document.createElement("li"); li.className = "more";
        li.textContent = `${total - rows.length} more… keep typing to narrow it down`;
        this.list.appendChild(li);
      }
      this.active = this.list.querySelector("li.act") || null;
      this.list.hidden = false;
      if (this.active && (!nTop || pref.has(this.sel.id))) this.active.scrollIntoView({ block: "nearest" });
    }
    /** notes: Map id -> 'TM26' / 'Lv 12' / ... for the entries normal for this Pokémon (or null). */
    setPreferred(notes) { this.pref = notes; }
    close() { this.list.hidden = true; }
    _key(e) {
      const items = [...this.list.querySelectorAll("li[data-id]")];
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (this.list.hidden) this.open(this.input.value);
        let i = items.indexOf(this.active);
        i = e.key === "ArrowDown" ? Math.min(items.length - 1, i + 1) : Math.max(0, i - 1);
        items.forEach((li) => li.classList.remove("act"));
        this.active = items[i];
        if (this.active) { this.active.classList.add("act"); this.active.scrollIntoView({ block: "nearest" }); }
      } else if (e.key === "Enter") {
        if (!this.list.hidden && (this.active || items.length)) {
          e.preventDefault(); e.stopPropagation();
          this.pick(+(this.active || items[0]).dataset.id);
          this.close();
        }
      } else if (e.key === "Escape") {
        if (!this.list.hidden) { e.stopPropagation(); e.preventDefault(); this.close(); this._commitText(); }
      } else if (e.key === "Tab") this.close();
    }
    _commitText() {
      this.close();
      const t = this.input.value.trim().toLowerCase();
      if (this.sel && t === this.sel.label.toLowerCase()) { this._show(); return; }
      const e = this.byLabel.get(t);
      if (e) this.pick(e.id);
      else if (!t && this.byId.has(0)) this.pick(0);
      else this.el.classList.toggle("bad", !!t);
    }
    pick(id, silent) {
      const e = this.byId.get(id) || { id, label: this.opts.unknown ? this.opts.unknown(id) : "#" + id };
      const changed = !this.sel || this.sel.id !== id;
      this.sel = e;
      this._show();
      if (changed && !silent && this.opts.onChange) this.opts.onChange(id);
    }
    _show() {
      this.input.value = this.sel ? this.sel.label : "";
      this.el.classList.remove("bad");
      if (this.img) { const u = this.sel && this.opts.icon(this.sel.id); if (u) this.img.src = u; else this.img.removeAttribute("src"); }
    }
    set(id) { this.pick(id, true); }
    /** Selected id; throws if the text doesn't name an entry. */
    get() {
      const t = this.input.value.trim().toLowerCase();
      if (this.sel && t === this.sel.label.toLowerCase()) return this.sel.id;
      const e = this.byLabel.get(t);
      if (e) return e.id;
      throw new Error(`${this.opts.name || "Entry"}: "${this.input.value}" isn't in the list.`);
    }
    tryGet(d = null) { try { return this.get(); } catch (e) { return d; } }
  }
  const rank = (label, t) => { const l = label.toLowerCase(); return l === t ? 0 : l.startsWith(t) ? 1 : 2; };

  BB2.Combo = Combo;
})();
