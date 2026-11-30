"""Name lists and species data pulled from the Boundless Black 2 ROM."""
import os
import struct
from rom import NDSRom, parse_gen5_text
from gfx import parse_nclr, parse_ncgr, assemble_96, to_png

TEXT_NARC = "a/0/0/2"
TXT_SPECIES, TXT_MOVES, TXT_ABILITIES, TXT_ITEMS, TXT_NATURES = 90, 403, 374, 64, 27
PERSONAL_NARC = "a/0/1/6"
MOVES_NARC = "a/0/2/1"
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
        if raw[0x39:0x3B] == b"B2":  # hack extension: high bits for abilities > 255
            mask = raw[0x3B]
            hi = [(mask >> k) & 1 for k in range(3)]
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

    def sprite_png(self, species, shiny=False, female=False, scale=2):
        """PNG bytes of the front battle sprite, or None."""
        key = ("s", species, shiny, female, scale)
        if key in self._gfx_cache:
            return self._gfx_cache[key]
        png = None
        try:
            b = self._gfx_block(species)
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
