"""Name lists and species data pulled from the Boundless Black 2 ROM."""
import os
import re
import struct
from rom import NDSRom, parse_gen5_text
from form_names import FORM_NAMES
from gfx import parse_nclr, parse_ncgr, assemble_96, to_png

TEXT_NARC = "a/0/0/2"
TXT_SPECIES, TXT_MOVES, TXT_ABILITIES, TXT_ITEMS, TXT_NATURES = 90, 403, 374, 64, 27
PERSONAL_NARC = "a/0/1/6"
MOVES_NARC = "a/0/2/1"
TXT_ITEM_DESC, TXT_MOVE_DESC = 63, 402
ITEM_ICON_NARC = "a/0/2/5"  # item icons: (RGCN, RLCN) pairs
ITEM_DATA_NARC = "a/0/2/4"  # 36-byte item records
LEVELUP_NARC = "a/0/1/8"    # per personal index: (u16 move, u16 level) ... ffff ffff
EVO_NARC = "a/0/1/9"        # per species: 7 x (u16 method, u16 param, u16 target)
EGG_NARC = "a/1/2/4"        # per species: u16 count, u16 moves
TUTOR_OVERLAY = 36          # move tutor table: 12-byte entries, Humilau/Driftveil/Nacrene/Lentimas
# Personal data 0x28: 101 TM/HM bits. In this hack bits 0-94 are TM01-TM95 and 95-100 HM01-HM06.
# TM96 on and HM07 have no bits (v1.1.0 keeps their moves in a code table, read below); the ones
# that teach tutor moves follow the tutor bits.
SPECIAL_TUTORS = ["Grass Pledge", "Fire Pledge", "Water Pledge", "Frenzy Plant", "Blast Burn",
                  "Hydro Cannon", "Draco Meteor"]  # personal 0x38 bits
ITEM_POCKET_MAP = {0: 0, 1: 3, 2: 2, 3: 4, 4: 1}  # ROM pocket id -> save5.POCKETS index
# The hack's new items (639+) use new icon files in item order starting at 1029. That
# holds through item 823; the named items after it (G-stones, costumes, TM120+...) follow in order.
NEW_ITEM_FIRST, NEW_ITEM_LAST, NEW_ICON_FIRST = 639, 823, 1029
VANILLA_FORM_FIRST_BLOCK = 685  # Unown B... (vanilla forms; personal 0x1E is the index)
FORM_SPRITE_FIRST_BLOCK = 1127  # first form block (after the last species, 1126)
UNOWN, ARCEUS, ARCEUS_TYPE_FORMS = 201, 493, 16
REGION_ADJECTIVES = {"alola": "Alolan", "alolan": "Alolan", "galar": "Galarian", "galarian": "Galarian",
                     "hisui": "Hisuian", "hisuian": "Hisuian", "paldea": "Paldean", "paldean": "Paldean"}
# Personal entries 685-709 are the original game's alternate forms; the hack's species run
# 710-1221 and its alternate forms start at 1222.
VANILLA_FORMS_FIRST, HACK_SPECIES_FIRST, HACK_FORMS_FIRST = 685, 710, 1222
SPRITE_NARC = "a/0/0/4"  # battle sprites: 20 files per species (0 front, 1 female front, 18/19 palettes)
ICON_NARC = "a/0/0/7"    # party icons: 0 = palettes, then 2 files per species from index 8

# Gen 5 stores the ball as a small index; map it to item ids for naming.
BALL_ITEM_IDS = [0] + list(range(1, 17)) + list(range(492, 500)) + [576]

