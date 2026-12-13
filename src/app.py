"""BB2 Editor - a save editor for the Pokemon Black 2 rom hack Boundless Black 2."""
import base64
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# Folder the user sees: next to the .exe when packaged, else next to app.py
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else HERE
CONFIG = os.path.join(APP_DIR, "bb2editor.ini")


def load_config():
    cfg = {}
    try:
        with open(CONFIG, encoding="utf-8") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip("\n").split("=", 1)
                    cfg[k.strip()] = v.strip()
    except OSError:
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG, "w", encoding="utf-8") as f:
            for k, v in cfg.items():
                f.write("%s=%s\n" % (k, v))
    except OSError:
        pass  # read-only location: just don't remember

from gamedata import GameData, exp_for_level, level_for_exp  # noqa: E402
from pk5 import PK5, STAT_NAMES  # noqa: E402
import smogon  # noqa: E402
import updater  # noqa: E402
from save5 import BB2Save, SaveError, POCKETS, BOX_COUNT, BOX_SLOTS, MONEY_MAX, BP_MAX, NAME_MAX  # noqa: E402
from save5 import UNSEEN, SEEN, CAUGHT  # noqa: E402
from natdex import NATIONAL  # noqa: E402

ID_RE = re.compile(r"\((\d+)\)\s*$")
STAT_LABELS = ["HP", "Atk", "Def", "SpA", "SpD", "Spe"]  # display order
STAT_DISPLAY_TO_STORE = [0, 1, 2, 4, 5, 3]                # display index -> PK5 stat index
GENDER_CHOICES = ["Male ♂", "Female ♀", "Genderless"]

# Boundless Black 2 level caps by gym badge count (pokemonboundlessblack2.com level-cap guide).
# (cap, the battle that raises it). No cap after the Champion.
LEVEL_CAPS = [(15, "Cheren"), (21, "Roxie"), (28, "Burgh"), (34, "Elesa"), (38, "Clay"),
              (45, "Skyla"), (53, "Drayden"), (58, "Marlon"), (74, "Iris")]

REGIONS = [("Kanto", 1, 151), ("Johto", 152, 251), ("Hoenn", 252, 386), ("Sinnoh", 387, 493), ("Unova", 494, 649),
           ("Kalos", 650, 721), ("Alola", 722, 809), ("Galar & Hisui", 810, 905), ("Paldea", 906, 1025)]
DEX_FILTERS = ["All Pokémon", "Caught", "Seen, not caught", "Not seen", "Not caught"]
DEX_STATES = {UNSEEN: "Not seen", SEEN: "Seen", CAUGHT: "Caught"}
BADGES = [("Basic", "Cheren"), ("Toxic", "Roxie"), ("Insect", "Burgh"), ("Bolt", "Elesa"),
          ("Quake", "Clay"), ("Jet", "Skyla"), ("Legend", "Drayden"), ("Wave", "Marlon")]

HP_TYPES = ["Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel",
            "Fire", "Water", "Grass", "Electric", "Psychic", "Ice", "Dragon", "Dark"]


def hidden_power(ivs):
    """ivs in PK5 store order (HP, Atk, Def, Spe, SpA, SpD) -> (type index, base power)."""
    t = sum((iv & 1) << i for i, iv in enumerate(ivs))
    p = sum(((iv >> 1) & 1) << i for i, iv in enumerate(ivs))
    return t * 15 // 63, p * 40 // 63 + 30


def best_hp_spreads():
    """For each Hidden Power type, the 30/31 IV spread (store order) with the most 31s.
    Hidden Power is special in Gen 5, so ties keep 31s on SpA, then Spe, HP, SpD, Def, Atk."""
    priority = [4, 3, 0, 5, 2, 1]  # store indexes, most important first
    best = {}
    for mask in range(64):
        ivs = [31 if mask >> i & 1 else 30 for i in range(6)]
        t, _ = hidden_power(ivs)
        key = (sum(ivs), [ivs[i] for i in priority])
        if t not in best or key > best[t][0]:
            best[t] = (key, ivs)
    return {t: v[1] for t, v in best.items()}


HP_SPREADS = best_hp_spreads()


def labelled(name, i):
    return "%s (%d)" % (name, i)


