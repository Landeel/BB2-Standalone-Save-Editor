"""Parse Smogon / Pokemon Showdown sets and match their names to the Boundless Black 2 ROM."""
import difflib
import re
import unicodedata

STAT_KEYS = {"hp": 0, "atk": 1, "def": 2, "spe": 3, "spa": 4, "spd": 5}  # -> PK5 store order
BATTLE_ONLY = re.compile(r"-(mega(-[xyz])?|primal|gmax|eternamax)$", re.I)

# Newer names -> names the Gen 5 text uses (after normalising)
ALIASES = {
    "feintattack": "faintattack",
    "highjumpkick": "hijumpkick",
    "visegrip": "vicegrip",
    "nidoranf": "nidoran♀",
    "nidoranm": "nidoran♂",
}


def norm(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("♀", "f").replace("♂", "m")
    return re.sub(r"[^a-z0-9]", "", s)


class NameIndex:
    """Fuzzy lookup of 'name' -> id over one of the ROM's name tables."""

    def __init__(self, names, valid=lambda i, n: True):
        self.by_norm = {}
        for i, n in enumerate(names):
            if i == 0 or not n or not valid(i, n):
                continue
            self.by_norm.setdefault(norm(n), i)
        self.names = names

    def exact(self, text, allow_prefix=False):
        """Id for an exact name (or, with allow_prefix, a name Gen 5 cut short), else None."""
        k = norm(text)
        k = norm(ALIASES.get(k, k))
        if k in self.by_norm:
            return self.by_norm[k]
        if allow_prefix:
            pref = [n for n in self.by_norm if len(n) >= 7 and k.startswith(n)]
            if pref:
                return self.by_norm[max(pref, key=len)]
        return None

    def find(self, text):
        """Return (id, note) where note explains a non-exact match, or (None, reason)."""
        k = norm(text)
        if not k:
            return None, "empty name"
        k = norm(ALIASES.get(k, k))
        if k in self.by_norm:
            return self.by_norm[k], None
        # Gen 5 cuts long names (e.g. "Fletchindr", "SmellingSalt"): accept a stored name that
        # is a long-enough prefix of what was asked for
        pref = [n for n in self.by_norm if len(n) >= 7 and k.startswith(n)]
        if pref:
            best = max(pref, key=len)
            return self.by_norm[best], None
        close = difflib.get_close_matches(k, list(self.by_norm), n=1, cutoff=0.82)
        if close:
            i = self.by_norm[close[0]]
            return i, "'%s' matched to '%s'" % (text, self.names[i])
        return None, "'%s' isn't in this ROM" % text


def parse_set(text):
    """Parse one Showdown-format set into a dict. Raises ValueError if it can't."""
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    if not lines:
        raise ValueError("Paste a set first.")
    s = {"nickname": None, "species": None, "gender": None, "item": None, "ability": None,
         "level": None, "shiny": False, "happiness": None, "nature": None,
         "evs": {}, "ivs": {}, "moves": [], "hp_type": None}
    head = lines[0]
    if "@" in head:
        head, item = head.rsplit("@", 1)
        s["item"] = item.strip()
    head = head.strip()
    m = re.search(r"\((M|F)\)\s*$", head)
    if m:
        s["gender"] = m.group(1)
        head = head[:m.start()].strip()
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", head)
    if m:
        s["nickname"], s["species"] = m.group(1).strip() or None, m.group(2).strip()
    else:
        s["species"] = head
    for line in lines[1:]:
        low = line.lower()
        if line.startswith("-"):
            mv = line[1:].strip()
            hp = re.match(r"hidden power\s*\[?\s*(\w+)\s*\]?", mv, re.I)
            if hp:
                s["hp_type"] = hp.group(1).capitalize()
                mv = "Hidden Power"
            if mv:
                s["moves"].append(mv.split("/")[0].strip())
        elif low.startswith("ability:"):
            s["ability"] = line.split(":", 1)[1].strip()
        elif low.startswith("level:"):
            s["level"] = int(re.sub(r"\D", "", line.split(":", 1)[1]) or 100)
        elif low.startswith("shiny:"):
            s["shiny"] = "yes" in low
        elif low.startswith("happiness:") or low.startswith("friendship:"):
            s["happiness"] = int(re.sub(r"\D", "", line.split(":", 1)[1]) or 255)
        elif low.startswith("evs:") or low.startswith("ivs:"):
            target = s["evs"] if low.startswith("evs:") else s["ivs"]
            for part in line.split(":", 1)[1].split("/"):
                pm = re.match(r"\s*(\d+)\s*([A-Za-z]+)", part)
                if pm and pm.group(2).lower() in STAT_KEYS:
                    target[STAT_KEYS[pm.group(2).lower()]] = int(pm.group(1))
        elif low.endswith(" nature"):
            s["nature"] = line[:-len(" nature")].strip()
    if len(s["moves"]) > 4:
        s["moves"] = s["moves"][:4]
    return s


def split_species(name):
    """'Absol-Mega-Z' -> ('Absol', 'mega'); 'Kyurem-White' -> ('Kyurem-White', None)."""
    m = BATTLE_ONLY.search(name)
    if m:
        return name[:m.start()], m.group(1).lower()
    return name, None


def resolve_species(index, name):
    """Split a Showdown species name into (species id, form words, note).
    'Kyurem-White' -> (Kyurem, ['White'], None); 'Porygon-Z' -> (Porygon-Z, [], None)."""
    parts = [p for p in name.split("-") if p]
    for k in range(len(parts), 0, -1):
        sp = index.exact("-".join(parts[:k]), allow_prefix=(k == 1))
        if sp is not None:
            return sp, parts[k:], None
    sp, why = index.find(name)
    if sp is None and len(parts) > 1:
        sp, why2 = index.find(parts[0])
        if sp is not None:
            return sp, parts[1:], why2
    return sp, [], why


# Showdown form words -> words used in the ROM's form names
FORM_WORD_ALIASES = {"alola": "alolan", "galar": "galarian", "hisui": "hisuian", "paldea": "paldean",
                     "gmax": "gigantamax", "f": "female", "m": "male", "mane": "", "wings": ""}
FORM_FILLER = {"form", "forme", "mask", "breed", "type", "standard", "mode"}


def _words(text):
    return [w for w in (re.sub(r"[^a-z0-9%]", "", t) for t in re.split(r"[\s\-]+", text.lower())) if w]


def match_form(choices, species_name, parts):
    """Form number whose name fits Showdown form words like ['White'] or ['Paldea', 'Combat'], or None.
    choices: [(form, name)] as GameData.form_choices gives."""
    want = [FORM_WORD_ALIASES.get(w, w) for w in _words(" ".join(parts))]
    want = [w for w in want if w]
    if not want:
        return None
    own = set(_words(species_name))
    best = None
    for f, name in choices[1:]:
        words = _words(name)
        used = set()
        for w in want:
            hit = next((i for i, n in enumerate(words) if i not in used and
                        (n == w or (len(w) >= 3 and n.startswith(w)))), None)
            if hit is None:
                break
            used.add(hit)
        else:
            extra = sum(1 for i, n in enumerate(words) if i not in used and n not in own and n not in FORM_FILLER)
            if best is None or extra < best[0]:
                best = (extra, f)
    return best[1] if best else None


def evs_from_set(evs, mode):
    """Return (evs list in store order, note). mode: 'auto', 'evs' or 'sp' (Champions stat points)."""
    vals = [evs.get(i, 0) for i in range(6)]
    is_sp = mode == "sp" or (mode == "auto" and evs and max(vals) <= 32 and sum(vals) <= 66
                              and any(v not in (0, 4) for v in vals))
    note = None
    if is_sp:
        out = [min(252, 8 * v - 4) if v > 0 else 0 for v in vals]
        while sum(out) > 510:  # trim the overflow from the smallest invested stat
            i = min((i for i in range(6) if out[i] > 0), key=lambda i: out[i])
            out[i] -= min(out[i], sum(out) - 510)
        note = "EVs read as Champions stat points and converted (1 point = 8 EVs; 32 = 252)."
        return out, note
    out = [max(0, min(252, v)) for v in vals]
    if sum(out) > 510:
        note = "EV total is %d (over 510)." % sum(out)
    return out, note