NATURE_EFFECTS = {}  # nature -> (boosted stat index, lowered stat index) in Atk,Def,Spe,SpA,SpD order
_order = ["Atk", "Def", "Spe", "SpA", "SpD"]
# natures are laid out by (up = n // 5, down = n % 5) in Atk, Def, Spe, SpA, SpD order
for n in range(25):
    NATURE_EFFECTS[n] = (n // 5, n % 5)


class Personal:
    def __init__(self, raw):
        self.raw = raw
        self.base = list(raw[0:6])  # HP, Atk, Def, Spe, SpA, SpD
        self.gender = raw[0x12]
        self.growth = raw[0x15]
        self.form_index = struct.unpack_from("<H", raw, 0x1C)[0]
        self.form_count = raw[0x20]
        lo = list(raw[0x18:0x1B])
        hi = [0, 0, 0]
        if raw[0x39:0x3B] == b"B2":  # hack extension for abilities > 255: one flag byte per slot at 0x35-0x37
            hi = [raw[0x35 + k] & 1 for k in range(3)]
        self.abilities = [lo[k] | (hi[k] << 8) for k in range(3)]


def exp_for_level(growth, n):
    if n <= 1:
        return 0
    c = n ** 3
    if growth == 0:
        return c
    if growth == 1:  # erratic
        if n < 50:
            return c * (100 - n) // 50
        if n < 68:
            return c * (150 - n) // 100
        if n < 98:
            return c * ((1911 - 10 * n) // 3) // 500
        return c * (160 - n) // 100
    if growth == 2:  # fluctuating
        if n < 15:
            return c * ((n + 1) // 3 + 24) // 50
        if n < 36:
            return c * (n + 14) // 50
        return c * (n // 2 + 32) // 50
    if growth == 3:  # medium slow
        return max(0, 6 * c // 5 - 15 * n * n + 100 * n - 140)
    if growth == 4:
        return 4 * c // 5
    if growth == 5:
        return 5 * c // 4
    return c


def level_for_exp(growth, exp):
    lv = 1
    while lv < 100 and exp_for_level(growth, lv + 1) <= exp:
        lv += 1
    return lv


class GameData:
    def __init__(self, rom_path):
        rom = NDSRom(rom_path)
        try:
            texts = rom.narc(TEXT_NARC)
            self.species = parse_gen5_text(texts[TXT_SPECIES])
            self.moves = parse_gen5_text(texts[TXT_MOVES])
            self.abilities = parse_gen5_text(texts[TXT_ABILITIES])
            self.items = parse_gen5_text(texts[TXT_ITEMS])
            self.natures = parse_gen5_text(texts[TXT_NATURES])[:25]
            self.personal = [Personal(p) for p in rom.narc(PERSONAL_NARC)]
            self.move_pp = [m[5] if len(m) > 5 else 0 for m in rom.narc(MOVES_NARC)]
            self.item_desc = parse_gen5_text(texts[TXT_ITEM_DESC])
            self.move_desc = parse_gen5_text(texts[TXT_MOVE_DESC])
            move_data = rom.narc(MOVES_NARC)
            self.move_type = [m[0] if m else 0 for m in move_data]
            self.move_power = [m[3] if len(m) > 3 else 0 for m in move_data]
            try:  # bag pocket of each item (bits 7-10 of u16 at 0x08), as an index into save5.POCKETS
                self.item_pocket = [ITEM_POCKET_MAP.get((struct.unpack_from("<H", d, 8)[0] >> 7) & 0xF, 0)
                                    if len(d) >= 10 else 0 for d in rom.narc(ITEM_DATA_NARC)]
            except Exception:
                self.item_pocket = []
            try:
                self._load_learnsets(rom)
            except Exception:
                self.levelup, self.evos, self.egg, self.tutor_groups = [], [], [], [[], [], [], []]
            try:
                self.item_icon_files = rom.narc(ITEM_ICON_NARC)
            except Exception:
                self.item_icon_files = None
            try:
                self._load_code_tables(rom.arm9())
            except Exception:
                self.tm_moves, self.item_icon_table = getattr(self, "tm_moves", {}), []
                self.stones = getattr(self, "stones", set())
            try:
                self.sprite_files = rom.narc(SPRITE_NARC)
                self.icon_files = rom.narc(ICON_NARC)
                self.icon_pals = parse_nclr(self.icon_files[0])
            except Exception:
                self.sprite_files = self.icon_files = self.icon_pals = None
        finally:
            rom.close()
        self.balls = [self.item_name(i) if i else "(none)" for i in BALL_ITEM_IDS]
        self._gfx_cache = {}

    # ---------- TMs & item icons (tables inside the ARM9 code) ----------
    def _load_code_tables(self, arm9):
        import difflib
        mv = {n: i for i, n in reversed(list(enumerate(self.moves)))}
        hm = struct.pack("<6H", *[mv[x] for x in ("Cut", "Fly", "Surf", "Strength", "Waterfall", "Dive")])
        hm_off = arm9.find(hm)
        tm_off = hm_off - 92 * 2
        table = struct.unpack_from("<101H", arm9, tm_off)  # TM01-92, HM01-06, TM93-95
        tm = {}
        norm = lambda s: re.sub(r"\s+", " ", s or "").strip()
        by_desc = {}
        power = lambda i: self.move_power[i] if i < len(self.move_power) else 0
        for i, d in enumerate(self.move_desc):
            if i and d:
                k = norm(d)
                # moves sharing a description (Absorb/Mega Drain/Giga Drain): keep the strongest
                if k not in by_desc or power(i) > power(by_desc[k]):
                    by_desc[k] = i
        descs = list(by_desc)
        for it, name in enumerate(self.items):
            m = re.match(r"^(TM|HM)(\d+)$", name or "")
            if not m:
                continue
            num, hmflag = int(m.group(2)), m.group(1) == "HM"
            idx = None
            if hmflag and num <= 6:
                idx = 92 + num - 1
            elif not hmflag and num <= 92:
                idx = num - 1
            elif not hmflag and num <= 95:
                idx = 98 + num - 93
            if idx is not None:
                tm[it] = table[idx]
                continue
            # TMs the hack added: the item description is the move's description
            d = norm(self.item_desc[it]) if it < len(self.item_desc) else ""
            if d in by_desc:
                tm[it] = by_desc[d]
            else:
                close = difflib.get_close_matches(d, descs, n=1, cutoff=0.8)
                if close:
                    tm[it] = by_desc[close[0]]
        # v1.1.0+: the game's own table for TM96 on: (u16 index, u16 item, u16 move, u16 TM/HM number)
        first = next((i for i, n in enumerate(self.items) if n == "TM96"), None)
        if first is not None:
            for o in range(0, len(arm9) - 8, 2):
                if struct.unpack_from("<H", arm9, o)[0] == first and struct.unpack_from("<H", arm9, o + 4)[0] == 96:
                    while o + 8 <= len(arm9):
                        it, mvid, num, _ = struct.unpack_from("<4H", arm9, o)
                        if not (0 < it < len(self.items) and 0 < mvid < len(self.moves)
                                and re.match(r"^(TM|HM)0*%d$" % num, self.items[it] or "")):
                            break
                        tm[it] = mvid
                        o += 8
                    break
        self.tm_moves = tm
        # Mega Stone / Orb / G-Max stone -> species table, (u16 item, u16 species) pairs
        self.stones = set()  # (item, species) pairs; a stone can serve several species
        so = arm9.find(struct.pack("<4H", 534, 383, 535, 382))
        if so >= 0:
            while so + 4 <= len(arm9):
                it, sp = struct.unpack_from("<HH", arm9, so)
                if not (0 < it < len(self.items) and 0 < sp < len(self.species)):
                    break
                self.stones.add((it, sp))
                so += 4
        # item icon table: (u16 gfx, u16 pal) per item, right after the TM table
        off = tm_off + 101 * 2
        off += (-off) % 4
        if struct.unpack_from("<2H", arm9, off + 4) != (2, 3):
            off = arm9.find(struct.pack("<6H", 2, 3, 4, 5, 6, 7)) - 4
        n = NEW_ITEM_FIRST
        self.item_icon_table = [struct.unpack_from("<2H", arm9, off + 4 * i) for i in range(n)]

    # ---------- learnsets ----------
    def _load_learnsets(self, rom):
        self.levelup = []
        for d in rom.narc(LEVELUP_NARC):
            out = []
            for k in range(0, len(d) - 3, 4):
                mv, lv = struct.unpack_from("<HH", d, k)
                if mv == 0xFFFF:
                    break
                out.append((mv, lv))
            self.levelup.append(out)
        self.evos = [[struct.unpack_from("<3H", d, k * 6) for k in range(len(d) // 6)] for d in rom.narc(EVO_NARC)]
        self.egg = []
        for d in rom.narc(EGG_NARC):
            n = struct.unpack_from("<H", d, 0)[0] if len(d) >= 2 else 0
            self.egg.append(list(struct.unpack_from("<%dH" % n, d, 2)) if n and len(d) >= 2 + 2 * n else [])
        self.tutor_groups = self.find_tutor_groups(rom.overlay(TUTOR_OVERLAY), self.moves)

    @staticmethod
    def find_tutor_groups(ov, moves):
        """Tutor moves in personal-bit order: [Driftveil 15, Lentimas 17, Humilau 13, Nacrene 15].
        The overlay table lists Humilau, Driftveil, Nacrene, Lentimas (12-byte entries, move first)."""
        mv = {n: i for i, n in reversed(list(enumerate(moves)))}
        pat = struct.pack("<H", mv["Bug Bite"])
        j = ov.find(pat)
        while j >= 0:
            if struct.unpack_from("<H", ov, j + 12)[0] == mv["Covet"] and j >= 13 * 12:
                base = j - 13 * 12
                t = [struct.unpack_from("<H", ov, base + k * 12)[0] for k in range(60)]
                return [t[13:28], t[43:60], t[0:13], t[28:43]]
            j = ov.find(pat, j + 1)
        return [[], [], [], []]

    def personal_index(self, species, form=0):
        p = self.personal[species] if species < len(self.personal) else None
        if p and form and p.form_index and form < p.form_count:
            return p.form_index + form - 1
        return species

    def _tm_label_moves(self):
        if not hasattr(self, "_tmlab"):
            self._tmlab = {self.items[it]: m for it, m in self.tm_moves.items()}
        return self._tmlab

    def _own_sources(self, species, form):
        """[(move, note)] a species/form learns itself: level-up, TM/HM, tutors."""
        out = []
        pi = self.personal_index(species, form)
        for mv, lv in (self.levelup[pi] if pi < len(self.levelup) else []):
            out.append((mv, "Lv %d" % lv if lv > 1 else "Lv 1"))
        p = self.personal[pi] if pi < len(self.personal) else None
        if p is None:
            return out
        raw, tml = p.raw, self._tm_label_moves()
        for i in range(101):
            if raw[0x28 + i // 8] >> (i % 8) & 1:
                lab = "TM%02d" % (i + 1) if i < 95 else "HM%02d" % (i - 94)
                if lab in tml:
                    out.append((tml[lab], lab))
        tutor_tm = {m: lab for lab, m in tml.items() if lab.startswith("TM") and int(lab[2:]) > 95}
        for gi, group in enumerate(self.tutor_groups):
            w = struct.unpack_from("<I", raw, 0x3C + gi * 4)[0]
            for k, m in enumerate(group):
                if w >> k & 1:
                    out.append((m, tutor_tm.get(m, "Tutor")))
        mvidx = {n: i for i, n in reversed(list(enumerate(self.moves)))}
        for k, name in enumerate(SPECIAL_TUTORS):
            if raw[0x38] >> k & 1 and name in mvidx:
                out.append((mvidx[name], "Tutor"))
        return out

    def unchecked_tm(self, move):
        """'TM128' etc. when `move` is taught by a TM whose compatibility the editor can't read
        (TM96 on and HM07, which have no bits in the stat records), else None."""
        for it, m in self.tm_moves.items():
            name = self.items[it]
            if m == move and (name.startswith("HM") and int(name[2:]) > 6 or name.startswith("TM") and int(name[2:]) > 95):
                return name
        return None

    def prevos(self, species):
        """Pre-evolutions, nearest first (e.g. Raichu -> [Pikachu, Pichu])."""
        if not hasattr(self, "_prevo"):
            self._prevo = {}
            for s, evs in enumerate(self.evos):
                for method, _, target in evs:
                    if method and target and target not in self._prevo and target != s:
                        self._prevo[target] = s
        out, s = [], species
        while s in self._prevo and len(out) < 4:
            s = self._prevo[s]
            out.append(s)
        return out

    def learnable(self, species, form=0):
        """{move: note} for moves this Pokemon can normally have: level-up, TM/HM, tutors,
        egg moves, and what its pre-evolutions learn."""
        key = ("learn", species, form)
        if key in self._gfx_cache:
            return self._gfx_cache[key]
        notes = {}

        def add(mv, note):
            if mv and mv < len(self.moves):
                notes.setdefault(mv, [])
                if note not in notes[mv]:
                    notes[mv].append(note)
        for mv, note in self._own_sources(species, form):
            add(mv, note)
        chain = self.prevos(species)
        for pre in chain:
            for mv, note in self._own_sources(pre, 0):
                if note.startswith("Lv"):
                    add(mv, "%s (as %s)" % (note, self.species_name(pre)))
        for s in [species] + chain:  # since v1.1.0 evolved Pokemon have egg moves of their own
            for mv in (self.egg[s] if s < len(self.egg) else []):
                add(mv, "Egg")
        out = {mv: " · ".join(v[:2]) for mv, v in notes.items()}
        self._gfx_cache[key] = out
        return out

    def legal_abilities(self, species, form=0):
        """[(ability, 'Ability 1' / 'Ability 2' / 'Hidden ability')] for this species/form."""
        p = self.personal_for(species, form)
        if p is None:
            return []
        out = []
        for a, lab in zip(p.abilities, ("Ability 1", "Ability 2", "Hidden ability")):
            if a and all(a != x for x, _ in out):
                out.append((a, lab))
        return out

    def item_label(self, i):
        """Item name, with the move for TMs/HMs (e.g. 'TM21 Frustration')."""
        name = self.item_name(i)
        mv = self.tm_moves.get(i) if hasattr(self, "tm_moves") else None
        return "%s %s" % (name, self.move_name(mv)) if mv else name

    def _item_icon_files(self, item):
        if item < NEW_ITEM_FIRST and item < len(self.item_icon_table):
            return self.item_icon_table[item]
        if NEW_ITEM_FIRST <= item <= NEW_ITEM_LAST:
            g = NEW_ICON_FIRST + 2 * (item - NEW_ITEM_FIRST)
            return g, g + 1
        if item > NEW_ITEM_LAST:  # later items: their icons follow, in item order, for items that have names
            later = getattr(self, "_later_items", None)
            if later is None:
                later = self._later_items = {it: k for k, it in enumerate(
                    i for i in range(NEW_ITEM_LAST + 1, len(self.items)) if self.items[i] not in ("", "???"))}
            if item in later:
                g = NEW_ICON_FIRST + 2 * (NEW_ITEM_LAST + 1 - NEW_ITEM_FIRST + later[item])
                if self.item_icon_files and g + 1 < len(self.item_icon_files):
                    return g, g + 1
        mv = self.tm_moves.get(item)
        if mv is not None:  # hack-added TM/HM: borrow a vanilla TM disc of the same type
            t = self.move_type[mv] if mv < len(self.move_type) else 0
            for want in (t, 0):  # same type, else a Normal-type disc (e.g. Fairy has none in Gen 5)
                for it, m in self.tm_moves.items():
                    if it < NEW_ITEM_FIRST and self.move_type[m] == want:
                        return self.item_icon_table[it]
        return None

    def item_icon_png(self, item):
        key = ("item", item)
        if key in self._gfx_cache:
            return self._gfx_cache[key]
        png = None
        try:
            files = self._item_icon_files(item) if item else None
            if files and self.item_icon_files:
                g, p = files
                if self.item_icon_files[g][:4] == b"RGCN" and self.item_icon_files[p][:4] == b"RLCN":
                    w, h, px = parse_ncgr(self.item_icon_files[g], 32)
                    png = to_png(w, h, px[:w * h], parse_nclr(self.item_icon_files[p])[0], 1)
        except Exception:
            png = None
        self._gfx_cache[key] = png
        return png

    def mega_form(self, species, item):
        """(form, kind) the held item turns this species into in battle, or None.
        In this hack Mega, Primal and G-Max forms all have base stats 100 above the
        normal form; a species' stones map to those forms in item order."""
        if (item, species) not in self.stones or species >= len(self.personal):
            return None
        if sum(1 for i, _ in self.stones if i == item) > 1:  # e.g. Booster Energy: not a form changer
            return None
        p = self.personal[species]
        base = sum(p.base)
        stones = sorted(i for i, sp in self.stones if sp == species)
        forms = []
        for f in range(1, p.form_count):
            q = self.personal_for(species, f)
            if q is not None and q is not p and sum(q.base) == base + 100:
                forms.append(f)
        k = stones.index(item)
        if k < len(forms):
            form = forms[k]
        else:  # e.g. Pikachu: no +100 form, use its strongest form
            cands = [(sum(self.personal_for(species, f).base), f) for f in range(1, p.form_count)
                     if self.personal_for(species, f) is not None]
            if not cands:
                return None
            form = max(cands)[1]
        name = self.item_name(item)
        kind = "Gigantamax" if name.endswith(" G") else "Primal" if name.endswith("Orb") else "Mega"
        return form, kind

    # ---------- graphics ----------
    # Sprite/icon "blocks" follow the species list, except that Boundless Black 2 put its
    # new species (internal #710+) after the vanilla extras, 41 blocks further on, and
    # inserted 45 extra palette files into the sprite archive just before them.
    @staticmethod
    def _gfx_block(species):
        if 1 <= species < 650:
            return species
        if species >= 710:
            return species + 41
        return None

    def _sprite_file(self, block):
        return 20 * block + (45 if block >= 751 else 0)

    def form_count(self, species):
        """How many forms (including the normal one) this species has."""
        if not 0 < species < len(self.personal) or (VANILLA_FORMS_FIRST <= species < HACK_SPECIES_FIRST)                 or species >= HACK_FORMS_FIRST:
            return 1
        return max(1, self.personal[species].form_count)

    def form_name(self, species, form):
        if not form:
            return self.species_name(species)
        return FORM_NAMES.get("%d-%d" % (species, form), "Form %d" % form)

    def regional_form(self, species, region):
        """Form number of e.g. the Hisuian form (region 'hisui' / 'hisuian'), or None."""
        adj = REGION_ADJECTIVES.get(region.lower(), "")
        for f, name in self.form_choices(species)[1:]:
            if adj and name.startswith(adj):
                return f
        return None

    def form_choices(self, species):
        """[(form, name)] for every form this species has; [(0, name)] when it has none."""
        return [(f, self.form_name(species, f)) for f in range(self.form_count(species))]

    def species_ids(self):
        """Personal indices that are species (not alternate-form entries or blank slots)."""
        n = len(self.personal)
        return [sp for sp in range(1, min(n, HACK_FORMS_FIRST))
                if sp < VANILLA_FORMS_FIRST or sp >= HACK_SPECIES_FIRST]

    def _vanilla_form_counts(self):
        """{species: (first form-sprite no., count)} for the original Black 2 forms. Personal 0x1E
        numbers them (Unown is 0); a species owns the numbers up to the next species' first."""
        starts = {}
        for sp in self.species_ids():
            fs = struct.unpack_from("<H", self.personal[sp].raw, 0x1E)[0]
            if fs or sp == UNOWN:
                starts[sp] = fs
        order = sorted(starts.items(), key=lambda kv: kv[1])
        out = {}
        for k, (sp, fs) in enumerate(order):
            end = order[k + 1][1] if k + 1 < len(order) else 751 - VANILLA_FORM_FIRST_BLOCK
            out[sp] = (fs, end - fs)
        return out

    def _build_form_blocks(self):
        """{(species, form): sprite block}. The hack's form sprites start at block 1127 and follow
        its form personal entries in order, except forms that have no sprite of their own:
        Arceus's 16 type forms (recoloured in game) and forms the original game already drew
        (e.g. Blue-Striped Basculin, Zen Darmanitan)."""
        table = {}
        vanilla = self._vanilla_form_counts()
        for sp, (fs, n) in vanilla.items():
            for f in range(1, min(n + 1, self.personal[sp].form_count)):
                table[(sp, f)] = VANILLA_FORM_FIRST_BLOCK + fs + f - 1
        hack = sorted((self.personal[sp].form_index, sp) for sp in self.species_ids()
                      if self.personal[sp].form_index >= HACK_FORMS_FIRST and self.personal[sp].form_count > 1)
        b = FORM_SPRITE_FIRST_BLOCK
        for _, sp in hack:
            done = vanilla.get(sp, (0, 0))[1]
            for f in range(1, self.personal[sp].form_count):
                if f <= done or (sp == ARCEUS and f <= ARCEUS_TYPE_FORMS):
                    continue
                table[(sp, f)] = b
                b += 1
        n_files = len(self.sprite_files or [])
        return {k: v for k, v in table.items() if self._sprite_file(v) + 19 < n_files}

    def _form_block(self, species, form):
        """Sprite block for an alternate form (Mega, G-Max, regional...), or None."""
        if not form:
            return None
        if getattr(self, "_form_blocks", None) is None:
            self._form_blocks = self._build_form_blocks()
        return self._form_blocks.get((species, form))

    def sprite_png(self, species, shiny=False, female=False, scale=2, form=0):
        """PNG bytes of the front battle sprite, or None. Falls back to the base form."""
        key = ("s", species, shiny, female, scale, form)
        if key in self._gfx_cache:
            return self._gfx_cache[key]
        png = None
        try:
            b = self._form_block(species, form) or self._gfx_block(species)
            if b is not None and self.sprite_files:
                f = self._sprite_file(b)
                img = self.sprite_files[f + 1] if female and self.sprite_files[f + 1] else self.sprite_files[f]
                w, h, px = assemble_96(img)
                pal = parse_nclr(self.sprite_files[f + (19 if shiny else 18)])[0]
                png = to_png(w, h, px, pal, scale)
        except Exception:
            png = None
        self._gfx_cache[key] = png
        return png

    def icon_png(self, species, female=False):
        """PNG bytes of the 32x32 party icon (first frame), or None."""
        key = ("i", species, female)
        if key in self._gfx_cache:
            return self._gfx_cache[key]
        png = None
        try:
            b = self._gfx_block(species)
            if b is not None and self.icon_files:
                idx = 8 + 2 * b
                data = self.icon_files[idx + 1] if female and self.icon_files[idx + 1] else self.icon_files[idx]
                _, _, px = parse_ncgr(data, 32)
                px = px[:32 * 32]
                pal = self.icon_pals[self._icon_palette(b, px)]
                png = to_png(32, 32, px, pal, 1)
        except Exception:
            png = None
        self._gfx_cache[key] = png
        return png

    def _icon_palette(self, block, px):
        """The game keeps the icon palette number in a table we haven't located, so pick
        the icon palette whose colours best match the species' battle-sprite palette."""
        try:
            spal = parse_nclr(self.sprite_files[self._sprite_file(block) + 18])[0][1:]
        except Exception:
            return 0
        counts = {}
        for v in px:
            if v:
                counts[v] = counts.get(v, 0) + 1
        best, best_k = None, 0
        for k, pal in enumerate(self.icon_pals):
            score = 0
            for v, n in counts.items():
                r, g, b = pal[v]
                score += n * min((r - R) ** 2 + (g - G) ** 2 + (b - B) ** 2 for R, G, B in spal)
            if best is None or score < best:
                best, best_k = score, k
        return best_k

    @staticmethod
    def find_rom(start_dir):
        for d in (start_dir, os.path.dirname(start_dir)):
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for f in names:
                if f.lower().endswith(".nds") and "boundless" in f.lower():
                    return os.path.join(d, f)
        return None

    def _name(self, table, i):
        return table[i] if 0 <= i < len(table) and table[i] else "#%d" % i

    def species_name(self, i):
        return self._name(self.species, i)

    def move_name(self, i):
        return self._name(self.moves, i)

    def ability_name(self, i):
        return self._name(self.abilities, i)

    def item_name(self, i):
        return self._name(self.items, i)

    def personal_for(self, species, form=0):
        if species >= len(self.personal):
            return None
        p = self.personal[species]
        if form and p.form_index and form < p.form_count:
            idx = p.form_index + form - 1
            if idx < len(self.personal):
                return self.personal[idx]
        return p

    def max_pp(self, move, ppups=0):
        if not move or move >= len(self.move_pp):
            return 0
        base = self.move_pp[move]
        return base + base * ppups // 5

    def calc_stats(self, pk, level):
        """Return [HP, Atk, Def, Spe, SpA, SpD] for a Pokemon at a level."""
        p = self.personal_for(pk.species, pk.form)
        if p is None:
            return None
        up, down = NATURE_EFFECTS.get(pk.nature, (0, 0))
        stats = []
        for i in range(6):
            core = (2 * p.base[i] + pk.get_iv(i) + pk.get_ev(i) // 4) * level // 100
            if i == 0:
                stats.append(1 if p.base[0] == 1 else core + level + 10)
                continue
            v = core + 5
            # stat i (1..5) is _order index i-1 in Atk, Def, Spe, SpA, SpD
            if up != down:
                if i - 1 == up:
                    v = v * 110 // 100
                elif i - 1 == down:
                    v = v * 90 // 100
            stats.append(v)
        return stats