def natural_key(s):
    """Sort key so 'TM9' < 'TM10' and case doesn't matter."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s.lower())]


LEGAL_MARK = "✓ "
DIVIDER = "─────────── all others ───────────"


class SearchCombo(ttk.Combobox):
    """Combobox over 'Name (id)' entries. Typing filters the dropdown list.
    set_preferred() puts the entries that are normal for this Pokemon at the top, highlighted."""

    def __init__(self, master, entries, width=24):
        super().__init__(master, width=width, postcommand=self._color_rows)
        self.base = entries
        self.all = entries
        self.lookup = {}
        for e in entries:
            name = ID_RE.sub("", e).strip().lower()
            self.lookup.setdefault(name, e)
        self["values"] = entries
        self.bind("<KeyRelease>", self._filter)
        self.bind("<<ComboboxSelected>>", self._on_pick, add="+")

    def set_preferred(self, notes):
        """notes: {id: 'TM26' / 'Lv 12' / ...}. Those entries go first, marked and coloured."""
        top = []
        rest = []
        for e in self.base:
            m = ID_RE.search(e)
            i = int(m.group(1)) if m else None
            if i in notes and i != 0:
                name = ID_RE.sub("", e).strip()
                top.append("%s%s · %s (%d)" % (LEGAL_MARK, name, notes[i], i))
            else:
                rest.append(e)
        self.all = top + ([DIVIDER] if top else []) + rest
        self["values"] = self.all

    def _color_rows(self):
        self.after(1, self._paint)  # Tk refills the list after postcommand, so paint just after

    def _paint(self):
        try:
            lb = "%s.f.l" % self.tk.call("ttk::combobox::PopdownWindow", self)
            for k, v in enumerate(self.tk.splitlist(self.tk.call(lb, "get", 0, "end"))):
                if v.startswith(LEGAL_MARK):
                    self.tk.call(lb, "itemconfigure", k, "-background", "#dff3e3", "-foreground", "#0b5d1e")
                elif v == DIVIDER:
                    self.tk.call(lb, "itemconfigure", k, "-foreground", "#888888")
            if self.all and self.all[0].startswith(LEGAL_MARK) and not self.get().startswith(LEGAL_MARK):
                m = ID_RE.search(self.get())
                cur = int(m.group(1)) if m else None
                if not any(e.startswith(LEGAL_MARK) and e.endswith("(%s)" % cur) for e in self.all):
                    # the current value isn't a normal one: open at the top so those show first
                    self.tk.call(lb, "yview", 0)
        except tk.TclError:
            pass

    def _on_pick(self, event=None):
        text = self.get()
        if text == DIVIDER:
            self.set("")
        elif text.startswith(LEGAL_MARK):  # show the plain 'Name (id)' once picked
            m = ID_RE.search(text)
            if m:
                name = text[len(LEGAL_MARK):].split(" · ")[0]
                self.set(labelled(name, int(m.group(1))))

    def _filter(self, event):
        if event.keysym in ("Up", "Down", "Return", "Tab", "Escape"):
            return
        text = self.get().strip().lower()
        self["values"] = [e for e in self.all if text in e.lower() and e != DIVIDER] if text else self.all

    def get_id(self):
        text = self.get().strip()
        m = ID_RE.search(text)
        if m:
            return int(m.group(1))
        e = self.lookup.get(text.lower())
        if e:
            return int(ID_RE.search(e).group(1))
        raise ValueError("Unknown entry: %r" % text)

    def set_id(self, i, name):
        self.set(labelled(name, i))
        self["values"] = self.all


class PCView(ttk.Frame):
    """The party row and one 6 x 5 box, drawn like the in-game PC. Click selects; drag moves
    (drop on a Pokemon to swap; hold over < > to change box)."""
    CELL, GAP, PAD = 44, 4, 6
    BG_PARTY, BG_BOX, CELL_BG, CELL_EMPTY = "#e9eef4", "#bcd6ee", "#f3f7fb", "#dde8f3"
    SEL, HOVER, EDGE = "#1f6fb2", "#e0a020", "#9fb4c8"

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        w = self.PAD * 2 + 6 * self.CELL + 5 * self.GAP
        ttk.Label(self, text="Party", foreground="#1f4f7a").pack(anchor="w")
        self.party_c = tk.Canvas(self, width=w, height=self.PAD * 2 + self.CELL, bg=self.BG_PARTY,
                                 highlightthickness=1, highlightbackground=self.EDGE, takefocus=1)
        self.party_c.pack(pady=(2, 6))
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.prev_btn = ttk.Button(bar, text="‹", width=3, command=lambda: app.set_box(app.box - 1))
        self.prev_btn.pack(side="left")
        self.box_combo = ttk.Combobox(bar, state="readonly")
        self.box_combo.pack(side="left", fill="x", expand=True, padx=4)
        self.box_combo.bind("<<ComboboxSelected>>", lambda e: app.set_box(self.box_combo.current() + 1))
        self.next_btn = ttk.Button(bar, text="›", width=3, command=lambda: app.set_box(app.box + 1))
        self.next_btn.pack(side="left")
        self.box_c = tk.Canvas(self, width=w, height=self.PAD * 2 + 5 * self.CELL + 4 * self.GAP, bg=self.BG_BOX,
                               highlightthickness=1, highlightbackground=self.EDGE, takefocus=1)
        self.box_c.pack(pady=(6, 4))
        self.info = ttk.Label(self, text="", foreground="#333")
        self.info.pack(anchor="w")
        self._drag = None
        self._hover = None
        for c in (self.party_c, self.box_c):
            c.bind("<ButtonPress-1>", self._press)
            c.bind("<B1-Motion>", self._motion)
            c.bind("<ButtonRelease-1>", self._release)

    # ---- geometry ----
    def _xy(self, i):
        col, row = i % 6, i // 6
        x = self.PAD + col * (self.CELL + self.GAP)
        y = self.PAD + row * (self.CELL + self.GAP)
        return x, y

    def _cell_at(self, canvas, x, y):
        col = (x - self.PAD) // (self.CELL + self.GAP)
        row = (y - self.PAD) // (self.CELL + self.GAP)
        if not (0 <= col < 6):
            return None
        rows = 1 if canvas is self.party_c else 5
        if not (0 <= row < rows):
            return None
        i = int(row * 6 + col)
        if canvas is self.party_c and i >= self.app.slot_count(0):
            return None
        return i

    def _loc_at_root(self, xr, yr):
        """(view, index) under screen point, or ('prev'|'next', None), or None."""
        w = self.winfo_containing(xr, yr)
        if w is self.prev_btn:
            return ("prev", None)
        if w is self.next_btn:
            return ("next", None)
        if w in (self.party_c, self.box_c):
            i = self._cell_at(w, xr - w.winfo_rootx(), yr - w.winfo_rooty())
            if i is not None:
                return (0 if w is self.party_c else self.app.box, i)
        return None

    # ---- drawing ----
    def draw(self):
        app = self.app
        self.box_combo.current(app.box - 1)
        for canvas, v, n in ((self.party_c, 0, 6), (self.box_c, app.box, BOX_SLOTS)):
            canvas.delete("all")
            for i in range(n):
                x, y = self._xy(i)
                off = v == 0 and i >= app.slot_count(0)
                pk = None if off else app.mon_at(v, i)
                sel = app.view == v and app.sel == i
                hov = self._hover == (v, i)
                fill = self.CELL_BG if pk else self.CELL_EMPTY
                outline = self.HOVER if hov else self.SEL if sel else self.EDGE
                canvas.create_rectangle(x, y, x + self.CELL, y + self.CELL, fill=fill, outline=outline,
                                        width=3 if (sel or hov) else 1, stipple="gray50" if off else "")
                if not pk:
                    continue
                if pk.is_egg:
                    canvas.create_text(x + self.CELL / 2, y + self.CELL / 2 - 3, text="Egg", fill="#667")
                else:
                    canvas.create_image(x + self.CELL / 2, y + self.CELL / 2 - 3, image=app.icon_for(pk))
                lv = app.level_of(pk)
                canvas.create_text(x + self.CELL - 3, y + self.CELL - 2, text=str(lv), anchor="se",
                                   font=("Segoe UI", 7), fill="#334")
                if pk.is_shiny:
                    canvas.create_text(x + 3, y + 1, text="★", anchor="nw", font=("Segoe UI", 8), fill="#d49a00")
                cap = app.level_cap()
                if cap and lv > cap:
                    canvas.create_text(x + self.CELL - 3, y + 1, text="▲", anchor="ne", font=("Segoe UI", 7),
                                       fill="#c77700")
        self.show_info()

    def show_info(self):
        app = self.app
        if app.sel is None:
            self.info.config(text="")
            return
        pk = app.mon_at(app.view, app.sel)
        where = "Party %d" % (app.sel + 1) if app.view == 0 else "Box %d · slot %d" % (app.view, app.sel + 1)
        self.info.config(text=where + " · " + (app.describe(pk).strip() if pk else "empty"))

    # ---- mouse ----
    def _press(self, e):
        e.widget.focus_set()
        i = self._cell_at(e.widget, e.x, e.y)
        if i is None:
            self._drag = None
            return
        v = 0 if e.widget is self.party_c else self.app.box
        self._drag = {"v": v, "i": i, "x": e.x_root, "y": e.y_root, "ghost": None, "flip": None, "dir": 0}

    def _motion(self, e):
        d = self._drag
        if not d:
            return
        if d["ghost"] is None:
            if abs(e.x_root - d["x"]) + abs(e.y_root - d["y"]) < 6 or self.app.mon_at(d["v"], d["i"]) is None:
                return
            pk = self.app.mon_at(d["v"], d["i"])
            g = tk.Toplevel(self)
            g.overrideredirect(True)
            g.attributes("-topmost", True)
            if pk.is_egg:
                tk.Label(g, text="Egg", bg="#ffffff").pack()
            else:
                tk.Label(g, image=self.app.icon_for(pk), bg="#ffffff", bd=1, relief="solid").pack()
            d["ghost"] = g
        d["ghost"].geometry("+%d+%d" % (e.x_root + 10, e.y_root + 10))
        loc = self._loc_at_root(e.x_root, e.y_root)
        hover = loc if loc and loc[1] is not None else None
        if hover != self._hover:
            self._hover = hover
            self.draw()
        direction = -1 if loc and loc[0] == "prev" else 1 if loc and loc[0] == "next" else 0
        if direction != d["dir"]:
            d["dir"] = direction
            if d["flip"]:
                self.after_cancel(d["flip"])
                d["flip"] = None
            if direction:
                self._schedule_flip()

    def _schedule_flip(self):
        def flip():
            d = self._drag
            if not d or not d["dir"]:
                return
            self.app.set_box(self.app.box + d["dir"], keep_selection=False)
            d["flip"] = self.after(650, flip)
        self._drag["flip"] = self.after(650, flip)

    def _release(self, e):
        d, self._drag = self._drag, None
        self._hover = None
        if not d:
            return
        if d["flip"]:
            self.after_cancel(d["flip"])
        if d["ghost"] is None:  # a click
            self.app.select_slot(d["i"], d["v"])
            return
        d["ghost"].destroy()
        loc = self._loc_at_root(e.x_root, e.y_root)
        if loc and loc[1] is not None:
            self.app.drop_mon(d["v"], d["i"], loc[0], loc[1])
        else:
            self.draw()


class AddItemsDialog(tk.Toplevel):
    """Pick items from the whole item list (icons, search, pocket filter, sorting) and add them to the bag."""
    SORTS = ("A–Z", "Z–A", "Item number", "Pocket, then A–Z")

    def __init__(self, app):
        super().__init__(app)
        self.app, gd = app, app.gd
        self.title("Add items to the bag")
        self.transient(app)
        self.geometry("760x620+%d+%d" % (app.winfo_rootx() + 80, app.winfo_rooty() + 60))
        self.minsize(640, 460)
        self.items = [(i, gd.item_label(i)) for i, n in enumerate(gd.items)
                      if i > 0 and n and n != "???"]
        self.last_pocket = None

        bar = ttk.Frame(self, padding=(8, 8, 8, 0))
        bar.pack(fill="x")
        ttk.Label(bar, text="Search").pack(side="left")
        self.v_search = tk.StringVar()
        search = ttk.Entry(bar, textvariable=self.v_search, width=24)
        search.pack(side="left", padx=(4, 12))
        ttk.Label(bar, text="Pocket").pack(side="left")
        self.w_pocket = ttk.Combobox(bar, state="readonly", width=14,
                                     values=["All pockets"] + [p[0] for p in POCKETS])
        self.w_pocket.current(app.pocket.current() + 1)
        self.w_pocket.pack(side="left", padx=(4, 12))
        ttk.Label(bar, text="Sort").pack(side="left")
        self.w_sort = ttk.Combobox(bar, state="readonly", width=15, values=self.SORTS)
        self.w_sort.current(0)
        self.w_sort.pack(side="left", padx=4)
        self.v_hide_owned = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Hide items I have", variable=self.v_hide_owned,
                        command=self.refresh).pack(side="left", padx=(12, 0))

        mid = ttk.Frame(self, padding=8)
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("pocket", "have"), show="tree headings",
                                 style="Bag.Treeview", selectmode="extended")
        self.tree.heading("#0", text="Item", command=lambda: self._sort_by("A–Z"))
        self.tree.heading("pocket", text="Pocket", command=lambda: self._sort_by("Pocket, then A–Z"))
        self.tree.heading("have", text="In bag")
        self.tree.column("#0", width=400)
        self.tree.column("pocket", width=120)
        self.tree.column("have", width=70, anchor="e")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

        bottom = ttk.Frame(self, padding=(8, 0, 8, 8))
        bottom.pack(fill="x")
        self.icon_lbl = ttk.Label(bottom, image=app.blank_icon)
        self.icon_lbl.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 8))
        self.name_lbl = ttk.Label(bottom, text="Pick one or more items (Ctrl/Shift-click to pick several)",
                                  font=("Segoe UI", 10, "bold"))
        self.name_lbl.grid(row=0, column=1, columnspan=5, sticky="w")
        self.desc_lbl = ttk.Label(bottom, text="", foreground="#666", wraplength=700, justify="left")
        self.desc_lbl.grid(row=1, column=1, columnspan=5, sticky="w")
        ttk.Label(bottom, text="Quantity to add").grid(row=2, column=1, sticky="w", pady=(10, 0))
        self.w_qty = ttk.Spinbox(bottom, from_=1, to=999, width=7)
        self.w_qty.set(1)
        self.w_qty.grid(row=2, column=2, sticky="w", padx=4, pady=(10, 0))
        ttk.Button(bottom, text="Max", width=5, command=lambda: self.w_qty.set(999)).grid(
            row=2, column=3, sticky="w", pady=(10, 0))
        self.add_btn = ttk.Button(bottom, text="Add to bag  (Enter)", command=self.add_selected)
        self.add_btn.grid(row=2, column=4, sticky="e", padx=(24, 4), pady=(10, 0))
        ttk.Button(bottom, text="Close  (Esc)", command=self.close).grid(row=2, column=5, sticky="e", pady=(10, 0))
        bottom.columnconfigure(4, weight=1)
        self.status = ttk.Label(bottom, text="", foreground="#1a7f37")
        self.status.grid(row=3, column=1, columnspan=5, sticky="w", pady=(6, 0))

        self.v_search.trace_add("write", lambda *a: self.refresh())
        self.w_pocket.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.w_sort.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_info())
        self.tree.bind("<Double-1>", lambda e: self.add_selected())
        self.bind("<Return>", lambda e: self.add_selected())
        self.bind("<Escape>", lambda e: self.close())
        search.bind("<Down>", lambda e: self._focus_list())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        search.focus_set()
        self.grab_set()

    def _sort_by(self, how):
        self.w_sort.set(how)
        self.refresh()

    def _focus_list(self):
        kids = self.tree.get_children()
        if kids:
            self.tree.focus_set()
            if not self.tree.selection():
                self.tree.selection_set(kids[0])
            self.tree.focus(self.tree.selection()[0])

    def refresh(self):
        app = self.app
        keep = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        text = self.v_search.get().strip().lower()
        pk = self.w_pocket.current() - 1  # -1 = all
        hide = self.v_hide_owned.get()
        have = {}
        for p in range(len(POCKETS)):
            for i, q in app.save.get_pocket(p):
                have[i] = have.get(i, 0) + q
        rows = [(i, lbl) for i, lbl in self.items
                if (not text or text in lbl.lower() or text == str(i))
                and (pk < 0 or app.pocket_of(i) == pk)
                and not (hide and have.get(i))]
        how = self.w_sort.get()
        if how == "Item number":
            rows.sort()
        elif how == "Pocket, then A–Z":
            rows.sort(key=lambda r: (app.pocket_of(r[0]), natural_key(r[1])))
        else:
            rows.sort(key=lambda r: natural_key(r[1]), reverse=(how == "Z–A"))
        for i, lbl in rows:
            self.tree.insert("", "end", iid=str(i), text="  " + lbl, image=app.item_icon(i),
                             values=(POCKETS[app.pocket_of(i)][0], have.get(i, "") or ""))
        sel = [k for k in keep if self.tree.exists(k)]
        if sel:
            self.tree.selection_set(sel)
            self.tree.see(sel[0])
        self.show_info()

    def selected(self):
        return [int(k) for k in self.tree.selection()]

    def show_info(self):
        sel = self.selected()
        app = self.app
        if not sel:
            self.icon_lbl.config(image=app.blank_icon)
            self.name_lbl.config(text="Pick one or more items (Ctrl/Shift-click to pick several)")
            self.desc_lbl.config(text="")
        elif len(sel) == 1:
            i = sel[0]
            self.icon_lbl.config(image=app.item_icon(i))
            self.name_lbl.config(text="%s   ·   %s pocket" % (app.gd.item_label(i), POCKETS[app.pocket_of(i)][0]))
            self.desc_lbl.config(text=app.item_desc_text(i))
        else:
            self.icon_lbl.config(image=app.item_icon(sel[0]))
            self.name_lbl.config(text="%d items selected" % len(sel))
            self.desc_lbl.config(text=", ".join(app.gd.item_label(i) for i in sel[:12]) + (" …" if len(sel) > 12 else ""))

    def add_selected(self):
        sel = self.selected()
        if not sel:
            return
        try:
            qty = int(self.w_qty.get())
            if not 1 <= qty <= 999:
                raise ValueError
        except ValueError:
            messagebox.showerror("Add items", "Quantity must be a number from 1 to 999.", parent=self)
            return
        done, errors = [], []
        for i in sel:
            try:
                p, new = self.app.bag_give(i, qty)
            except ValueError as e:
                errors.append(str(e))
                continue
            self.last_pocket = (p, i)
            done.append("%s ×%d" % (self.app.gd.item_label(i), new))
        if done:
            self.app.mark("Added %d item%s to the bag." % (len(done), "" if len(done) == 1 else "s"))
            self.status.config(text="In bag now: " + ", ".join(done[:6]) + (" …" if len(done) > 6 else ""))
            self.refresh()
        if errors:
            messagebox.showerror("Add items", "\n".join(sorted(set(errors))), parent=self)

    def close(self):
        app = self.app
        self.grab_release()
        self.destroy()
        if self.last_pocket:  # show where the last item went
            p, item = self.last_pocket
            app.pocket.current(p)
            app.v_bag_filter.set("")
            app.refresh_bag()
            for n, (i, q) in enumerate(app.save.get_pocket(p)):
                if i == item:
                    app.bag_tree.selection_set(str(n))
                    app.bag_tree.see(str(n))
                    break
        else:
            app.refresh_bag()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        updater.cleanup_old()
        self.title("BB2 Editor v%s - Boundless Black 2 save editor" % updater.APP_VERSION)
        base = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets"))
        try:
            self.iconbitmap(default=os.path.join(base, "BB2Editor.ico"))
        except tk.TclError:
            pass
        self.geometry("1280x760")
        self.minsize(950, 620)
        self.save = None
        self.party = []
        self.clipboard = None
        self.current = None  # ("party", i) or ("box", box, slot)
        self.modified = False
        self.backed_up = False

        self.cfg = load_config()
        rom = self.cfg.get("rom")
        if not (rom and os.path.isfile(rom)):
            rom = GameData.find_rom(APP_DIR)
        self.withdraw()
        while True:
            if not rom:
                messagebox.showinfo("BB2 Editor", "Pick your Boundless Black 2 ROM (.nds) so names can be loaded.\n"
                                                  "The editor will remember it.")
                rom = filedialog.askopenfilename(title="Boundless Black 2 ROM", filetypes=[("NDS ROM", "*.nds")])
                if not rom:
                    self.destroy()
                    return
            try:
                self.gd = GameData(rom)
                break
            except Exception as e:
                messagebox.showerror("Can't read ROM", "%s\n\n%s" % (rom, e))
                rom = None
        self.cfg["rom"] = rom
        save_config(self.cfg)
        self.deiconify()
        self.status = tk.StringVar(value="")
        self._build_lists()
        self._build_ui()
        self.status.set("ROM loaded: %d species, %d moves, %d abilities, %d items. Open a save to begin."
                        % (len(self.gd.species), len(self.gd.moves), len(self.gd.abilities), len(self.gd.items)))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        geo = self.cfg.get("window")
        if geo and re.match(r"^\d+x\d+[+-]-?\d+[+-]-?\d+$", geo):
            self.geometry(geo)
        self._bind_shortcuts()

        last = self.cfg.get("last_save")
        if last and os.path.isfile(last):
            self.open_save(last)
        else:
            for d in (APP_DIR, os.path.dirname(APP_DIR)):
                default = os.path.join(d, "DeSmuME X432R", "Battery", "Boundless Black 2.dsv")
                if os.path.exists(default):
                    self.open_save(default)
                    break

        if self.cfg.get("auto_update", "1") == "1":
            self.after(1500, lambda: self.check_updates(manual=False))

    # ---------------- updates ----------------
    def _run_bg(self, work, done):
        """Run work() in a thread and call done(result, error) on the Tk thread."""
        box = {}

        def runner():
            try:
                box["result"] = work()
            except Exception as e:  # reported via done()
                box["error"] = e

        t = threading.Thread(target=runner, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                self.after(150, poll)
            else:
                done(box.get("result"), box.get("error"))
        self.after(150, poll)

    def check_updates(self, manual=True):
        if manual:
            self.status.set("Checking GitHub for updates...")

        def done(latest, err):
            if err:
                if manual:
                    messagebox.showerror("Update check", "Couldn't reach GitHub:\n%s" % err)
                    self.status.set("Update check failed.")
                return
            if not updater.is_newer(latest):
                if manual:
                    self.status.set("You're on the latest version (v%s)." % updater.APP_VERSION)
                    messagebox.showinfo("Update check", "You're on the latest version (v%s)." % updater.APP_VERSION)
                return
            self.offer_update(latest)
        self._run_bg(updater.check_latest, done)

    def offer_update(self, latest):
        notes = latest["notes"].strip()
        if len(notes) > 700:
            notes = notes[:700] + "..."
        msg = "BB2 Editor %s is available (you have v%s).\n\n%s\n\n" % (latest["tag"], updater.APP_VERSION, notes)
        if not updater.is_frozen():
            if messagebox.askyesno("Update available", msg + "Open the download page?"):
                webbrowser.open(latest["page"])
            return
        if not messagebox.askyesno("Update available", msg + "Download and install it now? The editor will restart."):
            return
        if self.modified:
            ans = messagebox.askyesnocancel("Unsaved changes", "Save your changes before updating?")
            if ans is None:
                return
            if ans:
                self.do_save()
                if self.modified:
                    return
        self.status.set("Downloading %s..." % latest["tag"])

        def progress(frac):
            self.status_text_from_thread = "Downloading %s... %d%%" % (latest["tag"], frac * 100)

        def pump():
            txt = getattr(self, "status_text_from_thread", None)
            if txt:
                self.status.set(txt)
            if getattr(self, "_downloading", False):
                self.after(200, pump)

        def done(new_path, err):
            self._downloading = False
            if err:
                self.status.set("Update failed.")
                if messagebox.askyesno("Update failed", "%s\n\nOpen the download page instead?" % err):
                    webbrowser.open(latest["page"])
                return
            self.status.set("Updated to %s. Restarting..." % latest["tag"])
            try:
                updater.relaunch(new_path)
            except Exception as e:
                messagebox.showinfo("Updated", "Updated to %s. Please start BB2Editor.exe again.\n(%s)"
                                    % (latest["tag"], e))
            self.modified = False
            self.destroy()

        self._downloading = True
        pump()
        self._run_bg(lambda: updater.download_and_install(latest, progress), done)

    def toggle_auto_update(self):
        self.cfg["auto_update"] = "1" if self.v_auto_update.get() else "0"
        save_config(self.cfg)

    # ---------------- setup ----------------
    def _build_lists(self):
        gd = self.gd
        self.species_entries = [labelled(n, i) for i, n in enumerate(gd.species)
                                if n and i > 0 and (i < 650 or i >= 710)]  # dex order
        alpha = lambda pairs: [labelled(n, i) for i, n in sorted(pairs, key=lambda p: natural_key(p[1]))]
        self.move_entries = [labelled("(none)", 0)] + alpha(
            (i, n) for i, n in enumerate(gd.moves) if i > 0 and n and not n.startswith("---"))
        self.ability_entries = alpha((i, n) for i, n in enumerate(gd.abilities) if i > 0 and n and n != "--")
        self.item_entries = [labelled("(none)", 0)] + alpha(
            (i, gd.item_label(i)) for i, n in enumerate(gd.items) if i > 0 and n and n != "???")
        self.nature_entries = [labelled(n, i) for i, n in enumerate(gd.natures)]
        self.ball_entries = [labelled(n, i) for i, n in enumerate(gd.balls)]

    def _build_ui(self):
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Button(top, text="Open save...", command=self.ask_open).pack(side="left")
        ttk.Button(top, text="Save", command=self.do_save).pack(side="left", padx=4)
        ttk.Button(top, text="Save as...", command=self.do_save_as).pack(side="left")
        self.trainer_lbl = ttk.Label(top, text="")
        self.trainer_lbl.pack(side="left", padx=16)
        cap_row = ttk.Frame(self, padding=(6, 0, 6, 2))
        cap_row.pack(fill="x")
        self.v_level_cap = tk.BooleanVar(value=self.cfg.get("level_cap", "1") == "1")
        ttk.Checkbutton(cap_row, text="Enforce level cap", variable=self.v_level_cap,
                        command=self.toggle_level_cap).pack(side="left")
        self.cap_lbl = ttk.Label(cap_row, text="", foreground="#a05000")
        self.cap_lbl.pack(side="left", padx=10)
        ttk.Label(cap_row, text="Created by MRLN", foreground="#3a6ea5",
                  font=("Segoe UI", 9, "bold italic")).pack(side="right", padx=(0, 4))
        self.v_auto_update = tk.BooleanVar(value=self.cfg.get("auto_update", "1") == "1")
        ttk.Checkbutton(top, text="Check for updates at startup", variable=self.v_auto_update,
                        command=self.toggle_auto_update).pack(side="right")
        ttk.Button(top, text="Check for updates", command=self.check_updates).pack(side="right", padx=6)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6)
        self.pk_tab = ttk.Frame(nb, padding=6)
        self.bag_tab = ttk.Frame(nb, padding=6)
        nb.add(self.pk_tab, text="Pokémon")
        nb.add(self.bag_tab, text="Bag")
        self.cur_tab = ttk.Frame(nb, padding=16)
        self.dex_tab = ttk.Frame(nb, padding=6)
        nb.add(self.dex_tab, text="Pokédex")
        nb.add(self.cur_tab, text="Trainer")
        nb.bind("<<NotebookTabChanged>>", lambda e: self._load_dex_icons())
        self.nb = nb
        self._build_currency_tab()
        self._build_pk_tab()
        self._build_bag_tab()
        self._build_dex_tab()

        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w", padding=4).pack(fill="x", side="bottom")

    def _build_pk_tab(self):
        self._icon_photos = {}
        self._sprite_photo = None
        self.blank_icon = tk.PhotoImage(width=32, height=32)
        left = ttk.Frame(self.pk_tab)
        left.pack(side="left", fill="y")
        self.view, self.box, self.sel = 0, 1, None
        self.pc = PCView(left, self)
        self.pc.pack(fill="x")
        btns = ttk.Frame(left)
        btns.pack(fill="x")
        ttk.Button(btns, text="Copy", command=self.copy_slot).pack(side="left", expand=True, fill="x")
        ttk.Button(btns, text="Paste", command=self.paste_slot).pack(side="left", expand=True, fill="x")
        ttk.Button(btns, text="Clear", command=self.clear_slot).pack(side="left", expand=True, fill="x")
        ttk.Button(left, text="Import Smogon / Showdown set...  (Ctrl+I)", command=self.import_set_dialog).pack(
            fill="x", pady=(4, 0))
        ttk.Label(left, text="Drag a Pokémon to move it; drop it on another to swap.\n"
                             "Hold it over ‹ › to change box. Arrows move • PgUp/PgDn boxes\n"
                             "Ctrl+C / Ctrl+V copy-paste • Del clear • Ctrl+Enter apply • Ctrl+S save",
                  foreground="#666").pack(anchor="w", pady=(4, 0))

        f = ttk.Frame(self.pk_tab, padding=(12, 0))
        f.pack(side="left", fill="both", expand=True)
        self.form = f
        sprites = ttk.Frame(f)
        sprites.grid(row=0, column=5, rowspan=20, sticky="n", padx=(12, 0))
        box = ttk.Frame(sprites, width=200, height=200, relief="groove")
        box.pack()
        box.pack_propagate(False)
        self.sprite_lbl = ttk.Label(box, anchor="center")
        self.sprite_lbl.pack(fill="both", expand=True)
        self.mega_caption = ttk.Label(sprites, text="", foreground="#7a3db8")
        self.mega_caption.pack(pady=(6, 0))
        mbox = ttk.Frame(sprites, width=200, height=200)
        mbox.pack()
        mbox.pack_propagate(False)
        self.mega_lbl = ttk.Label(mbox, anchor="center")
        self.mega_lbl.pack(fill="both", expand=True)
        self._mega_photo = None
        self._shown_species = None
        self._editing_egg = False
        r = 0

        def row(label, widget, col=0):
            ttk.Label(f, text=label).grid(row=r, column=col, sticky="w", pady=2)
            widget.grid(row=r, column=col + 1, sticky="w", pady=2, padx=(4, 16))
            return widget

        self.w_species = row("Species", SearchCombo(f, self.species_entries))
        self.w_nick = row("Nickname", ttk.Entry(f, width=16), 2)
        r += 1
        lvbox = ttk.Frame(f)
        self.w_level = ttk.Spinbox(lvbox, from_=1, to=100, width=6)
        self.w_level.pack(side="left")
        self.cap_hint = ttk.Label(lvbox, text="", foreground="#a05000")
        self.cap_hint.pack(side="left", padx=(6, 0))
        row("Level", lvbox)
        self.w_nature = row("Nature", SearchCombo(f, self.nature_entries, 14), 2)
        r += 1
        self.w_ability = row("Ability", SearchCombo(f, self.ability_entries))
        for ev in ("<<ComboboxSelected>>", "<FocusOut>", "<Return>"):
            self.w_ability.bind(ev, lambda e: self.update_ability_hint(), add="+")
        self.w_ability.bind("<<ComboboxSelected>>", lambda e: self.sync_hidden_flag(), add="+")
        self.v_hidden = tk.BooleanVar()
        row("", ttk.Checkbutton(f, text="Hidden ability flag", variable=self.v_hidden), 2)
        r += 1
        self.ability_hint = ttk.Label(f, text="", foreground="#666")
        self.ability_hint.grid(row=r, column=1, columnspan=3, sticky="w")
        r += 1
        self.w_item = row("Held item", SearchCombo(f, self.item_entries))
        self.w_ball = row("Ball", SearchCombo(f, self.ball_entries, 14), 2)
        r += 1
        self.w_friend = row("Friendship", ttk.Spinbox(f, from_=0, to=255, width=6))
        self.w_form = row("Form", ttk.Combobox(f, state="readonly", width=24), 2)
        self.w_form.bind("<<ComboboxSelected>>", lambda e: self.preview_sprite(), add="+")
        self._form_species = None
        for ev in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            self.w_item.bind(ev, lambda e: self.preview_sprite(), add="+")
        r += 1
        self.w_gender = row("Gender", ttk.Combobox(f, state="readonly", width=12,
                                                   values=GENDER_CHOICES))
        self.v_shiny = tk.BooleanVar()
        row("", ttk.Checkbutton(f, text="Shiny", variable=self.v_shiny, command=self.preview_sprite), 2)
        r += 1
        for ev in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            self.w_species.bind(ev, lambda e: self.preview_sprite(), add="+")
        self.w_gender.bind("<<ComboboxSelected>>", lambda e: self.preview_sprite(), add="+")
        self.gender_hint = ttk.Label(f, text="", foreground="#666")
        self.gender_hint.grid(row=r, column=1, sticky="w")
        self.info_lbl = ttk.Label(f, text="", foreground="#666")
        self.info_lbl.grid(row=r, column=2, columnspan=3, sticky="w")
        r += 1

        ttk.Separator(f).grid(row=r, column=0, columnspan=5, sticky="ew", pady=6)
        r += 1
        self.w_moves, self.w_pp, self.w_ppups, self.pp_max_lbls = [], [], [], []
        self.shown_moves = [0, 0, 0, 0]  # move ids currently in the editor, to spot changes
        self.editing_ppups = [0, 0, 0, 0]  # PP Ups last shown per slot, to spot changes
        for i in range(4):
            combo = row("Move %d" % (i + 1), SearchCombo(f, self.move_entries))
            for ev in ("<<ComboboxSelected>>", "<FocusOut>", "<Return>"):
                combo.bind(ev, lambda e, i=i: self.on_move_changed(i), add="+")
            self.w_moves.append(combo)
            ppbox = ttk.Frame(f)
            pp = ttk.Spinbox(ppbox, from_=0, to=99, width=5)
            pp.pack(side="left")
            ttk.Label(ppbox, text="PP Ups").pack(side="left", padx=(10, 4))
            ups = ttk.Combobox(ppbox, state="readonly", width=2, values=["0", "1", "2", "3"])
            ups.set("0")
            ups.pack(side="left")
            ups.bind("<<ComboboxSelected>>", lambda e, i=i: self.on_ppups_changed(i))
            row("PP", ppbox, 2)
            self.w_pp.append(pp)
            self.w_ppups.append(ups)
            lbl = ttk.Label(f, text="", foreground="#666")
            lbl.grid(row=r, column=4, sticky="w")
            self.pp_max_lbls.append(lbl)
            r += 1

        ttk.Separator(f).grid(row=r, column=0, columnspan=4, sticky="ew", pady=6)
        r += 1
        grid = ttk.Frame(f)
        grid.grid(row=r, column=0, columnspan=4, sticky="w")
        ttk.Label(grid, text="").grid(row=0, column=0)
        ttk.Label(grid, text="IV").grid(row=0, column=1)
        ttk.Label(grid, text="EV").grid(row=0, column=2)
        ttk.Label(grid, text="Stat").grid(row=0, column=3)
        self.w_iv, self.w_ev, self.stat_lbls = [], [], []
        for i, name in enumerate(STAT_LABELS):
            ttk.Label(grid, text=name, width=5).grid(row=i + 1, column=0, sticky="w")
            iv = ttk.Spinbox(grid, from_=0, to=31, width=5)
            ev = ttk.Spinbox(grid, from_=0, to=252, width=5)
            iv.grid(row=i + 1, column=1, padx=3, pady=1)
            ev.grid(row=i + 1, column=2, padx=3, pady=1)
            lbl = ttk.Label(grid, text="", width=6)
            lbl.grid(row=i + 1, column=3, padx=6)
            self.w_iv.append(iv)
            self.w_ev.append(ev)
            self.stat_lbls.append(lbl)
        side = ttk.Frame(grid)
        side.grid(row=1, column=4, rowspan=6, padx=16, sticky="n")
        ttk.Button(side, text="Max all IVs", command=lambda: [self._setw(w, 31) for w in self.w_iv]).pack(fill="x")
        ttk.Button(side, text="Clear EVs", command=lambda: [self._setw(w, 0) for w in self.w_ev]).pack(fill="x", pady=4)
        ttk.Button(side, text="Refill PP", command=self.refill_pp).pack(fill="x")
        ttk.Button(side, text="Max PP Ups", command=self.max_ppups).pack(fill="x", pady=4)
        hp = ttk.Frame(grid)
        hp.grid(row=1, column=5, rowspan=6, padx=(4, 0), sticky="n")
        ttk.Label(hp, text="Hidden Power IVs").pack(anchor="w")
        self.w_hp_preset = ttk.Combobox(hp, state="readonly", width=16, values=HP_TYPES)
        self.w_hp_preset.pack(anchor="w")
        self.w_hp_preset.bind("<<ComboboxSelected>>", lambda e: self.apply_hp_preset())
        ttk.Label(hp, text="Sets the highest IVs (30/31)\nthat give this type.",
                  foreground="#666").pack(anchor="w", pady=(2, 8))
        self.hp_now_lbl = ttk.Label(hp, text="")
        self.hp_now_lbl.pack(anchor="w")
        for w in self.w_iv:
            for ev in ("<KeyRelease>", "<<Increment>>", "<<Decrement>>", "<FocusOut>"):
                w.bind(ev, lambda e: self.after_idle(self.update_hp_label), add="+")
        r += 1
        ttk.Button(f, text="Apply changes to this Pokémon", command=self.apply_mon).grid(
            row=r, column=0, columnspan=4, sticky="ew", pady=12)

    def _build_bag_tab(self):
        self._bag_icons = {}
        left = ttk.Frame(self.bag_tab)
        left.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        self.pocket = ttk.Combobox(bar, state="readonly", values=[p[0] for p in POCKETS], width=16)
        self.pocket.current(0)
        self.pocket.pack(side="left")
        self.pocket.bind("<<ComboboxSelected>>", lambda e: self.refresh_bag())
        ttk.Label(bar, text="Filter").pack(side="left", padx=(12, 4))
        self.v_bag_filter = tk.StringVar()
        flt = ttk.Entry(bar, textvariable=self.v_bag_filter, width=18)
        flt.pack(side="left")
        self.v_bag_filter.trace_add("write", lambda *a: self.refresh_bag())
        ttk.Button(bar, text="Sort A–Z", command=lambda: self.bag_sort("name")).pack(side="left", padx=(12, 2))
        ttk.Button(bar, text="Sort by qty", command=lambda: self.bag_sort("qty")).pack(side="left", padx=2)

        style = ttk.Style(self)
        style.configure("Bag.Treeview", rowheight=34)
        self.bag_tree = ttk.Treeview(left, columns=("qty",), show="tree headings", height=16,
                                     style="Bag.Treeview", selectmode="browse")
        self.bag_tree.heading("#0", text="Item  (click to sort A–Z)", command=lambda: self.bag_sort("name"))
        self.bag_tree.heading("qty", text="Qty", command=lambda: self.bag_sort("qty"))
        self.bag_tree.column("#0", width=360)
        self.bag_tree.column("qty", width=70, anchor="e")
        self.bag_tree.pack(fill="both", expand=True, pady=4)
        self.bag_tree.bind("<<TreeviewSelect>>", lambda e: self.on_bag_select())
        self.bag_tree.bind("<Delete>", lambda e: self.bag_remove())
        self.bag_tree.bind("<Double-1>", lambda e: (self.w_bag_qty.focus_set(), self.w_bag_qty.selection_range(0, "end")))
        self.bag_tree.bind("<Insert>", lambda e: self.add_items_dialog())

        right = ttk.Frame(self.bag_tab, padding=12)
        right.pack(side="left", fill="y")
        ttk.Button(right, text="＋  Add items…   (Ins)", command=self.add_items_dialog).grid(
            row=0, column=0, columnspan=4, sticky="ew", ipady=4, pady=(0, 14))
        self.bag_icon_lbl = ttk.Label(right, image=self.blank_icon)
        self.bag_icon_lbl.grid(row=1, column=0, sticky="nw", padx=(0, 8))
        self.bag_item_name = ttk.Label(right, text="Select an item in the list", font=("Segoe UI", 11, "bold"))
        self.bag_item_name.grid(row=1, column=1, columnspan=3, sticky="w")
        self.bag_desc = ttk.Label(right, text="", foreground="#666", wraplength=330, justify="left")
        self.bag_desc.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 8))
        ttk.Label(right, text="Quantity").grid(row=3, column=0, columnspan=2, sticky="w")
        self.w_bag_qty = ttk.Spinbox(right, from_=1, to=999, width=8)
        self.w_bag_qty.grid(row=3, column=2, sticky="w", pady=2)
        self.w_bag_qty.bind("<Return>", lambda e: self.bag_update())
        ttk.Button(right, text="Max", width=5,
                   command=lambda: self._setw(self.w_bag_qty, POCKETS[self.pocket.current()][3])).grid(row=3, column=3, sticky="w")
        ttk.Button(right, text="Update quantity  (Enter)", command=self.bag_update).grid(
            row=4, column=0, columnspan=4, sticky="ew", pady=(8, 2))
        ttk.Button(right, text="Remove from bag  (Del)", command=self.bag_remove).grid(
            row=5, column=0, columnspan=4, sticky="ew", pady=2)
        ttk.Label(right, text="Tips: double-click an item to edit its quantity.\n"
                              "New items go into the right pocket automatically.",
                  foreground="#666").grid(row=6, column=0, columnspan=4, sticky="w", pady=12)

    # ---------------- Pokedex ----------------
    def _build_dex_tab(self):
        self._dex_icon_job = None
        self.dex_msg = ttk.Label(self.dex_tab, text="Open a save to see its Pokédex.", foreground="#666")
        self.dex_msg.pack(anchor="w")
        self.dex_body = ttk.Frame(self.dex_tab)
        left = ttk.Frame(self.dex_body)
        left.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Label(bar, text="Search").pack(side="left", padx=(0, 4))
        self.v_dex_search = tk.StringVar()
        ttk.Entry(bar, textvariable=self.v_dex_search, width=20).pack(side="left")
        self.dex_region = ttk.Combobox(bar, state="readonly", width=15, values=["All regions"] + [r[0] for r in REGIONS])
        self.dex_show = ttk.Combobox(bar, state="readonly", width=16, values=DEX_FILTERS)
        for w in (self.dex_region, self.dex_show):
            w.current(0)
            w.pack(side="left", padx=(8, 0))
            w.bind("<<ComboboxSelected>>", lambda e: self.filter_dex())
        self.v_dex_search.trace_add("write", lambda *a: self.filter_dex())
        self.dex_count = ttk.Label(bar, font=("Segoe UI", 10, "bold"))
        self.dex_count.pack(side="right")

        box = ttk.Frame(left)
        box.pack(fill="both", expand=True, pady=4)
        self.dex_tree = ttk.Treeview(box, columns=("no", "state"), show="tree headings", style="Bag.Treeview", selectmode="extended")
        self.dex_tree.heading("#0", text="Pokémon")
        self.dex_tree.heading("no", text="No.")
        self.dex_tree.heading("state", text="Status")
        self.dex_tree.column("#0", width=260)
        self.dex_tree.column("no", width=70, anchor="center", stretch=False)
        self.dex_tree.column("state", width=120, anchor="center", stretch=False)
        sb = ttk.Scrollbar(box, command=self.dex_tree.yview)
        self.dex_tree.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.dex_tree.pack(side="left", fill="both", expand=True)
        self.dex_tree.tag_configure("s%d" % UNSEEN, foreground="#9a9a9a")
        self.dex_tree.tag_configure("s%d" % CAUGHT, background="#e3f0fb")
        self.dex_tree.bind("<<TreeviewSelect>>", lambda e: self.show_dex_entry())
        self.dex_tree.bind("<Double-1>", lambda e: self.cycle_dex() if self.dex_tree.identify_row(e.y) else None)
        self.dex_tree.bind("<space>", lambda e: (self.cycle_dex(), "break")[1])
        self.dex_tree.bind("<Control-a>", lambda e: (self.dex_tree.selection_set(self.dex_tree.get_children()), "break")[1])

        right = ttk.Frame(self.dex_body, padding=(14, 0))
        right.pack(side="left", fill="y")
        self.dex_no = ttk.Label(right, foreground="#1f4f7a")
        self.dex_no.pack()
        pic = ttk.Frame(right, width=230, height=200)
        pic.pack_propagate(False)
        pic.pack()
        self.dex_pic = ttk.Label(pic, anchor="center")
        self.dex_pic.pack(fill="both", expand=True)
        self.dex_name = ttk.Label(right, font=("Segoe UI", 13, "bold"))
        self.dex_name.pack()
        self.dex_status = ttk.Label(right, foreground="#666")
        self.dex_status.pack(pady=(0, 8))
        ttk.Label(right, text="Set the selected Pokémon to").pack(anchor="w")
        row = ttk.Frame(right)
        row.pack(fill="x", pady=(2, 10))
        for st, label in DEX_STATES.items():
            ttk.Button(row, text=label, command=lambda st=st: self.set_dex(st)).pack(side="left", expand=True, fill="x")
        ttk.Button(right, text="Select all shown  (Ctrl+A)",
                   command=lambda: self.dex_tree.selection_set(self.dex_tree.get_children())).pack(fill="x")
        ttk.Button(right, text="Mark everything I own as caught", command=self.dex_owned).pack(fill="x", pady=4)
        ttk.Label(right, text="Double-click or press Space to switch between\nnot seen, seen and caught. Select several with\n"
                              "Ctrl or Shift.", foreground="#666").pack(anchor="w", pady=6)

    def refresh_dex(self):
        """Rebuild the Pokedex list for a newly opened save."""
        why = self.save.dex_problem()
        self.dex_body.pack_forget()
        if why:
            self.dex_msg.config(text=why + " To be safe, its Pokédex can't be edited here.")
            self.dex_msg.pack(anchor="w")
            return
        self.dex_msg.pack_forget()
        self.dex_body.pack(fill="both", expand=True)
        self.filter_dex()
        if self.dex_tree.get_children():
            self.dex_tree.selection_set(self.dex_tree.get_children()[0])

    def _dex_icon(self, sp, load=False):
        key = (sp, False)
        if key not in self._icon_photos and load:
            self._icon_photos[key] = self._photo(self.gd.icon_png(sp)) or self.blank_icon
        return self._icon_photos.get(key)

    def _dex_row(self, n, st):
        return {"values": ("%04d" % n, DEX_STATES[st] if st else "—"), "tags": ("s%d" % st,)}

    def filter_dex(self):
        if not self.save or self.save.dex_problem():
            return
        q, show, r = self.v_dex_search.get().strip().lower(), self.dex_show.current(), self.dex_region.current()
        num = int(q.lstrip("#")) if q.lstrip("#").isdigit() else None
        keep = set(self.dex_tree.selection())
        self.dex_tree.delete(*self.dex_tree.get_children())
        for n, sp in enumerate(NATIONAL, 1):
            name = self.gd.species_name(sp)
            if r and not REGIONS[r - 1][1] <= n <= REGIONS[r - 1][2]:
                continue
            if (n != num) if num is not None else (q not in name.lower()):
                continue
            st = self.save.dex_state(sp)
            if not (True, st == CAUGHT, st == SEEN, st == UNSEEN, st != CAUGHT)[show]:
                continue
            self.dex_tree.insert("", "end", iid=str(n), text="  " + name,
                                 image=self._dex_icon(sp) or self.blank_icon, **self._dex_row(n, st))
        keep = [i for i in keep if self.dex_tree.exists(i)]
        if keep:
            self.dex_tree.selection_set(keep)
        self.count_dex()
        self._load_dex_icons()

    def _load_dex_icons(self):
        """Draw the list's icons a few at a time, so the window stays responsive."""
        if self._dex_icon_job:
            self.after_cancel(self._dex_icon_job)
            self._dex_icon_job = None
        if not self.save or self.nb.select() != str(self.dex_tab):
            return
        todo = [i for i in self.dex_tree.get_children() if self._dex_icon(NATIONAL[int(i) - 1]) is None]

        def step():
            self._dex_icon_job = None
            for i in todo[:12]:
                if self.dex_tree.exists(i):
                    self.dex_tree.item(i, image=self._dex_icon(NATIONAL[int(i) - 1], load=True))
            del todo[:12]
            if todo:
                self._dex_icon_job = self.after(10, step)
        if todo:
            self._dex_icon_job = self.after(10, step)

    def count_dex(self):
        sts = [self.save.dex_state(sp) for sp in NATIONAL]
        self.dex_count.config(text="Seen %d    Caught %d    of %d" % (sum(1 for x in sts if x), sts.count(CAUGHT), len(sts)))

    def show_dex_entry(self):
        sel = self.dex_tree.selection()
        if not sel:
            return
        n = int(self.dex_tree.focus() if self.dex_tree.focus() in sel else sel[0])
        sp = NATIONAL[n - 1]
        self.dex_no.config(text="No. %04d" % n)
        self.dex_name.config(text=self.gd.species_name(sp))
        self.dex_status.config(text=DEX_STATES[self.save.dex_state(sp)] + ("   (%d selected)" % len(sel) if len(sel) > 1 else ""))
        self._dex_photo = self._photo(self.gd.sprite_png(sp, False, self.gd.personal[sp].gender == 254))
        self.dex_pic.config(image=self._dex_photo or "")

    def _set_dex_one(self, n, st):
        sp = NATIONAL[n - 1]
        changed = self.save.set_dex_state(sp, st, self.gd.personal[sp].gender == 254)
        if changed and self.dex_tree.exists(str(n)):
            self.dex_tree.item(str(n), **self._dex_row(n, st))
        return changed

    def set_dex(self, st):
        sel = [int(i) for i in self.dex_tree.selection()]
        if not sel:
            return
        if len(sel) > 20 and not messagebox.askyesno("Change the Pokédex?", "Set %d Pokémon to %s?" % (len(sel), DEX_STATES[st].lower())):
            return
        k = sum(self._set_dex_one(n, st) for n in sel)
        self.count_dex()
        self.show_dex_entry()
        if k:
            what = self.gd.species_name(NATIONAL[sel[0] - 1]) if len(sel) == 1 else "%d Pokédex entries" % k
            self.mark("%s set to %s." % (what, DEX_STATES[st].lower()))

    def cycle_dex(self):
        sel = self.dex_tree.selection()
        if sel:
            first = self.dex_tree.focus() if self.dex_tree.focus() in sel else sel[0]
            self.set_dex((self.save.dex_state(NATIONAL[int(first) - 1]) + 1) % 3)

    def dex_owned(self):
        mons = list(self.party) + [self.save.get_box_mon(b, i) for b in range(BOX_COUNT) for i in range(BOX_SLOTS)]
        own = {pk.species for pk in mons if not pk.is_empty and not pk.is_egg}
        k = sum(self._set_dex_one(n, CAUGHT) for n, sp in enumerate(NATIONAL, 1) if sp in own)
        self.count_dex()
        self.show_dex_entry()
        if k:
            self.mark("%d Pokémon you own marked as caught." % k)
        else:
            self.status.set("Every Pokémon you own is already marked as caught.")

    # ---------------- trainer ----------------
    def _build_currency_tab(self):
        cols = ttk.Frame(self.cur_tab)
        cols.pack(anchor="w")
        f = ttk.LabelFrame(cols, text="Trainer card", padding=12)
        f.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 12))
        self.w_tr_name = ttk.Entry(f, width=16)
        self.w_tr_gender = ttk.Combobox(f, state="readonly", values=GENDER_CHOICES[:2], width=13)
        self.w_tr_tid = ttk.Spinbox(f, from_=0, to=65535, width=10)
        self.w_tr_sid = ttk.Spinbox(f, from_=0, to=65535, width=10)
        self.w_tr_rival = ttk.Entry(f, width=16)
        time_row = ttk.Frame(f)
        self.w_tr_time = []
        for k, top in enumerate((999, 59, 59)):
            if k:
                ttk.Label(time_row, text=":").pack(side="left", padx=2)
            w = ttk.Spinbox(time_row, from_=0, to=top, width=5)
            w.pack(side="left")
            self.w_tr_time.append(w)
        rows = [("Name", self.w_tr_name), ("Gender", self.w_tr_gender), ("Trainer ID", self.w_tr_tid),
                ("Secret ID", self.w_tr_sid), ("Rival's name", self.w_tr_rival), ("Play time (h : m : s)", time_row)]
        for r, (label, w) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=4)
            w.grid(row=r, column=1, sticky="w", padx=(10, 0))
        self.v_tr_own = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Update my Pokémon to match", variable=self.v_tr_own).grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 2))
        ttk.Label(f, text="A Pokémon is yours when its trainer name and IDs match these. With this\noff, changing your name or IDs "
                          "makes every Pokémon you own count as\ntraded, and high-level ones may not obey.",
                  foreground="#666").grid(row=7, column=0, columnspan=2, sticky="w")

        g = ttk.LabelFrame(cols, text="Gym Badges", padding=12)
        g.grid(row=0, column=1, sticky="nsew")
        self.v_badges = []
        for i, (badge, leader) in enumerate(BADGES):
            v = tk.BooleanVar()
            ttk.Checkbutton(g, text="%s Badge (%s)" % (badge, leader), variable=v).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 14), pady=2)
            self.v_badges.append(v)
        ttk.Label(g, text="Badges set which Pokémon obey you and your level cap.\nThey don't change the story.",
                  foreground="#666").grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))

        f = ttk.LabelFrame(cols, text="Money & BP", padding=12)
        f.grid(row=1, column=1, sticky="nsew", pady=(10, 0))
        self.w_money = ttk.Spinbox(f, from_=0, to=MONEY_MAX, increment=1000, width=12)
        self.w_bp = ttk.Spinbox(f, from_=0, to=BP_MAX, increment=10, width=12)
        rows = [("Money (₽)", self.w_money, MONEY_MAX), ("BP (Battle Points)", self.w_bp, BP_MAX)]
        for r, (label, w, mx) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=4)
            w.grid(row=r, column=1, sticky="w", padx=8)
            ttk.Button(f, text="Max", command=lambda w=w, mx=mx: self._setw(w, mx)).grid(row=r, column=2, padx=4)
        ttk.Button(cols, text="Apply trainer changes", command=self.apply_trainer).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=14, ipady=3)

    def show_trainer(self):
        s = self.save
        self.trainer_lbl.config(text="Trainer: %s   TID %05d   SID %05d   File: %s"
                                % (s.trainer_name, s.tid, s.sid, os.path.basename(s.path)))

    def refresh_trainer(self):
        s = self.save
        if not s:
            return
        self._setw(self.w_tr_name, s.trainer_name)
        self._setw(self.w_tr_rival, s.rival_name)
        self.w_tr_gender.current(s.trainer_gender)
        self._setw(self.w_tr_tid, s.tid)
        self._setw(self.w_tr_sid, s.sid)
        for w, v in zip(self.w_tr_time, s.play_time):
            self._setw(w, v)
        for i, v in enumerate(self.v_badges):
            v.set(bool(s.badge_flags >> i & 1))
        self._setw(self.w_money, s.money)
        self._setw(self.w_bp, s.bp)

    @staticmethod
    def _trainer_name(w, what):
        v = w.get().strip()
        if not v:
            raise ValueError("%s can't be empty." % what)
        if len(v) > NAME_MAX:
            raise ValueError("%s can be at most %d characters." % (what, NAME_MAX))
        return v

    def apply_trainer(self):
        s = self.save
        if not s:
            return
        try:
            new = {"trainer_name": self._trainer_name(self.w_tr_name, "Your name"),
                   "rival_name": self._trainer_name(self.w_tr_rival, "Your rival's name"),
                   "tid": self._int(self.w_tr_tid, 0, 65535, "Trainer ID"),
                   "sid": self._int(self.w_tr_sid, 0, 65535, "Secret ID"),
                   "trainer_gender": self.w_tr_gender.current(),
                   "play_time": tuple(self._int(w, 0, top, what) for w, top, what in
                                      zip(self.w_tr_time, (999, 59, 59), ("Hours", "Minutes", "Seconds"))),
                   "badge_flags": sum(1 << i for i, v in enumerate(self.v_badges) if v.get()),
                   "money": self._int(self.w_money, 0, MONEY_MAX, "Money"),
                   "bp": self._int(self.w_bp, 0, BP_MAX, "BP")}
        except ValueError as e:
            messagebox.showerror("Trainer", str(e))
            return
        old = (s.trainer_name, s.tid, s.sid)
        changed = {k for k, v in new.items() if v != getattr(s, k)}
        for k in changed:
            setattr(s, k, new[k])
        mons = 0
        if changed & {"trainer_name", "tid", "sid", "trainer_gender"} and self.v_tr_own.get():
            mons = sum(s.change_owner(pk, old) for pk in self.party)
            for b in range(BOX_COUNT):
                for i in range(BOX_SLOTS):
                    pk = s.get_box_mon(b, i)
                    if s.change_owner(pk, old):
                        s.set_box_mon(b, i, pk)
                        mons += 1
        self.show_trainer()
        self.refresh_trainer()
        self.refresh_cap()
        self.refresh_slots(keep=self.sel)
        if mons:
            self.on_slot_select()
        if changed:
            self.mark("Trainer updated%s." % (", along with %d of your Pokémon" % mons if mons else ""))
        else:
            self.status.set("Nothing to change.")

    # ---------------- helpers ----------------
    @staticmethod
    def _setw(w, v):
        w.delete(0, "end")
        w.insert(0, str(v))

    @staticmethod
    def _int(w, lo, hi, name):
        try:
            v = int(w.get())
        except ValueError:
            raise ValueError("%s must be a number" % name)
        if not lo <= v <= hi:
            raise ValueError("%s must be between %d and %d" % (name, lo, hi))
        return v

    def mark(self, msg):
        self.modified = True
        self.status.set(msg + "   (not saved yet; click Save)")

    def describe(self, pk):
        if pk.is_empty:
            return "-- empty --"
        p = self.gd.personal_for(pk.species, pk.form)
        lv = level_for_exp(p.growth, pk.exp) if p else "?"
        name = "Egg" if pk.is_egg else self.gd.species_name(pk.species)
        star = " ★" if pk.is_shiny else ""
        cap = self.level_cap()
        over = "  ▲ over cap" if cap and isinstance(lv, int) and lv > cap else ""
        return "%-14s Lv%-3s%s%s" % (name, lv, star, over)

    # ---------------- level cap ----------------
    def level_cap(self):
        """Current cap from the save's badges, or None if off / no save."""
        if not self.save or not self.v_level_cap.get():
            return None
        return LEVEL_CAPS[min(self.save.badges, 8)][0]

    def cap_text(self):
        if not self.save:
            return ""
        b = min(self.save.badges, 8)
        cap, next_boss = LEVEL_CAPS[b]
        if not self.v_level_cap.get():
            return "Level cap off"
        return "Level cap %d  (%d badge%s, until you beat %s)" % (cap, b, "" if b == 1 else "s", next_boss)

    def refresh_cap(self):
        self.cap_lbl.config(text=self.cap_text())
        self.cap_hint.config(text=("max %d" % self.level_cap()) if self.level_cap() else "")

    def toggle_level_cap(self):
        self.cfg["level_cap"] = "1" if self.v_level_cap.get() else "0"
        save_config(self.cfg)
        self.refresh_cap()
        if self.save:
            keep = self.selected_slot()
            self.refresh_slots(keep=keep)

    def check_level_cap(self, level, name, parent=None):
        """Return the level to use (maybe the cap), or None to cancel."""
        cap = self.level_cap()
        if cap is None or level <= cap:
            return level
        b = min(self.save.badges, 8)
        after = ("After you beat the Champion there's no cap, so you can untick 'Enforce level cap'."
                 if b == 8 else "The cap rises to %d after you beat %s." % (LEVEL_CAPS[b + 1][0] if b < 8 else cap,
                                                                             LEVEL_CAPS[b][1]))
        ans = messagebox.askyesnocancel(
            "Level cap",
            "%s would be level %d, but your level cap is %d (%d badge%s).\n%s\n\n"
            "Yes – go above the cap anyway\nNo – use level %d instead\nCancel – change nothing"
            % (name, level, cap, b, "" if b == 1 else "s", after, cap), parent=parent or self)
        if ans is None:
            return None
        return level if ans else cap

    # ---------------- file ----------------
    def ask_open(self):
        if not self.confirm_discard():
            return
        path = filedialog.askopenfilename(title="Open Boundless Black 2 save",
                                          filetypes=[("Save files", "*.dsv *.sav"), ("All files", "*.*")])
        if path:
            self.open_save(path)

    def open_save(self, path):
        try:
            s = BB2Save(path)
        except SaveError as e:
            messagebox.showerror("Can't open save", str(e))
            return
        bad = s.verify()
        if bad:
            messagebox.showwarning("Checksum warning",
                                   "Some blocks already had bad checksums before editing:\n%s" % bad)
        if not s.seal_ok():
            messagebox.showwarning("Seal warning",
                                   "This save's B2DEXEXT seal doesn't match its main data, so the game may "
                                   "call it corrupted. Saving from this editor will re-seal it.")
        self.save = s
        self.cfg["last_save"] = os.path.abspath(path)
        save_config(self.cfg)
        self.party = s.get_party()
        self.modified = False
        self.backed_up = False
        self.show_trainer()
        self.refresh_cap()
        self.pc.box_combo["values"] = ["Box %d: %s" % (b + 1, s.box_name(b)) for b in range(BOX_COUNT)]
        try:
            last_box = int(self.cfg.get("last_box", "1"))
        except ValueError:
            last_box = 1
        self.box = last_box if 1 <= last_box <= BOX_COUNT else 1
        self.view, self.sel, self.current = 0, 0, None
        self.refresh_slots(keep=0)
        self.on_slot_select()
        self.refresh_bag()
        self.refresh_trainer()
        self.refresh_dex()
        self.status.set("Opened %s. Close the game in DeSmuME before saving edits." % path)

    def _write(self, path):
        if self.save is None:
            return
        if not self.backed_up and os.path.exists(path):
            bak = "%s.%s.bak" % (path, time.strftime("%Y%m%d-%H%M%S"))
            shutil.copy2(path, bak)
            self.backed_up = True
        self.save.set_party(self.party)
        self.save.save(path)
        self.modified = False
        self.status.set("Saved to %s (backup kept next to it). Load the ROM in DeSmuME to see changes." % path)

    def do_save(self):
        if self.save:
            try:
                self._write(self.save.path)
            except Exception as e:
                messagebox.showerror("Save failed", str(e))

    def do_save_as(self):
        if not self.save:
            return
        path = filedialog.asksaveasfilename(defaultextension=".dsv",
                                            filetypes=[("DeSmuME save", "*.dsv"), ("Raw save", "*.sav")])
        if path:
            self.save.path = path
            self.backed_up = False
            self.do_save()

    def confirm_discard(self):
        return not self.modified or messagebox.askyesno("Unsaved changes", "Discard unsaved changes?")

    def on_close(self):
        if self.confirm_discard():
            self.cfg["window"] = self.geometry()
            save_config(self.cfg)
            self.destroy()

    def _bind_shortcuts(self):
        """Ctrl+S save, Ctrl+Enter apply, Ctrl+C / Ctrl+V / Delete on the Pokemon list,
        Ctrl+I import a set, PageUp/PageDown change box."""
        def in_text(e):
            return isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text, ttk.Spinbox, ttk.Combobox))
        self.bind_all("<Control-s>", lambda e: self.do_save())
        self.bind_all("<Control-Return>", lambda e: self.apply_trainer() if self.nb.select() == str(self.cur_tab)
                      else self.apply_mon() if self.nb.select() == str(self.pk_tab) else None)
        self.bind_all("<Control-i>", lambda e: self.import_set_dialog())
        for c in (self.pc.party_c, self.pc.box_c):
            c.bind("<Control-c>", lambda e: self.copy_slot())
            c.bind("<Control-v>", lambda e: self.paste_slot())
            c.bind("<Delete>", lambda e: self.clear_slot())
            c.bind("<Prior>", lambda e: (self.set_box(self.box - 1), "break")[1])
            c.bind("<Next>", lambda e: (self.set_box(self.box + 1), "break")[1])
            for key in ("Left", "Right", "Up", "Down"):
                c.bind("<%s>" % key, lambda e, k=key: (self._arrow(k), "break")[1])

    def _arrow(self, k):
        i = self.sel or 0
        if self.view == 0:
            if k == "Left":
                self.select_slot(max(0, i - 1), 0)
            elif k == "Right":
                self.select_slot(min(self.slot_count(0) - 1, i + 1), 0)
            elif k == "Down":
                self.select_slot(min(i, 5), self.box)
                self.pc.box_c.focus_set()
        else:
            col, row = i % 6, i // 6
            if k == "Left" and col > 0:
                self.select_slot(i - 1)
            elif k == "Right" and col < 5:
                self.select_slot(i + 1)
            elif k == "Down" and row < 4:
                self.select_slot(i + 6)
            elif k == "Up":
                if row > 0:
                    self.select_slot(i - 6)
                else:
                    self.select_slot(min(col, self.slot_count(0) - 1), 0)
                    self.pc.party_c.focus_set()

    # ---------------- slots ----------------
    # ---------------- sprites ----------------
    @staticmethod
    def _photo(png):
        return tk.PhotoImage(data=base64.b64encode(png).decode("ascii")) if png else None

    def icon_for(self, pk):
        if pk is None or pk.is_empty or pk.is_egg:
            return self.blank_icon
        female = pk.gender_symbol == "♀"
        key = (pk.species, female)
        if key not in self._icon_photos:
            self._icon_photos[key] = self._photo(self.gd.icon_png(pk.species, female)) or self.blank_icon
        return self._icon_photos[key]

    def preview_sprite(self):
        """Show the sprites for what's picked in the editor right now (before Apply):
        species + form + shiny + gender, and the Mega/Primal/G-Max form if the held item
        triggers one. Also refills the nickname when the species changes (unless custom)."""
        if self.current is None or self._editing_egg:
            return
        gd = self.gd
        try:
            species = self.w_species.get_id()
        except ValueError:
            return
        if not 0 < species < len(gd.species):
            return
        if self._shown_species is not None and species != self._shown_species:
            old = gd.species_name(self._shown_species)[:10]
            nick = self.w_nick.get().strip()
            if not nick or nick == old:  # not a custom nickname: follow the species
                self._setw(self.w_nick, gd.species_name(species)[:10])
            self.set_form_choices(species, 0)  # forms differ per species
        self._shown_species = species
        if self._form_species != species:
            self.set_form_choices(species, self.get_form())
        form = self.get_form()
        shiny = self.v_shiny.get()
        female = self.w_gender.get().startswith("Female")
        png = gd.sprite_png(species, shiny, female, form=form)
        self._sprite_photo = self._photo(png)
        self.sprite_lbl.config(image=self._sprite_photo or "", text="" if png else "(no sprite)")
        try:
            item = self.w_item.get_id()
        except ValueError:
            item = 0
        mega = gd.mega_form(species, item) if item else None
        if mega:
            mform, kind = mega
            mpng = gd.sprite_png(species, shiny, female, form=mform)
            self._mega_photo = self._photo(mpng)
            self.mega_caption.config(text="%s form (holding %s)" % (kind, gd.item_name(item)))
            self.mega_lbl.config(image=self._mega_photo or "", text="" if mpng else "(no sprite)")
        else:
            self._mega_photo = None
            self.mega_caption.config(text="")
            self.mega_lbl.config(image="", text="")
        p = gd.personal_for(species, 0)
        if p:
            self.update_gender_hint(p)
        self.update_legal(species, form)

    # ---------------- forms ----------------
    def set_form_choices(self, species, form):
        """Fill the Form list with this species' forms (Mega, G-Max, regional...) and select one."""
        vals = ["%d · %s" % c for c in self.gd.form_choices(species)]
        if not 0 <= form < len(vals):  # a form the ROM doesn't list: keep it rather than lose it
            form = max(0, min(31, form))
            vals.append("%d · (unknown form)" % form)
            pick = vals[-1]
        else:
            pick = vals[form]
        self.w_form.config(values=vals, height=min(20, len(vals)))
        self.w_form.set(pick)
        self._form_species = species

    def get_form(self):
        try:
            return max(0, min(31, int(self.w_form.get().split(" ")[0])))
        except ValueError:
            return 0

    # ---------------- legal moves / abilities ----------------
    def update_legal(self, species, form):
        """Put the moves and abilities this species/form normally has at the top of the lists."""
        key = (species, form)
        if key != getattr(self, "_legal_key", None):
            self._legal_key = key
            self.legal_moves = self.gd.learnable(species, form)
            for c in self.w_moves:
                c.set_preferred(self.legal_moves)
            self.legal_abils = self.gd.legal_abilities(species, form)
            self.w_ability.set_preferred({a: lab for a, lab in self.legal_abils})
        for i in range(4):
            self.update_pp_max(i)
        self.update_ability_hint()

    def sync_hidden_flag(self):
        """Picking the species' hidden ability ticks the flag; picking a regular one clears it."""
        try:
            cur = self.w_ability.get_id()
        except ValueError:
            return
        labs = [lab for a, lab in getattr(self, "legal_abils", []) if a == cur]
        if labs:
            self.v_hidden.set(labs[0].startswith("Hidden"))

    def update_ability_hint(self):
        abils = getattr(self, "legal_abils", [])
        if not abils:
            self.ability_hint.config(text="")
            return
        names = " / ".join(self.gd.ability_name(a) + (" (hidden)" if lab.startswith("Hidden") else "")
                           for a, lab in abils)
        try:
            cur = self.w_ability.get_id()
        except ValueError:
            cur = None
        if cur is not None and all(cur != a for a, _ in abils):
            self.ability_hint.config(text="⚠ Not one of its normal abilities: " + names, foreground="#b35c00")
        else:
            self.ability_hint.config(text="Normal abilities: " + names, foreground="#2e7d32")

    def show_sprite(self, pk):
        self._mega_photo = None
        self.mega_caption.config(text="")
        self.mega_lbl.config(image="", text="")
        self._editing_egg = bool(pk is not None and not pk.is_empty and pk.is_egg)
        if pk is None or pk.is_empty or pk.is_egg:
            self._sprite_photo = None
            self.sprite_lbl.config(image="", text="Egg" if pk is not None and pk.is_egg else "")
            return
        png = self.gd.sprite_png(pk.species, pk.is_shiny, pk.gender_symbol == "♀", form=pk.form)
        self._sprite_photo = self._photo(png)
        self.sprite_lbl.config(image=self._sprite_photo or "", text="" if png else "(no sprite)")

    def in_party(self):
        return self.view == 0

    def slot_count(self, v):
        return min(6, len(self.party) + 1) if v == 0 else BOX_SLOTS

    def mon_at(self, v, i):
        if v == 0:
            return self.party[i] if i < len(self.party) else None
        pk = self.save.get_box_mon(v - 1, i)
        return None if pk.is_empty else pk

    def level_of(self, pk):
        p = self.gd.personal_for(pk.species, pk.form)
        return level_for_exp(p.growth, pk.exp) if p else 1

    def refresh_slots(self, keep=None):
        if keep is not None and keep < self.slot_count(self.view):
            self.sel = keep
        else:
            self.current = None
        if self.save is not None:
            self.pc.draw()

    def select_slot(self, i, v=None):
        """Select slot i of view v; reload the editor only if that's a different slot,
        so clicking the slot being edited keeps unapplied edits."""
        before = (self.view, self.current)
        if v is not None:
            self.view = v
        self.sel = i
        self.pc.draw()
        if (self.view, i) != before:
            self.on_slot_select()

    def set_box(self, b, keep_selection=True):
        """Show box b (wraps around). A selection in the old box moves to the same slot of the new one."""
        self.box = (b - 1) % BOX_COUNT + 1
        self.cfg["last_box"] = str(self.box)
        if keep_selection and self.view != 0:
            self.view = self.box
            self.pc.draw()
            self.on_slot_select()
        else:
            self.pc.draw()

    def selected_slot(self):
        return self.sel

    def get_selected_mon(self):
        i = self.sel
        if i is None:
            return None
        if self.in_party():
            return self.party[i] if i < len(self.party) else None
        return self.save.get_box_mon(self.view - 1, i)

    def put_mon(self, i, pk, v=None):
        """Store pk at slot i of view v (default: the selected view); pk=None clears."""
        v = self.view if v is None else v
        if v == 0:
            if pk is None:
                if len(self.party) <= 1:
                    raise ValueError("The party can't be empty.")
                if i < len(self.party):
                    del self.party[i]
                return
            pk = pk.copy()
            self.recalc_party(pk)
            if i < len(self.party):
                self.party[i] = pk
            else:
                self.party.append(pk)
        else:
            self.save.set_box_mon(v - 1, i, pk)

    def move_mon(self, fv, fi, tv, ti):
        """Move the Pokemon at (fv, fi) to (tv, ti), swapping if that slot is taken. Returns (view, index)."""
        if (fv, fi) == (tv, ti):
            return None
        a, b = self.mon_at(fv, fi), self.mon_at(tv, ti)
        if a is None:
            return None
        if fv == 0 and tv == 0:
            if b is not None:
                self.party[fi], self.party[ti] = b, a
                return 0, ti
            del self.party[fi]
            self.party.append(a)
            return 0, len(self.party) - 1
        if fv == 0 and b is None and len(self.party) <= 1:
            raise ValueError("The party needs at least one Pokémon. Swap it with one in a box instead.")
        if fv == 0:
            if b is not None:
                self.put_mon(fi, b, 0)
            else:
                del self.party[fi]
            self.put_mon(ti, a, tv)
            return tv, ti
        if tv == 0:
            self.put_mon(fi, b, fv)
            self.put_mon(ti, a, 0)
            return 0, min(ti, len(self.party) - 1)
        self.put_mon(ti, a, tv)
        self.put_mon(fi, b, fv)
        return tv, ti

    def drop_mon(self, fv, fi, tv, ti):
        a, b = self.mon_at(fv, fi), self.mon_at(tv, ti)
        try:
            to = self.move_mon(fv, fi, tv, ti)
        except ValueError as e:
            messagebox.showerror("Can't move", str(e))
            self.pc.draw()
            return
        if not to:
            self.pc.draw()
            return
        self.current = None
        self.select_slot(to[1], to[0])

        def name(pk):
            return "the Egg" if pk.is_egg else self.gd.species_name(pk.species)
        if b is not None:
            self.mark("Swapped %s and %s." % (name(a), name(b)))
        else:
            self.mark("Moved %s to %s." % (name(a), "the party" if tv == 0 else "Box %d" % tv))

    def recalc_party(self, pk):
        p = self.gd.personal_for(pk.species, pk.form)
        lv = level_for_exp(p.growth, pk.exp)
        pk.set_party_stats(lv, self.gd.calc_stats(pk, lv))

    def copy_slot(self):
        pk = self.get_selected_mon()
        if pk and not pk.is_empty:
            self.clipboard = pk.copy()
            self.status.set("Copied %s." % self.gd.species_name(pk.species))

    def paste_slot(self):
        i = self.selected_slot()
        if i is None or self.clipboard is None:
            return
        cur = self.get_selected_mon()
        if cur and not cur.is_empty and not messagebox.askyesno("Overwrite?", "Replace the Pokémon in this slot?"):
            return
        try:
            self.put_mon(i, self.clipboard)
        except ValueError as e:
            messagebox.showerror("Can't paste", str(e))
            return
        self.refresh_slots(keep=min(i, self.slot_count(self.view) - 1))
        self.on_slot_select()
        self.mark("Pasted %s." % self.gd.species_name(self.clipboard.species))

    # ---------------- Smogon / Showdown import ----------------
    def import_set_dialog(self):
        if not self.save:
            return
        i = self.selected_slot()
        if i is None:
            messagebox.showinfo("Import set", "Select the slot to import into first (an empty slot works).")
            return
        dlg = tk.Toplevel(self)
        dlg.title("Import Smogon / Showdown set")
        dlg.transient(self)
        dlg.grab_set()
        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        cur = self.get_selected_mon()
        target = ("replace %s" % self.gd.species_name(cur.species)) if cur and not cur.is_empty else "go into this empty slot"
        ttk.Label(frm, text="Paste a set in Showdown export format. It will %s." % target).pack(anchor="w")
        txt = tk.Text(frm, width=60, height=14, font=("Consolas", 10))
        txt.pack(fill="both", expand=True, pady=6)
        opts = ttk.Frame(frm)
        opts.pack(fill="x")
        ttk.Label(opts, text="EVs are:").grid(row=0, column=0, sticky="w")
        ev_mode = tk.StringVar(value="auto")
        for c, (val, label) in enumerate((("auto", "Auto-detect"), ("evs", "Normal EVs (0-252)"),
                                          ("sp", "Champions stat points (0-32)")), start=1):
            ttk.Radiobutton(opts, text=label, value=val, variable=ev_mode).grid(row=0, column=c, sticky="w", padx=4)
        ttk.Label(opts, text="Level if the set has none:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        lvl = ttk.Spinbox(opts, from_=1, to=100, width=6)
        lvl.grid(row=1, column=1, sticky="w", pady=(6, 0))
        default_lvl = self.level_cap() or 100
        if cur and not cur.is_empty:
            p = self.gd.personal_for(cur.species, cur.form)
            if p:
                default_lvl = level_for_exp(p.growth, cur.exp)
        self._setw(lvl, default_lvl)
        ttk.Label(frm, text="Megas, Primals and Gigantamax forms are imported as the base Pokémon "
                            "holding the set's item.", foreground="#666").pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))

        def go():
            try:
                level = self._int(lvl, 1, 100, "Level")
                pk, notes = self.build_from_set(txt.get("1.0", "end"), cur, ev_mode.get(), level)
            except ValueError as e:
                messagebox.showerror("Import set", str(e), parent=dlg)
                return
            growth = self.gd.personal_for(pk.species, pk.form).growth
            got = level_for_exp(growth, pk.exp)
            use = self.check_level_cap(got, self.gd.species_name(pk.species), parent=dlg)
            if use is None:
                return
            if use != got:
                pk.exp = exp_for_level(growth, use)
                notes.append("Level set to your level cap (%d) instead of %d." % (use, got))
            try:
                self.put_mon(i, pk)
            except ValueError as e:
                messagebox.showerror("Import set", str(e), parent=dlg)
                return
            dlg.destroy()
            self.refresh_slots(keep=min(i, self.slot_count(self.view) - 1))
            self.current = None
            self.on_slot_select()
            name = self.gd.species_name(pk.species)
            self.mark("Imported %s." % name)
            if notes:
                messagebox.showinfo("Imported %s" % name, "Imported, with these notes:\n\n• " + "\n• ".join(notes))
        ttk.Button(btns, text="Import", command=go).pack(side="right")
        ttk.Button(btns, text="Cancel", command=dlg.destroy).pack(side="right", padx=6)
        txt.focus_set()

    def _template_mon(self):
        """A Pokemon from this save to base a brand-new one on (keeps OT, ID and game data)."""
        src = next((p for p in self.party if not p.is_empty), None)
        if src is None:
            raise ValueError("Couldn't find a Pokémon in your party to copy trainer details from.")
        pk = src.copy()
        pk.as_stored()
        d = pk.d
        d[0x16] = 0                      # markings
        d[0x1E:0x28] = bytes(10)         # contest stats + ribbons set 1
        d[0x3C:0x40] = bytes(4)          # ribbons set 2
        d[0x60:0x64] = bytes(4)          # ribbons set 3
        d[0x40] &= ~0x01                 # fateful encounter
        d[0x82] = 0                      # Pokerus
        pk._u32(0x38, pk._u32(0x38) & 0x3FFFFFFF)  # not an egg, not nicknamed
        import random
        pk.pid = random.getrandbits(32)
        return pk

    def build_from_set(self, text, current, ev_mode, default_level):
        gd = self.gd
        s = smogon.parse_set(text)
        notes = []
        pk = current.copy() if current is not None and not current.is_empty else self._template_mon()
        pk.as_stored()

        # species (Gen 5 only knows base forms here)
        valid_sp = lambda i, n: (i < 650 or i >= 710) and n not in ("Egg", "Bad Egg")
        if not hasattr(self, "_idx"):
            self._idx = {
                "species": smogon.NameIndex(gd.species, valid_sp),
                "items": smogon.NameIndex(gd.items, lambda i, n: n != "???"),
                "moves": smogon.NameIndex(gd.moves, lambda i, n: not n.startswith("---")),
                "abilities": smogon.NameIndex(gd.abilities, lambda i, n: n != "--"),
                "natures": smogon.NameIndex(gd.natures),
            }
        idx = self._idx
        base, battle = smogon.split_species(s["species"] or "")
        sp, form_words, why = smogon.resolve_species(idx["species"], base)
        if sp is None:
            raise ValueError("Species: %s" % why)
        if why:
            notes.append(why)
        pk.species = sp
        p = gd.personal_for(sp, 0)
        form = 0
        if form_words:
            f = smogon.match_form(gd.form_choices(sp), gd.species_name(sp), form_words)
            if f is not None:
                form = f
                notes.append("Set the %s form." % gd.form_name(sp, f))
            else:
                notes.append("'%s' isn't a form this ROM has, so it was imported as %s; set Form by hand if needed."
                             % (base, gd.species_name(sp)))
        if battle:
            notes.append("%s is a battle-only form, so it was imported as %s." % (s["species"], gd.form_name(sp, form)))
        pk.form = form
        p = gd.personal_for(sp, form) or p

        # level / exp
        level = s["level"] or default_level
        pk.exp = exp_for_level(p.growth, max(1, min(100, level)))

        # item
        item = 0
        if s["item"]:
            item, why = idx["items"].find(s["item"])
            if item is None:
                notes.append("Item: %s, so no item was given." % why)
                item = 0
            elif why:
                notes.append("Item: " + why)
        pk.held_item = item

        # ability (+ hidden ability flag)
        species_abils = [a for a in p.abilities]
        if s["ability"]:
            ab, why = idx["abilities"].find(s["ability"])
            if ab is None:
                notes.append("Ability: %s; kept %s." % (why, gd.ability_name(species_abils[0])))
                ab = species_abils[0]
            elif why:
                notes.append("Ability: " + why)
        else:
            ab = species_abils[0]
        if battle and ab not in species_abils:
            notes.append("%s is the %s form's ability; the base Pokémon got %s instead "
                         "(it changes ability when it transforms in battle)."
                         % (gd.ability_name(ab), battle.capitalize(), gd.ability_name(species_abils[0])))
            ab = species_abils[0]
        pk.ability = ab
        pk.hidden_ability = ab == species_abils[2] and ab not in species_abils[:2]

        # nature (Showdown leaves it out for Serious)
        nat, why = idx["natures"].find(s["nature"] or "Serious")
        if nat is None:
            notes.append("Nature: %s; set to Serious." % why)
            nat, _ = idx["natures"].find("Serious")
        pk.nature = nat or 0

        # moves
        for m in range(4):
            mid = 0
            if m < len(s["moves"]):
                mid, why = idx["moves"].find(s["moves"][m])
                if mid is None:
                    notes.append("Move %d: %s, left empty." % (m + 1, why))
                    mid = 0
                elif why:
                    notes.append("Move %d: %s" % (m + 1, why))
            pk.set_move(m, mid)
            pk.set_ppup(m, 0)
            pk.set_pp(m, gd.max_pp(mid))

        # EVs / IVs
        evs, ev_note = smogon.evs_from_set(s["evs"], ev_mode)
        if ev_note:
            notes.append(ev_note)
        for si in range(6):
            pk.set_ev(si, evs[si])
        if s["ivs"]:
            ivs = [s["ivs"].get(si, 31) for si in range(6)]
        elif s["hp_type"] in HP_TYPES:
            ivs = HP_SPREADS[HP_TYPES.index(s["hp_type"])]
            notes.append("IVs set for Hidden Power %s." % s["hp_type"])
        else:
            ivs = [31] * 6
        for si in range(6):
            pk.set_iv(si, ivs[si])

        # nickname, friendship, gender, shiny
        nick = s["nickname"] or gd.species_name(sp)
        pk.nickname = nick[:10]
        pk.is_nicknamed = bool(s["nickname"]) and nick[:10] != gd.species_name(sp)[:10]
        pk.friendship = 255 if s["happiness"] is None else max(0, min(255, s["happiness"]))
        if s["gender"]:
            pk.set_gender(1 if s["gender"] == "F" else 0, p.gender)
        if s["shiny"] and not pk.is_shiny:
            pk.make_shiny()
        elif not s["shiny"] and pk.is_shiny:
            pk.pid ^= 0x10000000
        pk.set_gender_from_ratio(p.gender)
        return pk, notes

    def clear_slot(self):
        i = self.selected_slot()
        pk = self.get_selected_mon()
        if i is None or pk is None or pk.is_empty:
            return
        if not messagebox.askyesno("Clear slot", "Remove %s from this slot?" % self.gd.species_name(pk.species)):
            return
        try:
            self.put_mon(i, None)
        except ValueError as e:
            messagebox.showerror("Can't clear", str(e))
            return
        self.refresh_slots(keep=i)
        self.on_slot_select()
        self.mark("Slot cleared.")

    # ---------------- editor ----------------
    def on_slot_select(self):
        pk = self.get_selected_mon()
        self.show_sprite(pk)
        if pk is None or pk.is_empty:
            self.current = None
            self.info_lbl.config(text="Empty slot. Copy a Pokémon and Paste it here.")
            return
        self.current = self.selected_slot()
        gd = self.gd
        self.w_species.set_id(pk.species, gd.species_name(pk.species))
        self._setw(self.w_nick, pk.nickname)
        p = gd.personal_for(pk.species, pk.form)
        self._setw(self.w_level, level_for_exp(p.growth, pk.exp) if p else 1)
        self.w_nature.set_id(pk.nature, gd.natures[pk.nature] if pk.nature < 25 else "?")
        self.w_ability.set_id(pk.ability, gd.ability_name(pk.ability))
        self.v_hidden.set(pk.hidden_ability)
        self.w_item.set_id(pk.held_item, gd.item_label(pk.held_item) if pk.held_item else "(none)")
        self.w_ball.set_id(pk.ball, gd.balls[pk.ball] if pk.ball < len(gd.balls) else "?")
        self._setw(self.w_friend, pk.friendship)
        self.set_form_choices(pk.species, pk.form)
        self.v_shiny.set(pk.is_shiny)
        self.w_gender.set(GENDER_CHOICES[{"♂": 0, "♀": 1}.get(pk.gender_symbol, 2)])
        self.update_gender_hint(p)
        self.editing_ppups = [pk.get_ppup(i) for i in range(4)]
        for i in range(4):
            self.w_ppups[i].set(str(pk.get_ppup(i)))
        for i in range(4):
            m = pk.get_move(i)
            self.w_moves[i].set_id(m, gd.move_name(m) if m else "(none)")
            self._setw(self.w_pp[i], pk.get_pp(i))
            self.shown_moves[i] = m
            self.update_pp_max(i)
        for di, si in enumerate(STAT_DISPLAY_TO_STORE):
            self._setw(self.w_iv[di], pk.get_iv(si))
            self._setw(self.w_ev[di], pk.get_ev(si))
        self.show_stats(pk)
        self.w_hp_preset.set("")
        self.update_hp_label()
        self.info_lbl.config(text="Gender %s   OT %s   PID %08X%s" % (
            pk.gender_symbol, pk.ot_name, pk.pid, "   EGG" if pk.is_egg else ""))
        self._shown_species = pk.species
        self.preview_sprite()

    def show_stats(self, pk):
        p = self.gd.personal_for(pk.species, pk.form)
        if not p:
            return
        stats = self.gd.calc_stats(pk, level_for_exp(p.growth, pk.exp))
        for di, si in enumerate(STAT_DISPLAY_TO_STORE):
            self.stat_lbls[di].config(text=str(stats[si]))

    def apply_hp_preset(self):
        t = HP_TYPES.index(self.w_hp_preset.get())
        ivs = HP_SPREADS[t]
        for di, si in enumerate(STAT_DISPLAY_TO_STORE):
            self._setw(self.w_iv[di], ivs[si])
        self.update_hp_label()
        self.status.set("IVs set for Hidden Power %s. Click Apply to keep them." % HP_TYPES[t])

    def update_hp_label(self):
        try:
            ivs = [0] * 6
            for di, si in enumerate(STAT_DISPLAY_TO_STORE):
                ivs[si] = max(0, min(31, int(self.w_iv[di].get())))
        except ValueError:
            self.hp_now_lbl.config(text="")
            return
        t, power = hidden_power(ivs)
        self.hp_now_lbl.config(text="Current: %s (%d)" % (HP_TYPES[t], power))

    def update_gender_hint(self, p):
        if p is None:
            return
        fixed = {0: "This species is always male", 254: "This species is always female",
                 255: "This species is genderless"}.get(p.gender, "")
        self.gender_hint.config(text=fixed)

    def _ppups(self, i):
        try:
            return max(0, min(3, int(self.w_ppups[i].get())))
        except ValueError:
            return 0

    def _pp_max_for(self, i, move):
        return self.gd.max_pp(move, self._ppups(i))

    def on_ppups_changed(self, i):
        """New PP Ups: if PP was full (or is now too high), make it the new max."""
        try:
            m = self.w_moves[i].get_id()
        except ValueError:
            return
        if not m:
            self.w_ppups[i].set("0")
        old_max = self.gd.max_pp(m, self.editing_ppups[i])
        new_max = self._pp_max_for(i, m)
        try:
            pp = int(self.w_pp[i].get())
        except ValueError:
            pp = old_max
        if pp >= old_max or pp > new_max:
            self._setw(self.w_pp[i], new_max)
        self.editing_ppups[i] = self._ppups(i)
        self.update_pp_max(i)

    def max_ppups(self):
        for i in range(4):
            try:
                m = self.w_moves[i].get_id()
            except ValueError:
                continue
            if m:
                self.w_ppups[i].set("3")
                self.on_ppups_changed(i)
                self._setw(self.w_pp[i], self._pp_max_for(i, m))
        self.status.set("PP Ups set to 3 and PP filled. Click Apply to keep them.")

    def update_pp_max(self, i):
        try:
            m = self.w_moves[i].get_id()
        except ValueError:
            self.pp_max_lbls[i].config(text="")
            return
        mx = self._pp_max_for(i, m)
        legal = getattr(self, "legal_moves", None)
        if not m:
            self.pp_max_lbls[i].config(text="")
        elif legal is None:
            self.pp_max_lbls[i].config(text="/ %d" % mx)
        elif m in legal:
            self.pp_max_lbls[i].config(text="/ %d   ✓ %s" % (mx, legal[m]), foreground="#2e7d32")
        else:
            tm = self.gd.unchecked_tm(m)
            self.pp_max_lbls[i].config(text="/ %d   %s" % (mx, "? only if it can use %s" % tm if tm else "⚠ not normally learnable"),
                                       foreground="#8a6d00" if tm else "#b35c00")
        self.w_pp[i].config(to=max(mx, 0))

    def on_move_changed(self, i):
        """When a move slot gets a different move, set its PP to that move's max (like the game does)."""
        try:
            m = self.w_moves[i].get_id()
        except ValueError:
            return
        if m != self.shown_moves[i]:
            self.editing_ppups[i] = 0  # the game resets PP Ups when a move is replaced
            self.w_ppups[i].set("0")
            self.shown_moves[i] = m
            self._setw(self.w_pp[i], self.gd.max_pp(m))
        self.update_pp_max(i)

    def refill_pp(self):
        for i in range(4):
            try:
                m = self.w_moves[i].get_id()
            except ValueError:
                continue
            self.on_move_changed(i)
            self._setw(self.w_pp[i], self._pp_max_for(i, m))

    def apply_mon(self):
        i = self.current
        pk = self.get_selected_mon() if i is not None else None
        if pk is None or pk.is_empty:
            messagebox.showinfo("Nothing selected", "Select a Pokémon first.")
            return
        pk = pk.copy()
        gd = self.gd
        try:
            old_species = pk.species
            species = self.w_species.get_id()
            pk.species = species
            pk.form = self.get_form()
            p = gd.personal_for(species, pk.form)
            if p is None:
                raise ValueError("No species data for #%d" % species)
            level = self._int(self.w_level, 1, 100, "Level")
            old_level = level_for_exp(gd.personal_for(old_species, pk.form).growth, pk.exp) \
                if gd.personal_for(old_species, pk.form) else None
            if level != old_level:  # only ask about the cap when the level is being changed
                level = self.check_level_cap(level, gd.species_name(species))
                if level is None:
                    return
                self._setw(self.w_level, level)
            if level_for_exp(p.growth, pk.exp) != level or species != old_species:
                pk.exp = exp_for_level(p.growth, level)
            nick = self.w_nick.get()
            if not pk.is_nicknamed and (nick == gd.species_name(old_species) or not nick):
                nick = gd.species_name(species)
            pk.nickname = nick[:10]
            pk.is_nicknamed = nick[:10] != gd.species_name(species)[:10]
            pk.nature = self.w_nature.get_id()
            pk.ability = self.w_ability.get_id()
            pk.hidden_ability = self.v_hidden.get()
            pk.held_item = self.w_item.get_id()
            pk.ball = self.w_ball.get_id()
            pk.friendship = self._int(self.w_friend, 0, 255, "Friendship")
            for m in range(4):
                move = self.w_moves[m].get_id()
                pp = self._int(self.w_pp[m], 0, 99, "PP")
                ups = self._ppups(m) if move else 0
                if move != pk.get_move(m) and move != self.shown_moves[m]:
                    pp = gd.max_pp(move, ups)  # a new move starts with full PP
                pk.set_ppup(m, ups)
                pp = min(pp, gd.max_pp(move, ups))  # never above the move's max
                pk.set_move(m, move)
                pk.set_pp(m, pp)
            ev_total = 0
            for di, si in enumerate(STAT_DISPLAY_TO_STORE):
                pk.set_iv(si, self._int(self.w_iv[di], 0, 31, STAT_LABELS[di] + " IV"))
                ev = self._int(self.w_ev[di], 0, 255, STAT_LABELS[di] + " EV")
                pk.set_ev(si, ev)
                ev_total += ev
            if ev_total > 510 and not messagebox.askyesno("EVs", "EV total is %d (normal max is 510). Keep it?" % ev_total):
                return
            want = GENDER_CHOICES.index(self.w_gender.get()) if self.w_gender.get() in GENDER_CHOICES else 2
            if want < 2:
                pk.set_gender(want, p.gender)  # before shiny: it may rewrite the PID's low byte
            if self.v_shiny.get() and not pk.is_shiny:
                pk.make_shiny()
            elif not self.v_shiny.get() and pk.is_shiny:
                pk.pid = pk.pid ^ 0x10000000  # breaks the shiny match without touching nature-relevant low bits
            pk.set_gender_from_ratio(p.gender)
        except ValueError as e:
            messagebox.showerror("Can't apply", str(e))
            return
        self.put_mon(i, pk)
        self.refresh_slots(keep=i)
        self.on_slot_select()
        self.mark("Updated %s." % gd.species_name(pk.species))

    # ---------------- bag ----------------
    def item_icon(self, item):
        if item not in self._bag_icons:
            self._bag_icons[item] = self._photo(self.gd.item_icon_png(item)) or self.blank_icon
        return self._bag_icons[item]

    def refresh_bag(self, keep=None):
        self.bag_tree.delete(*self.bag_tree.get_children())
        if not self.save:
            return
        flt = self.v_bag_filter.get().strip().lower()
        for n, (item, qty) in enumerate(self.save.get_pocket(self.pocket.current())):
            label = self.gd.item_label(item)
            if flt and flt not in label.lower():
                continue
            self.bag_tree.insert("", "end", iid=str(n), text="  " + label, image=self.item_icon(item), values=(qty,))
        if keep is not None and self.bag_tree.exists(str(keep)):
            self.bag_tree.selection_set(str(keep))
            self.bag_tree.see(str(keep))
        else:
            self.show_bag_item_info(0)

    def on_bag_select(self):
        sel = self.bag_tree.selection()
        if not sel:
            self.show_bag_item_info(0)
            return
        item, qty = self.save.get_pocket(self.pocket.current())[int(sel[0])]
        self._setw(self.w_bag_qty, qty)
        self.show_bag_item_info(item)

    def item_desc_text(self, item):
        return self.gd.item_desc[item].replace("\n", " ") if 0 < item < len(self.gd.item_desc) else ""

    def show_bag_item_info(self, item):
        self.bag_icon_lbl.config(image=self.item_icon(item) if item else self.blank_icon)
        self.bag_item_name.config(text=self.gd.item_label(item) if item else "Select an item in the list")
        self.bag_desc.config(text=self.item_desc_text(item))

    def bag_sort(self, how):
        """Reorder the pocket in the save: A-Z (numbers in names sort naturally) or by quantity."""
        if not self.save:
            return
        p = self.pocket.current()
        items = self.save.get_pocket(p)
        if how == "name":
            items.sort(key=lambda it: natural_key(self.gd.item_label(it[0])))
        else:
            items.sort(key=lambda it: (-it[1], natural_key(self.gd.item_label(it[0]))))
        self.save.set_pocket(p, items)
        self.refresh_bag()
        self.mark("%s pocket sorted %s." % (POCKETS[p][0], "A–Z" if how == "name" else "by quantity"))

    def _bag_edit(self, fn):
        if not self.save:
            return
        p = self.pocket.current()
        items = self.save.get_pocket(p)
        try:
            keep = fn(items)
        except ValueError as e:
            messagebox.showerror("Bag", str(e))
            return
        if len(items) > POCKETS[p][2]:
            messagebox.showerror("Bag", "This pocket is full.")
            return
        self.save.set_pocket(p, items)
        self.refresh_bag(keep)
        self.mark("Bag updated.")

    def bag_update(self):
        sel = self.bag_tree.selection()
        if not sel:
            return

        def fn(items):
            items[int(sel[0])][1] = self._int(self.w_bag_qty, 1, POCKETS[self.pocket.current()][3], "Quantity")
            return int(sel[0])
        self._bag_edit(fn)

    def pocket_of(self, item):
        ip = getattr(self.gd, "item_pocket", [])
        return ip[item] if item < len(ip) else 0

    def bag_give(self, item, qty):
        """Add qty of item to its pocket (topping up an existing stack, capped at the pocket max).
        Returns (pocket, new quantity). Raises ValueError if the pocket is full."""
        p = self.pocket_of(item)
        name, _, slots, maxq = POCKETS[p]
        items = self.save.get_pocket(p)
        for it in items:
            if it[0] == item:
                it[1] = min(maxq, it[1] + qty)
                new = it[1]
                break
        else:
            if len(items) >= slots:
                raise ValueError("The %s pocket is full (%d items)." % (name, slots))
            new = min(maxq, qty)
            items.append([item, new])
        self.save.set_pocket(p, items)
        return p, new

    def add_items_dialog(self):
        if not self.save:
            messagebox.showinfo("Bag", "Open a save first.")
            return
        AddItemsDialog(self)

    def bag_remove(self):
        sel = self.bag_tree.selection()
        if not sel:
            return

        def fn(items):
            del items[int(sel[0])]
            return None
        self._bag_edit(fn)


if __name__ == "__main__":
    App().mainloop()
