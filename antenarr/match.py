"""Matching a film from the TV guide to a film in the library."""
import difflib, re, unicodedata

from . import i18n

ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8"}
QUALITY = {"hd", "fhd", "uhd", "4k", "sd", "hevc"}


def norm(text):
    ampersand = " i " if i18n.language() == "pl" else " and "  # as the titles spell it out
    words = re.sub(r"[^\w]+", " ", (text or "").casefold().replace("&", ampersand)).split()
    return " ".join(ROMAN.get(w, w) for w in words)


def channel_key(name):
    """TVP 1 HD, TVP1 and TVP 1 (Online) are the same channel; so are ZOOM and ZOOM TV."""
    words = [w for w in norm(re.sub(r"\([^)]*\)", " ", name)).split() if w not in QUALITY]
    return "".join(words[:-1] if words[1:] and words[-1] == "tv" else words)


def plain(name):
    """A name without diacritics, for comparing."""
    s = unicodedata.normalize("NFKD", norm(name).replace("ł", "l").replace("ø", "o"))
    return "".join(c for c in s if not unicodedata.combining(c))


def same_director(epg, lib):
    """True when at least one pair of names is the same person spelled differently, or there is no data."""
    if not epg or not lib:
        return True
    return any(a.split()[-1:] == b.split()[-1:] or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6
               for a in map(plain, epg) for b in map(plain, lib))


def title_key(title):
    return norm(title).replace(" ", "")


def same_film(a, b):
    """Two broadcasts of one film, as the TV guide names them: the title, a year that fits and no other director."""
    if title_key(a["title"]) != title_key(b["title"]):
        return False
    if a.get("year") and b.get("year") and abs(a["year"] - b["year"]) > 1:
        return False
    return same_director(a.get("dir"), b.get("dir"))


def matcher(library, known=None):
    """library: [{id, t: title, o: original title, y: year, d: [directors], tmdb}].
    known: {title|year from the guide: [TMDB numbers]}, films that Radarr knows under another title."""
    titles, directors, numbers = {}, {}, {}
    for m in library:
        for t in {norm(m["t"]), norm(m["o"])} - {""}:
            titles.setdefault(t.replace(" ", ""), []).append(m)
        for d in m["d"]:
            directors.setdefault(norm(d), []).append(m)
        if known and m["tmdb"]:
            numbers.setdefault(m["tmdb"], []).append(m)

    def match(f):
        wanted = {norm(d) for d in f["dir"]}
        found = titles.get(norm(f["title"]).replace(" ", ""), [])
        if f["year"]:
            # the same director confirms the film, so the year may differ by 2
            found = [m for m in found if m["y"] and abs(m["y"] - f["year"])
                     <= (2 if wanted & {norm(d) for d in m["d"]} else 1)]
            found.sort(key=lambda m: abs(m["y"] - f["year"]))
        elif len(found) > 1:
            found = []
        # two different films can share a translated title and a year
        found = [m for m in found if same_director(f["dir"], m["d"])]
        if found:
            return found[0]["id"]
        for tmdb in (known or {}).get(f"{f['title']}|{f['year'] or ''}", []):
            for m in numbers.get(tmdb, []):
                if same_director(f["dir"], m["d"]):
                    return m["id"]
        if not f["year"]:
            return None
        # another translated title: same director, same year and at least one common word
        words = {w for w in norm(f["title"]).split() if len(w) > 3}
        same = {m["id"] for d in wanted for m in directors.get(d, [])
                if m["y"] == f["year"] and words & set(norm(m["t"]).split())}
        return same.pop() if len(same) == 1 else None

    return match
