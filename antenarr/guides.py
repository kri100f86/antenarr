"""The ready TV guides Settings offers by country. Each one was tried: films are recognised in it (README,
"Tested TV guides"). They are services of others, with their own terms. The app only downloads the chosen address."""
from collections import namedtuple

from . import i18n
from .i18n import mark, t

# logos: shown by the panel; past: days of past programmes; about: what the guide covers, when that is not the country
Guide = namedtuple("Guide", "name url logos past directors about", defaults=(False, 1, True, ""))


def french(about, url="https://xmltvfr.fr/xmltv/xmltv.xz"):
    """XML TV Fr. Its guide with all channels has the French-language ones of other countries too."""
    return Guide("XML TV Fr", url, about=about)


SHARE = "https://epgshare01.online/epgshare01/epg_ripper_{}.xml.gz"


def share(file, past=1, directors=True):
    """A guide of epgshare01. file: the country and the number in the name of its file."""
    return Guide("epgshare01", SHARE.format(file), past=past, directors=directors)


COUNTRIES = (  # code, name, guides
    ("PL", mark("Poland"), (Guide("EPG.ovh", "https://epg.ovh/plar.gz", logos=True, past=8),)),
    ("US", mark("USA"), (share("US2"),
                         Guide("i.mjh.nz", "https://i.mjh.nz/PlutoTV/us.xml.gz", past=0, directors=False,
                               about=mark("Pluto TV channels only, about one day ahead")))),
    ("GB", mark("United Kingdom"), (
        Guide("Freeview-EPG (dp247)", "https://raw.githubusercontent.com/dp247/Freeview-EPG/master/epg.xml",
              logos=True, past=0, directors=False, about=mark("free-to-air channels")),
        share("UK1", directors=False))),
    ("FR", mark("France"), (french(mark("free channels"), "https://xmltvfr.fr/xmltv/xmltv_tnt.xml.gz"),
                            french(mark("all channels")))),
    ("DE", mark("Germany"), (share("DE1", past=0),)),
    ("BE", mark("Belgium"), (french(mark("Belgian channels in French")),)),
    ("CH", mark("Switzerland"), (french(mark("Swiss channels in French")),)),
    ("CA", mark("Canada"), (french(mark("Canadian channels in French")),)),
    ("AL", mark("Albania"), (share("AL1", past=0, directors=False),)),
    ("AT", mark("Austria"), (share("AT1"),)),
    ("BR", mark("Brazil"), (share("BR2", directors=False),)),
    ("BG", mark("Bulgaria"), (share("BG1", directors=False),)),
    ("CZ", mark("Czechia"), (share("CZ1", past=0),)),
    ("DK", mark("Denmark"), (share("DK1", past=0),)),
    ("FI", mark("Finland"), (share("FI1", past=0, directors=False),)),
    ("HK", mark("Hong Kong"), (share("HK1", past=0),)),
    ("IE", mark("Ireland"), (share("IE1", past=0),)),
    ("IT", mark("Italy"), (share("IT1"),)),
    ("KE", mark("Kenya"), (share("KE1", directors=False),)),
    ("LU", mark("Luxembourg"), (share("LU1", directors=False),)),
    ("MY", mark("Malaysia"), (share("MY1", directors=False),)),
    ("NL", mark("Netherlands"), (share("NL1", past=0),)),
    ("NZ", mark("New Zealand"), (Guide("i.mjh.nz", "https://i.mjh.nz/nz/epg.xml.gz", logos=True, past=0, directors=False),)),
    ("NG", mark("Nigeria"), (share("NG1", directors=False),)),
    ("RO", mark("Romania"), (share("RO1"),)),
    ("RS", mark("Serbia"), (share("RS1", past=0, directors=False),)),
    ("SK", mark("Slovakia"), (share("SK1", past=0),)),
    ("ZA", mark("South Africa"), (share("ZA1", directors=False),)),
    ("SE", mark("Sweden"), (share("SE1", past=0),)),
    ("TR", mark("Turkey"), (share("TR3", directors=False),)),
    ("UY", mark("Uruguay"), (share("UY1"),)),
)
URLS = frozenset(guide.url for _, _, guides in COUNTRIES for guide in guides)


def country_of(url, preferred=""):
    """The country that lists this address, the preferred one first. "" for an address of one's own."""
    found = [code for code, _, guides in COUNTRIES if any(guide.url == url for guide in guides)]
    return preferred if preferred in found else found[0] if found else ""


def notes(guide):
    """What to know before choosing it, in one line."""
    parts = [t(guide.about)] if guide.about else []
    parts.append(t("logos") if guide.logos else t("no logos"))
    parts.append(i18n.n(guide.past, "{count} past day", "{count} past days") if guide.past else t("no past days"))
    if not guide.directors:
        parts.append(t("no directors"))
    return ", ".join(parts)
