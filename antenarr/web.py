"""The browser panel: what is on, what is missing, settings. Password protected."""
import base64, collections, hashlib, hmac, html, json, logging, math, os, re, secrets, socket, threading, time, traceback
import urllib.error, urllib.parse, zlib
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config, details, epg, guides, i18n, logos, prefs, program, radarr, receiver, thanks, tvguide, unwanted, wizard
from .i18n import mark, t
from .look import CSS, JS, SPRITE
from .match import channel_key, norm, same_film, title_key
from .servers import KINDS, reason, scrub

NAME = "Antenarr"
SOURCE = "https://github.com/kri100f86/antenarr"  # the public repository, linked in the footer
log = logging.getLogger("antenarr")
e = lambda v: html.escape(str(v if v is not None else ""), quote=True)
SESSIONS = {}  # session id -> (expiry, form token, latest expiry)
SESSION_IDLE, SESSION_LIFE = 7 * 86400, 30 * 86400  # signed out after a week of no visits, after 30 days at the latest
SCRYPT_P = 5  # work of one password check, as OWASP advises for n=2**14
LOCK = threading.Lock()  # sign-in attempts and the poster cache
HASHING = threading.Semaphore(2)  # checking one password takes 16 MB of memory
TRIES, TRY_LIMIT, TRY_TIME = {}, 10, 300  # address -> times of attempts; at most 10 in 5 minutes
FETCHING = threading.Semaphore(4)  # posters fetched from the servers at once
DOWN = {}  # server address -> do not ask it for posters until then, it does not answer
POSTERS, POSTERS_MAX = collections.OrderedDict(), 32 * 1024 * 1024  # posters shown lately

ICONS = {**{f"/icon-{n}.png": f"icon-{n}.png" for n in (64, 180, 192, 512)}, "/favicon.ico": "icon-64.png"}
ROW_LOOK = {"now": ("tv", mark("Now")), "today": ("cal", mark("Today")), "yesterday": ("past", mark("Yesterday")),
            "two_days_ago": ("older", mark("Two days ago")), "recent": ("week", "")}  # tile icon and caption
WEEKDAYS = (mark("Mon"), mark("Tue"), mark("Wed"), mark("Thu"), mark("Fri"), mark("Sat"), mark("Sun"))
PLACE_NAMES = {"own": mark("My home screen"), "shared": mark("Everyone's home screen"), "recommended": mark("Recommended in the library")}
STYLE = {"plex": "plex", "jellyfin": "jf", "radarr": "rad"}  # a server's colour in the styles
TINTS = (("#b4532a", "#2a1008"), ("#1f6f8b", "#08151f"), ("#6a3d9a", "#140a24"), ("#2f7d52", "#06190f"),
         ("#a02c3f", "#1d060c"), ("#8a7420", "#1c1604"), ("#345ab0", "#0a0f26"))  # backing instead of a poster
CSP = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; "
       "manifest-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; script-src 'sha256-"
       + base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode() + "'")


def manifest():
    """For "add to the phone's home screen"."""
    return json.dumps({
        "name": NAME, "short_name": NAME, "description": t("TV films you have in Plex and Jellyfin"), "lang": i18n.language(),
        "id": "/", "start_url": "/", "scope": "/", "display": "standalone", "background_color": "#06090b", "theme_color": "#0a0f11",
        "icons": [{"src": icon_url(n), "sizes": f"{n}x{n}", "type": "image/png"} for n in (192, 512)]}, ensure_ascii=False)


def hash_password(password, salt=None, p=SCRYPT_P):
    """salt$hash$p. Hashes of earlier versions have no p and used 1."""
    salt = salt or secrets.token_hex(16)
    with HASHING:
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=p).hex()
    return f"{salt}${digest}" if p == 1 else f"{salt}${digest}${p}"


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())  # bytes: text with non-ASCII letters would raise


def old_hash(saved):
    return saved.count("$") < 2


def check_password(password, saved):
    parts = saved.split("$")
    return same(hash_password(password, parts[0], 1 if old_hash(saved) else int(parts[2])), saved)


def announce(port):
    """The log line with the link to the first password page. A container does not know the server's address."""
    log.info("No panel password yet. Open http://SERVER-ADDRESS:%s/?code=%s to set it "
             "(put this computer's address in place of SERVER-ADDRESS).", port, config.setup_code())


def masked(url):
    """The TV guide address as the panel shows it: without a password or token it may carry."""
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    netloc = "***@" + u.netloc.rpartition("@")[2] if "@" in u.netloc else u.netloc
    return urllib.parse.urlunsplit((u.scheme, netloc, u.path, "***" if u.query else "", ""))


def may_try(address):
    """Counts the attempt before the password is checked, so many attempts at once count too."""
    now = time.time()
    with LOCK:
        for a in [a for a, times in TRIES.items() if times[-1] < now - TRY_TIME]:
            del TRIES[a]
        times = [x for x in TRIES.get(address, []) if x > now - TRY_TIME]
        if len(times) >= TRY_LIMIT:
            return False
        TRIES[address] = times + [now]
        return True


def poster(engine, path):
    """(type, data) of a poster, or None. Only films of the current state, so it is no way into the rest of the server."""
    films = [f for items in engine.status.get("rows", {}).values() for f in items] + list(engine.found[1].values())
    urls = (p for f in films for p in f.get("posters", {}).values())
    url = next((u for u in urls if u.partition("?")[0] == path), None)
    m = re.fullmatch(r"/poster/(\w+)/([\w-]+)\?v=([\w-]+)", url or "")
    if not m or m[1] not in KINDS:
        return None
    cfg = config.load()[m[1]]
    if not (cfg["on"] and cfg["url"] and cfg["key"]):
        return None
    key = (cfg["url"], url)
    with LOCK:
        if key in POSTERS:
            POSTERS.move_to_end(key)
            return POSTERS[key]
    with FETCHING:
        if DOWN.get(cfg["url"], 0) > time.time():
            return None
        try:
            found = KINDS[m[1]](cfg, timeout=10).poster(m[2], m[3])
        except urllib.error.HTTPError:
            raise
        except OSError:  # no connection: a page with many posters does not wait for each one
            DOWN[cfg["url"]] = time.time() + 30
            raise
    with LOCK:
        POSTERS[key] = found
        while sum(len(data) for _, data in POSTERS.values()) > POSTERS_MAX:
            POSTERS.popitem(last=False)
    return found


def icon(name):
    return f'<svg class="i" aria-hidden="true"><use href="#i-{name}"/></svg>'


def films_count(count):
    return i18n.n(count, "{count} film", "{count} films")


def hidden(name, value):
    return f'<input type="hidden" name="{e(name)}" value="{e(value)}">'


def errors(items, lacking=None):
    """lacking: the message about ticked channels the guide has no more; it links to where they are unticked."""
    link = f' <a href="/settings/tv#lacking">{e(t("Untick the missing ones"))}</a>'
    return "".join(f'<div class="err" role="alert">{icon("alert")}<span>{e(x)}{link if x == lacking else ""}</span></div>'
                   for x in items)


def empty(name, title, text, link=""):
    return f'<div class="empty">{icon(name)}<b>{e(title)}</b><span>{e(text)}</span>{link}</div>'


def icon_url(size):
    return f"/icon-{size}.png?v={config.current_theme}"  # a changed look is not served from the cache


def brand():
    return f'<img src="{icon_url(512)}" alt="">{NAME}'


def document(title, body, head=""):
    theme = f' data-theme="{config.current_theme}"' if config.current_theme != "default" else ""
    words = (f'data-soon="{e(t("in {time}", time="{}"))}" data-left="{e(t("{time} left", time="{}"))}" '
             f'data-over="{e(t("film is over"))}"')
    return (f'<!doctype html><html lang="{i18n.language()}"{theme}><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#0a0f11">{head}'
            f'<meta name="application-name" content="{NAME}"><meta name="apple-mobile-web-app-title" content="{NAME}">'
            '<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black"><link rel="manifest" href="/manifest.webmanifest">'
            f'<title>{e(title)}</title><link rel="icon" type="image/png" href="{icon_url(64)}">'
            f'<link rel="apple-touch-icon" sizes="180x180" href="{icon_url(180)}"><style>{CSS}</style></head>'
            f'<body {words}>{SPRITE}{body}<script>{JS}</script></body></html>')


def footer():
    """Under every page: where the code is. Neither the new tab nor GitHub learns the panel's address."""
    return (f'<footer class="about">{NAME} · <a href="{SOURCE}" target="_blank" rel="noopener noreferrer">'
            f'{e(t("Source code on GitHub"))}</a></footer>')


def small_page(title, box):
    """A page without the menu: sign-in and errors."""
    return document(f"{title} · {NAME}", f'<main class="gate">{box}{footer()}</main>')


def connections(cfg, engine):
    """State of the servers in the menu, from the last pass."""
    status = engine.status
    out = ""
    for kind in KINDS:
        s = cfg[kind]
        if not (s["url"] and s["key"]):
            style, text = " off", t("not connected")
        elif not s["on"]:
            style, text = " off", t("switched off")
        elif kind in status.get("servers", {}):
            style, text = "", t("connected")
        elif kind in status.get("failed", []):
            style, text = " bad", t("error")
        else:
            style, text = " off", t("not checked yet")
        out += f'<div class="srv {STYLE[kind]}{style}"><span class="dot"></span>{kind.capitalize()}<span>{e(text)}</span></div>'
    if radarr.ready(cfg):  # an add-on: without it it takes no room in the menu
        style, text = ((" bad", t("error")) if engine.radarr.error else ("", t("connected")) if engine.radarr.name else
                       (" off", t("not checked yet")))
        out += f'<div class="srv rad{style}"><span class="dot"></span>Radarr<span>{e(text)}</span></div>'
    return out


def page(engine, token, path, title, name, body, top="", head=""):
    count = len(unwanted.visible(engine.status.get("missing", [])))
    links = [("/", "tv", t("Now"), ""), ("/program", "cal", t("Guide"), ""),
             ("/missing", "miss", t("Missing"), f'<span class="count">{count}</span>' if count else ""), ("/mine", "heart", t("Collected"), "")]
    on = lambda url: ' on" aria-current="page' if url == path else ""
    side = "".join(f'<a class="nav{on(url)}" href="{url}">{icon(i)}{e(text)}{extra}</a>' for url, i, text, extra in links)
    tabs = "".join(f'<a class="tab{on(url)}" href="{url}">{icon(i)}{e(text)}</a>' for url, i, text, _ in links)
    # the gear stands apart: the top right corner of a phone
    gear = (f'<a class="gear{on("/settings")}" href="/settings" aria-label="{e(t("Settings"))}" title="{e(t("Settings"))}">'
            f'{icon("gear")}</a>')
    return document(f"{title} · {NAME}", (
        f'<aside class="side"><div class="head"><a class="brand" href="/">{brand()}</a>{gear}</div><nav>{side}</nav>'
        f'<div class="foot">{connections(config.load(), engine)}<form method="post" action="/logout">{hidden("token", token)}'
        f'<button class="btn logout">{icon("out")}{e(t("Log out"))}</button></form></div></aside><main class="main"><div class="top">'
        f'<h1>{icon(name)}{e(title)}</h1><span class="grow"></span>{top}</div>{body}{footer()}</main><nav class="tabs">{tabs}</nav>'), head)


def section(key, name, title, count, body):
    return (f'<section class="sec" id="{key}"><header><h2>{icon(name)}{e(title)}</h2><span class="pill">'
            f'{films_count(count)}</span></header>{body}</section>')


def clock(ts, form="%H:%M"):
    return datetime.fromtimestamp(ts).strftime(form)


def span(seconds):
    hours, minutes = divmod(math.ceil(seconds / 60), 60)
    return " ".join(([f"{hours} h"] if hours else []) + ([f"{minutes} min"] if minutes or not hours else []))


def left(f, now):
    """The "now" row also holds films just before the start and just after the end. look.py's script writes the same texts."""
    if now < f["start"]:
        return t("in {time}", time=span(f["start"] - now))
    return t("{time} left", time=span(f["stop"] - now)) if now < f["stop"] else t("film is over")


def initials(channel):
    """A channel's initials in a circle: TVP 1 -> TV1, Kino Polska -> KP, TVN -> TVN."""
    words = re.findall(r"\w+", channel) or ["TV"]
    if len(words) == 1:
        return words[0][:3].upper()
    return (words[0][:2] + words[-1][:2] if words[-1].isdigit() else "".join(w[0] for w in words[:3])).upper()


def tint(f):
    return TINTS[zlib.crc32(f["title"].encode()) % len(TINTS)]


def picture(f, extra=""):
    """The poster from the first server, a spare one from the second (script), and under it a backing with the title."""
    urls = list(f.get("posters", {}).values())
    spare = f'data-next="{e(urls[1])}" ' if urls[1:] else ""
    image = f'<img src="{e(urls[0])}" {spare}alt="" loading="lazy">' if urls else ""
    return (f'<div class="poster" style="--p1:{tint(f)[0]};--p2:{tint(f)[1]}"><strong aria-hidden="true">{e(f["title"])}</strong>'
            f'{image}{extra}</div>')


def buttons(f):
    return "".join(f'<a class="btn sm srvb {STYLE.get(kind, "")}" href="{e(url)}" target="_blank" rel="noopener">{e(kind.capitalize())}</a>'
                   for kind, url in f.get("links", {}).items())


def opener(f):
    """One big button that opens the film, the other server under "More". The script puts the one chosen there in front."""
    links = [f'<a class="btn open" data-kind="{e(kind)}" href="{e(url)}" target="_blank" rel="noopener">'
             f'<span>{e(t("Open"))}</span><small>{e(kind.capitalize())}</small></a>' for kind, url in f.get("links", {}).items()]
    if not links:
        return ""
    other = f'<details class="more"><summary>{e(t("More"))}</summary>{"".join(links[1:])}</details>' if links[1:] else ""
    return f'<div class="opener">{links[0]}{other}</div>'


def day_and_time(ts):
    """"Today, 20:00", or the day of the week with the date."""
    day = datetime.fromtimestamp(ts).date()
    near = {0: mark("Today"), 1: mark("Tomorrow"), -1: mark("Yesterday")}.get((day - datetime.now().date()).days)
    name = t(near) if near else f'{t(WEEKDAYS[day.weekday()])} {clock(ts, t("%d %b"))}'
    return f"{name}, {clock(ts)}"


class Repeats:
    """Later broadcasts of a film, from the guide as the last pass read it."""

    def __init__(self, now):
        self.now, self.titles = now, collections.defaultdict(list)
        for x in config.load_json("films.json", {}).get("data") or []:
            self.titles[title_key(x["title"])].append(x)

    def of(self, f):
        after = max(self.now, f["start"])
        later = {(x["start"], channel_key(x["ch"])): x for x in self.titles.get(title_key(f["title"]), ())
                 if x["start"] > after and same_film(x, f)}
        return [later[key] for key in sorted(later)]


def repeat(repeats, f):
    """"When is it on again?": the next broadcast, the further ones folded."""
    later = repeats.of(f)
    if not later:
        return f'<p class="rep">{e(t("No repeat in the guide"))}</p>'
    when = lambda x: f'<b>{e(day_and_time(x["start"]))}</b> <span>{e(x["ch"])}</span>'
    rest = later[1:11]
    more = (f'<details><summary>{e(t("{count} more", count=len(rest)))}</summary>' + "".join(f"<p>{when(x)}</p>" for x in rest)
            + "</details>") if rest else ""
    return f'<div class="rep">{e(t("Repeat:"))} {when(later[0])}{more}</div>'


def hide_button(token, f, place, sort="", q=""):
    """place: the page to come back to, "home", "missing" or "program" (q: its search)."""
    return (f'<form class="hide" method="post" action="/hide">{hidden("token", token)}{hidden("film", radarr.film_key(f))}'
            f'{hidden("from", place)}{back(sort, q)}<button class="quiet">{icon("hide")}{e(t("Not interested"))}</button></form>')


def after_url(place, sort="", key="", q=""):
    """Where a form of the hidden films leads. key: the film just hidden, to offer the way back."""
    if place == "settings":
        return "/settings/view#unwanted"
    url = missing_url(sort) if place == "missing" else program_url(q) if place == "program" else "/"
    return url + ("&" if "?" in url else "?") + urllib.parse.urlencode({"hidden": key}) if key else url


def unhide_button(token, key, place, sort, label, q=""):
    return (f'<form method="post" action="/unhide">{hidden("token", token)}{hidden("film", key)}{hidden("from", place)}{back(sort, q)}'
            f'<button class="btn sm">{e(label)}</button></form>')


def toast(token, key, place, sort="", q=""):
    """After "Not interested": what was hidden, with the way back."""
    x = next((x for x in unwanted.films() if x["key"] == key), None)
    if not x:
        return ""
    return (f'<div class="toast" role="status"><span>{e(t("Hidden: {title}", title=x["title"]))}</span>'
            f'{unhide_button(token, key, place, sort, t("Undo"), q)}'
            f'<a class="x" href="{after_url(place, sort, q=q)}" aria-label="{e(t("Close"))}">×</a></div>')


def only_hidden():
    return empty("hide", t("Only hidden films here"), t("You chose not to see them. The list is in Settings."),
                 f'<a class="btn" href="/settings/view#unwanted">{e(t("Show the hidden films"))}</a>')


def logo(f, pictures, extra=""):
    name = pictures.get(f["ch"])
    return f'<img class="logo" src="/logo/{e(name)}" alt="" title="{e(f["ch"])}" loading="lazy"{extra}>' if name else ""


def edge(f):
    """Colours of the servers that have the film."""
    colors = [f"var(--{STYLE[kind]})" for kind in f.get("links", {}) if kind in STYLE] or ["var(--a)"]
    return colors[0] if len(colors) == 1 else f"linear-gradient({colors[0]} 50%,{colors[1]} 50%)"


def progress(f, now):
    done = round(min(1, max(0, (now - f["start"]) / max(1, f["stop"] - f["start"]))) * 100)
    return (f'<div class="bar" role="progressbar" aria-label="{e(t("Broadcast progress"))}" aria-valuenow="{done}" aria-valuemin="0" '
            f'aria-valuemax="100"><span style="--p:{done}%"></span></div><div class="times"><span>{clock(f["start"])}</span>'
            f'<em>{e(left(f, now))}</em><span>{clock(f["stop"])}</span></div>')


def now_card(f, now, pictures, again="", hide=""):
    """again: when it is on next, hide: the "Not interested" button."""
    sign = e(initials(f["ch"]))
    sign = logo(f, pictures, f' data-mark="{sign}"') or f'<span class="chanmark" aria-hidden="true">{sign}</span>'
    return (f'<article class="now" style="--edge:{edge(f)};--tint:{tint(f)[0]}" data-now="{now:.0f}" data-start="{e(f["start"])}" '
            f'data-stop="{e(f["stop"])}"><div class="body">{picture(f)}<div class="info">'
            f'<div class="chan">{sign}{e(f["ch"])}</div>'
            f'<h3 title="{e(f["title"])}">{e(f["title"])}</h3><div class="year">{e(f.get("year"))}</div>'
            f'{progress(f, now)}</div></div>{again}'
            f'<footer>{opener(f)}<span class="grow"></span>{hide}</footer></article>')


def about(f, dated=False, picture=""):
    """picture: the station logo. With it the channel name is separate, as on a phone the logo is enough."""
    text = picture
    for x in (clock(f["start"]), f["ch"], f.get("year")) if dated else (f.get("year"), f["ch"]):
        if x:
            part = (" · " if text != picture else "") + e(x)
            text += f'<span class="cn">{part}</span>' if picture and x == f["ch"] else part
    return text


def last_days(days):
    return i18n.n(days, "Last day", "Last {count} days")


def film_card(f, pictures, dated=False, extra=""):
    """dated: a row of several days, so the date goes on the poster and the hour in the description."""
    dots = "".join(f'<span class="dot {STYLE.get(kind, "")}"></span>' for kind in f.get("links", {}))
    badge = f'<span class="badge">{clock(f["start"], t("%d %b") if dated else "%H:%M")}</span><span class="dots">{dots}</span>'
    return (f'<article class="film">{picture(f, badge)}'
            f'<h3 title="{e(f["title"])}">{e(f["title"])}</h3><p>{about(f, dated, logo(f, pictures))}</p>{opener(f)}{extra}</article>')


def unready(cfg):
    """What still has to be set up before films appear."""
    ready = [cfg[kind] for kind in KINDS if cfg[kind]["on"] and cfg[kind]["url"] and cfg[kind]["key"]]
    link = (f'<div class="wiznav"><a class="btn primary" href="/setup">{e(t("Set up step by step"))}</a>'
            f'<a class="btn" href="/settings/connections">{e(t("Go to Settings"))}</a></div>')
    if not ready:
        return empty("server", t("No server connected"), t("Connect Plex or Jellyfin to see films from your library."), link)
    if not any(s["libraries"] for s in ready):
        return empty("rows", t("Tick libraries and save"), t("No film library has been chosen yet."), link)
    return ""


def overview(engine, token, hidden_key=""):
    cfg, st, now, pictures = config.load(), engine.status, time.time(), config.load_json("logos.json", {})
    show, gone, repeats = cfg["home"], unwanted.films(), Repeats(now)
    running = engine.lock.locked()
    body = (f'<div class="banner" role="status"><span class="spin"></span><b>{e(t("Updating…"))}</b>'
            f'<span class="note">{e(t("The page will refresh by itself."))}</span></div>') if running else ""
    body += errors(st.get("errors", []), st.get("lacking"))
    todo = unready(cfg)
    found = st.get("rows", {})
    rows = [(key, config.row_name(cfg, key), unwanted.visible(found.get(key, []), gone))
            for key in config.ROWS if cfg["rows"][key]["on"] and show[key]]
    if todo:
        body += todo
    elif not (rows or show["tiles"]):
        body += empty("tv", t("Nothing to see here"), t("Everything on this page is hidden or switched off."),
                      f'<a class="btn primary" href="/settings/view#home">{e(t("Choose what to show"))}</a>')
    else:
        tiles = [(f"#{key}", ROW_LOOK[key][0], t(ROW_LOOK[key][1]) if ROW_LOOK[key][1] else last_days(cfg["days"]), len(items))
                 for key, _, items in rows]
        tiles.append(("/missing", "miss", t("Not owned"), len(unwanted.visible(st.get("missing", []), gone))))
        if show["tiles"]:
            body += f'<div class="tiles n{len(tiles)}" style="--n:{len(tiles)}">' + "".join(
                f'<a class="tile" href="{url}"><i>{icon(i)}</i><div><b>{count}</b><span>{e(text)}</span></div></a>'
                for url, i, text, count in tiles) + "</div>"
        again, hide = lambda f: repeat(repeats, f), lambda f: hide_button(token, f, "home")
        for key, name, items in rows:
            if not items:
                cards = only_hidden() if found.get(key) else empty(
                    "film", t("Nothing from your library"), t("TV shows none of your films in this time."))
            elif key == "now":
                order = sorted(items, key=lambda f: (f["stop"] <= now, f["start"] > now))  # running, soon, over
                cards = f'<div class="nowgrid">{"".join(now_card(f, now, pictures, again(f), hide(f)) for f in order)}</div>'
            else:
                cards = (f'<div class="grid">'
                         + "".join(film_card(f, pictures, key == "recent", again(f) + hide(f)) for f in items) + "</div>")
            body += section(key, ROW_LOOK[key][0], name, len(items), cards)
    at = clock(st["at"], t("%d %b, %H:%M")) if st.get("at") else t("not yet")
    top = (f'<span class="upd">{e(t("Last update: {at}", at=at))}</span><form method="post" action="/refresh">{hidden("token", token)}'
           f'<button class="btn">{icon("refresh")}{e(t("Refresh now"))}</button></form>')
    body += toast(token, hidden_key, "home")
    return page(engine, token, "/", t("Now on TV"), "tv", body, top, '<meta http-equiv="refresh" content="10">' if running else "")


def film_id(f):
    return f"f{zlib.crc32(radarr.film_key(f).encode()):08x}"


def by_rating(value):
    """The order of the missing list from the address or form: "rating", or "" (by date)."""
    return value if value == "rating" else ""


def missing_url(sort, f=None):
    return "/missing" + ("?order=" + sort if sort else "") + (f"#{film_id(f)}" if f else "")


def program_url(q="", f=None):
    return "/program" + ("?" + urllib.parse.urlencode({"q": q}) if q else "") + (f"#{film_id(f)}" if f else "")


def back(sort, q=""):
    """Form fields: the order of the missing list, or the search of the Guide, to return to after a click."""
    return (hidden("order", sort) if sort else "") + (hidden("q", q) if q else "")


def add_button(token, f, m, label, sort="", q=None):
    where = back(sort) if q is None else hidden("from", "program") + back("", q)
    return (f'<form method="post" action="/radarr">{hidden("token", token)}{hidden("film", radarr.film_key(f))}{hidden("tmdb", m["tmdb"])}{where}'
            f'<button class="btn sm rad">{icon("plus")}{e(label)}</button></form>')


def radarr_link(cfg, tmdb):
    """To the film's page in Radarr, which names it by the TMDB number. The user's browser opens it, so there may be
    another address for links."""
    url = f'{cfg["radarr"]["link"] or cfg["radarr"]["url"]}/movie/{int(tmdb)}'
    return f'<a class="btn sm rad" href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(t("Show in Radarr"))}</a>'


def movie_state(cfg, m):
    """For a film that is in Radarr: its state and a link to its page there, "" for other films."""
    text = {"waiting": t("in Radarr, waiting"), "file": t("in Radarr, the file is there")}.get(m["state"])
    if not text:
        return ""
    return f'<span class="state">{e(text)}</span>{radarr_link(cfg, m["tmdb"])}'


def radarr_action(engine, cfg, token, f, sort="", named=True, q=None):
    """What can be done with a missing film. A certain film can be added at once, otherwise one is picked from a list.
    named: under the button the title from Radarr, when it differs."""
    entry = engine.radarr.entry(cfg, f)
    if not entry or (entry.get("failed") and not entry["items"]):
        return ""  # not checked yet; how many, the caption above the list says
    exact = radarr.sure(entry)
    if len(exact) == 1:
        m = exact[0]
        other = f'<span class="as">{e(m["t"])}</span>' if named and norm(m["t"]) != norm(f["title"]) else ""
        button = add_button(token, f, m, t("Add to Radarr"), sort, q) if cfg["radarr"]["profile"] and cfg["radarr"]["folder"] else ""
        return (movie_state(cfg, m) or button) + other
    if entry["items"]:
        query = urllib.parse.urlencode({"film": radarr.film_key(f), **({"order": sort} if sort else {}),
                                        **({} if q is None else {"from": "program", "q": q})})
        return f'<a class="btn sm rad" href="/radarr?{e(query)}">{e(t("Choose the film in Radarr"))}</a>'
    return f'<span class="as">{e(t("Radarr found no such film"))}</span>'


def radarr_note(engine, cfg, items):
    """The caption above the list: an error, missing settings or the progress of checking."""
    if engine.radarr.error:
        return errors([f"Radarr: {engine.radarr.error}"])
    if not (cfg["radarr"]["profile"] and cfg["radarr"]["folder"]):
        text = t("To add films to Radarr, choose a quality profile and folder in {open}Settings{close}.",
                 open='<a href="/settings/radarr">', close="</a>")
        return f'<p class="hint">{text}</p>'
    entries = [entry for f in items if (entry := engine.radarr.entry(cfg, f))]
    if len(entries) < len(items):
        return f'<p class="hint">{e(t("Radarr is checking titles: {done} of {total}.", done=len(entries), total=len(items)))}</p>'
    done = sum(all("info" in m for m in entry["items"]) for entry in entries)
    return (f'<p class="hint">{e(t("Radarr is adding posters and ratings: {done} of {total}.", done=done, total=len(items)))}</p>'
            if done < len(items) else "")


def lacking(engine, key):
    """A film missing from the library, from the list. None: it is no longer there."""
    return next((f for f in engine.status.get("missing", []) if radarr.film_key(f) == key), None)


def cover(m, title, unsure=False):
    """The TMDB poster through the panel, under it a backing with the title."""
    name = m.get("info", {}).get("poster") if m else ""
    return (f'<div class="poster{" unsure" if unsure else ""}" style="--p1:{tint({"title": title})[0]};--p2:{tint({"title": title})[1]}">'
            f'<strong aria-hidden="true">{e(title)}</strong><img src="/cover/{e(name)}" alt="" loading="lazy"></div>') if name else ""


def scores(m):
    ratings, out = m.get("info", {}).get("ratings", {}), ""
    comma = "," if i18n.language() == "pl" else "."
    for key, name, top in details.RATINGS:
        if key in ratings:
            value, votes = ratings[key]
            value = f"{value:.1f}".replace(".", comma) if top == 10 else f"{value:.0f}" + ("%" if key == "rottenTomatoes" else "")
            hint = f' title="{e(t("votes: {votes}", votes=votes))}"' if votes else ""
            out += f"<li{hint}>{name} <b>{value}</b></li>"
    return f'<ul class="scores" aria-label="{e(t("Ratings"))}">{out}</ul>' if out else ""


def outside(pairs):
    return "".join(f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(name)}</a>' for name, url in pairs)


def miss_card(f, m, certain, pictures, action):
    """m: the Radarr film whose data is shown, or None. certain: whether it surely is this film."""
    more, title = m.get("info", {}) if m else {}, f["title"]
    genres = f.get("cat") or ", ".join(details.genre(g) for g in more.get("genres", []))
    names = list({norm(x): x for x in (m["o"], m["t"]) if x and norm(x) != norm(title)}.values()) if m else []
    image, sign = cover(m, title, not certain), logo(f, pictures)
    place_holder = f'<div class="ph">{sign or icon("film")}</div>'
    out = (f'<article class="miss" id="{film_id(f)}">{image or place_holder}<div class="what"><h3>{e(title)}</h3>'
           f'<p>{" · ".join(e(x) for x in (f.get("year"), span(more["run"] * 60) if more.get("run") else "", genres) if x)}</p>')
    if certain and names:
        out += f"<p>{e(t('Original title:'))} " + e(names[0]) + (f" ({e(names[1])})" if names[1:] else "") + "</p>"
    out += f'<p class="when"><time>{clock(f["start"], t("%d %b, %H:%M"))}</time><span>{sign if image else ""}{e(f["ch"])}</span></p>'
    if m and not certain:
        out += (f'<p class="maybe">{icon("alert")}<span><b>{e(t("Uncertain match."))}</b> {e(t("The poster, ratings and links are of the film:"))} '
                + e(" / ".join(names) or m["t"]) + (f" ({m['y']})" if m["y"] else "") + "</span></p>")
    out += scores(m) if m else ""
    text = f.get("text") or (m["text"] if m else "")
    out += f'<details><summary title="{e(t("Expand or collapse the description"))}">{e(text)}</summary></details>' if text else ""
    search = "" if m else f"<span>{e(t('Search:'))}</span>"
    return out + f'<p class="out">{search}{outside(details.links(f, m))}</p>{action}</div></article>'


def choose(engine, token, key, sort="", q=None):
    """Candidates for a film that cannot be recognised for certain. None: no such film on the list."""
    cfg = config.load()
    f = lacking(engine, key)
    entry = engine.radarr.entry(cfg, f) if f and radarr.ready(cfg) else None
    if not entry or not entry["items"]:
        return None
    can = cfg["radarr"]["profile"] and cfg["radarr"]["folder"]
    body = (f'<p class="hint">{e(t("On TV:"))} <b>{e(f["title"])}</b>, {about(f)}{clock(f["start"], ", " + t("%d %b, %H:%M")) if f["start"] else ""}. '
            f'{e(t("The title or year do not point to one film, so choose the right one."))}</p>'
            + ("" if can else radarr_note(engine, cfg, [])) + '<div class="picks">')
    for m in entry["items"]:
        original = f' · {e(m["o"])}' if m["o"] and m["o"] != m["t"] else ""
        body += (f'<article class="card"><div class="head">{cover(m, m["t"])}<div><h2>{e(m["t"])}</h2>'
                 f'<p class="note">{e(m["y"] or t("year unknown"))}{original}</p>{scores(m)}</div></div>'
                 f'<p>{e(m["text"] or t("No description."))}</p><div class="act">'
                 + (movie_state(cfg, m) or (add_button(token, f, m, t("Add to Radarr"), sort, q) if can else ""))
                 + outside(x for x in details.links(f, m) if x[0] in ("IMDb", "TMDB")) + '</div></article>')
    body += "</div>"
    url = missing_url(sort, f) if q is None else program_url(q, f)
    return page(engine, token, "/missing" if q is None else "/program", t("Choose a film"), "miss", body,
                f'<a class="btn" href="{e(url)}">{e(t("Back to the list"))}</a>')


def missing(engine, token, problems=(), sort="", hidden_key=""):
    st, now, pictures, cfg = engine.status, time.time(), config.load_json("logos.json", {}), config.load()
    items, days, helper = unwanted.visible(st.get("missing", [])), st.get("days", 3), radarr.ready(cfg)
    repeats = Repeats(now)
    since = i18n.n(days, "from the last day", "from the last {count} days")
    intro = t("Films {since} and upcoming ones that are not in your library. Sometimes the film is there, but under another title.",
              since=since)
    body = errors(problems) + f'<p class="hint">{e(intro)}</p>' \
        + (radarr_note(engine, cfg, items) if helper and items else "")
    seen = {id(f): radarr.shown(engine.radarr.entry(cfg, f) if helper else None, f) for f in items}
    if helper and items:
        body += (f'<nav class="chips order" aria-label="{e(t("Order"))}">' + "".join(
            f'<a href="{missing_url(key)}"{" aria-current=true" if key == sort else ""}>{e(name)}</a>'
            for key, name in (("", t("By date")), ("rating", t("By rating")))) + "</nav>")
        if sort:
            body += f'<p class="hint">{e(t("By IMDb rating, or TMDB or Trakt when there is none. Films with few votes or no rating are at the end."))}</p>'
    for key, name, title, films in (("upcoming", "cal", t("Upcoming"), [f for f in items if f["start"] > now]),
                                    ("recent", "past", last_days(days), [f for f in reversed(items) if f["start"] <= now])):
        if films:
            action = lambda f: (f'{repeat(repeats, f)}<div class="act">'
                                f'{radarr_action(engine, cfg, token, f, sort=sort, named=False) if helper else ""}'
                                f'<span class="grow"></span>{hide_button(token, f, "missing", sort)}</div>')
            if sort:
                films = sorted(films, key=lambda f: details.score(seen[id(f)][0]))
            body += section(key, name, title, len(films), '<div class="missgrid">' + "".join(
                miss_card(f, *seen[id(f)], pictures, action(f)) for f in films) + "</div>")
    if not items and st.get("missing"):
        body += f'<div class="sec">{only_hidden()}</div>'
    elif not items:
        checked = any(s.get("libraries") for s in st.get("servers", {}).values()) and not st.get("failed")
        body += '<div class="sec">' + (unready(config.load()) or (
            empty("miss", t("Nothing is missing"), t("You have all the films {since} and the upcoming ones.", since=since)) if checked else
            empty("alert", t("Not checked yet"), t('The list appears after a successful update. Details are in "Now".')))) + "</div>"
    body += toast(token, hidden_key, "missing", sort)
    return page(engine, token, "/missing", t("Missing"), "miss", body)


def then_card(f, found, pictures, repeats, hide=""):
    """found: what Engine.find() knows about the film."""
    film = dict(f, links=found["links"], posters=found["posters"])
    image = picture(film) if film["posters"] else f'<div class="ph">{logo(f, pictures) or icon("film")}</div>'
    owned = opener(film) or (f'<span class="as">'
                             f'{e(t("Not in your library") if found["checked"] else t("The library is not checked yet"))}</span>')
    facts = " · ".join(e(x) for x in (f.get("year"), span(f["stop"] - f["start"]), f.get("cat"), ", ".join(f.get("dir") or [])) if x)
    text = f'<details><summary title="{e(t("Expand or collapse the description"))}">{e(f["text"])}</summary></details>' \
        if f.get("text") else ""
    return (f'<article class="miss">{image}<div class="what"><h3>{e(f["title"])}</h3><p>{facts}</p>'
            f'<p class="when"><time>{e(day_and_time(f["start"]))} - {clock(f["stop"])}</time><span>{e(f["ch"])}</span></p>'
            f'{text}<p class="out">{outside(details.links(f, None))}</p>{repeat(repeats, f)}<div class="act">{owned}<span class="grow"></span>{hide}</div></div></article>')


def then_page(engine, token, query):
    """"What was that?": the film a channel showed at a given day and hour, from the guide Antenarr has."""
    cfg, now, q = config.load(), time.time(), urllib.parse.parse_qs(query)
    one = lambda name: q.get(name, [""])[0]
    films = config.load_json("films.json", {}).get("data") or []
    channels = list(dict.fromkeys(epg.shown(cfg["channels"])))
    top = f'<a class="btn" href="/program">{e(t("Guide"))}</a>'
    if not films or not channels:
        body = empty("alert", t("No TV guide yet"), t('The list appears after a successful update. Details are in "Now".'))
        return page(engine, token, "/program", t("What was on?"), "past", body, top)
    today = datetime.now().date()
    oldest = min(datetime.fromtimestamp(f["start"]).date() for f in films)
    days = [today - timedelta(days=i) for i in range(min(7, max(0, (today - oldest).days)) + 1)]
    chosen = next((d for d in days if d.isoformat() == one("day")), days[min(1, len(days) - 1)])  # yesterday
    at = one("at") if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", one("at")) else "21:00"
    channel = one("ch") if one("ch") in channels else channels[0]
    near = {0: mark("Today"), 1: mark("Yesterday")}
    named = lambda i, d: f'{t(near[i]) if i in near else t(WEEKDAYS[d.weekday()])} {d.strftime(t("%d %b"))}'
    options = lambda pairs, value: "".join(
        f'<option value="{e(v)}"{" selected" if v == value else ""}>{e(text)}</option>' for v, text in pairs)
    body = (f'<p class="hint">{e(t("Pick the channel, day and hour to see the film that was on then."))}</p>'
            f'<form class="card then" method="get" action="/then"><label class="field">{e(t("Channel"))}<select name="ch">'
            f'{options([(c, c) for c in channels], channel)}</select></label><label class="field">{e(t("Day"))}<select name="day">'
            f'{options([(d.isoformat(), named(i, d)) for i, d in enumerate(days)], chosen.isoformat())}</select></label>'
            f'<label class="field">{e(t("Hour"))}<input type="time" name="at" value="{e(at)}" required></label>'
            f'<button class="btn primary">{e(t("Show"))}</button></form>')
    if "ch" not in q:
        return page(engine, token, "/program", t("What was on?"), "past", body, top)
    when = datetime.combine(chosen, datetime.strptime(at, "%H:%M").time())
    if when.hour < cfg["day_start"]:  # the TV day runs into the night
        when += timedelta(days=1)
        body += f'<p class="hint">{e(t("An hour after midnight counts as the night after the chosen day."))}</p>'
    ts, first, last = when.timestamp(), min(f["start"] for f in films), max(f["stop"] for f in films)
    if not first <= ts < last:
        body += empty("alert", t("No TV guide for that time"), t("Antenarr has the guide from {first} to {last}.",
                      first=day_and_time(first), last=day_and_time(last)))
        return page(engine, token, "/program", t("What was on?"), "past", body, top)
    there = {f["start"]: f for f in films if channel_key(f["ch"]) == channel_key(channel)}.values()  # HD and SD once
    on = [f for f in there if f["start"] <= ts < f["stop"]]
    close = on or sorted((f for f in there if ts < f["start"] <= ts + 2700 or ts - 1800 < f["stop"] <= ts), key=lambda f: f["start"])
    if not on:
        body += empty("film", t("No film at that time"), t("The guide I have shows no film on {channel} then.", channel=channel))
    if close:
        repeats, pictures = Repeats(now), config.load_json("logos.json", {})
        body += (f'<h2 class="then">{e(t("On then") if on else t("Close to that hour"))}</h2><div class="missgrid">'
                 + "".join(then_card(f, x, pictures, repeats) for f, x in zip(close, engine.find_all(cfg, close))) + "</div>")
    return page(engine, token, "/program", t("What was on?"), "past", body, top)


def thanks_card(cfg, x, links):
    name = x["t"] + (f" ({x['y']})" if x["y"] else "")
    other = radarr_link(cfg, x["tmdb"]) if cfg["radarr"]["url"] and x["tmdb"] else ""
    also = f'<p class="as">{e(x["o"])}</p>' if x.get("o") and norm(x["o"]) != norm(x["t"]) else ""
    return (f'<article class="card"><h2>{e(name)}</h2>{also}'
            f'<p class="note">{e(t("Added {when}", when=clock(x["at"], t("%d %b, %H:%M"))))}</p>'
            f'<div class="act"><span class="state have">{e(t("in the library"))}</span><span class="grow"></span>{buttons({"links": links})}{other}</div></article>')


def with_file(cfg, data, numbers, held):
    """(record, test of a noted film: is its file there, warning). Radarr tells, asked film by film as its whole list
    takes seconds to read; without a connected Radarr, the libraries do."""
    if not radarr.ready(cfg):
        return data, lambda x: x.get("tmdb") in held, ""
    found, problem, server = {}, "", radarr.Radarr(cfg["radarr"], timeout=8)
    try:
        for number in numbers:
            found[number] = radarr.state(server.find(number)) == "file"
    except Exception as ex:
        log.warning("Radarr: %s", reason(ex))
        problem = t("Radarr does not answer: the list is from the last check.")
    return thanks.checked(found), lambda x: x.get("file"), problem


def mine(engine, token):
    """"Collected": the films the app added to Radarr that have their file now. Those still waited for, and those whose
    file is gone again, are not shown; the record keeps them."""
    cfg = config.load()
    numbers = {x["tmdb"] for x in thanks.load()["films"] if x.get("tmdb")}
    held = engine.holdings(cfg, numbers)
    data, there, problem = with_file(cfg, thanks.arrived(held), numbers, held)
    films = sorted((x for x in data["films"] if there(x)), key=lambda x: -x["at"])
    intro = t("Films that are in your library because of Antenarr: it added them to Radarr, which did not have them, and "
              "they have been downloaded. Counted since {day}; nothing earlier is guessed.",
              day=clock(data["since"], t("%d %b %Y")))
    body = errors([problem] if problem else []) + f'<p class="hint">{e(intro)}</p>'
    body += (f'<div class="tiles n1" style="--n:1"><div class="tile"><i>{icon("film")}</i><div><b>{len(films)}</b>'
             f'<span>{e(t("In the library"))}</span></div></div></div>')
    if films:
        body += section("radarr", "plus", t("Added through Radarr"), len(films), '<div class="picks">' + "".join(
            thanks_card(cfg, x, held.get(x["tmdb"], {})) for x in films) + "</div>")
    else:
        body += '<div class="sec">' + empty("heart", t("Nothing yet"), t(
            'Add a film to Radarr in "Missing". It shows here once it is in your library.')) + "</div>"
    return page(engine, token, "/mine", t("Collected"), "heart", body)


def not_found(engine, token):
    return page(engine, token, "", t("No such page"), "alert", empty(
        "alert", t("No such page"), t('Check the address or go back to "Now".'), f'<a class="btn" href="/">{e(t("Now"))}</a>'))


def switch(name, checked, label):
    return f'<label class="switch"><input type="checkbox" name="{e(name)}" value="1"{" checked" if checked else ""}>{label}</label>'


def check(name, value, checked, label):
    return (f'<label class="check"><input type="checkbox" name="{e(name)}" value="{e(value)}"'
            f'{" checked" if checked else ""}><span title="{e(label)}">{e(label)}</span></label>')


def field(label, name, value="", kind="text", extra=""):
    return f'<label class="field">{label}<input type="{kind}" name="{name}" value="{e(value)}" {extra}></label>'


def select(label, name, options, value):
    """options: [(value, text)]. A saved value missing from the list (e.g. a removed profile) goes back to "Choose"."""
    return (f'<label class="field">{label}<select name="{name}"><option value="">{e(t("Choose"))}</option>' + "".join(
        f'<option value="{e(v)}"{" selected" if v == value else ""}>{e(text)}</option>' for v, text in options) + "</select></label>")


def receiver_fields(cfg, stored):
    """Where the receiver is, for its guide."""
    s = cfg["enigma2"]
    password = e(t("Password saved (empty = no change)") if stored["enigma2"]["password"] else t("No password"))
    body = (field(e(t("Address, also with the port")), "enigma2_url", s["url"], "text",
                  f'maxlength="200" placeholder="{e(t("ADDRESS or ADDRESS:PORT"))}"')
            + '<div class="two">' + field(e(t("Login (if the receiver needs one)")), "enigma2_login", s["login"], "text",
                                          'maxlength="64" autocomplete="off"')
            + field(e(t("Password")), "enigma2_password", "", "password",
                    f'maxlength="200" autocomplete="new-password" placeholder="{password}"') + "</div>")
    if stored["enigma2"]["password"]:
        body += f'<div class="checks">{check("enigma2_clear", 1, False, t("Remove the saved password"))}</div>'
    return body


def guide_picker(cfg, stored, link, servers=None, box=True):
    """The country and its ready TV guides, a link of one's own, the receiver or a server. link: what the link field shows.
    servers: in the setup wizard, the connected ones; only their guides are offered there.
    box: with the fields of the receiver; in Settings they are on the screen of its connection."""
    url, own = cfg["epg_url"], cfg["guide"] in tvguide.OWN
    current = guides.country_of(url, cfg["guide_country"])
    shown = current or ("PL" if i18n.language() == "pl" else "")
    options = "" if shown else f'<option value="">{e(t("Choose a country"))}</option>'
    options += "".join(f'<option value="{code}"{" selected" if code == shown else ""}>{e(t(name))}</option>'
                       for code, name, _ in sorted(guides.COUNTRIES, key=lambda c: t(c[1])))

    def radio(value, title, note="", checked=False, extra=""):
        return (f'<label class="check guide"><input type="radio" name="guide" value="{e(value)}"{extra}{" checked" if checked else ""}>'
                f'<span><b>{e(title)}</b>{f"<small>{e(note)}</small>" if note else ""}</span></label>')

    body = f'<label class="field">{e(t("Country"))}<select id="country" name="guide_country">{options}</select></label>'
    for code, name, items in guides.COUNTRIES:  # the script leaves the chosen country only
        body += (f'<div class="guides" data-country="{code}" role="group" aria-label="{e(t(name))}"><h3>{e(t(name))}</h3>'
                 + "".join(radio(g.url, g.name, guides.notes(g), not own and code == current and g.url == url)
                           for g in items) + "</div>")
    body += radio("own", t("Own link"), checked=not own and bool(url) and not current, extra=' id="own"')
    note = t("Films from the guide of your receiver, about a week ahead. Antenarr remembers the past days itself.")
    body += radio("receiver", t("Decoder (Enigma2)"), note, cfg["guide"] == "receiver", ' id="receiver"')
    for kind in KINDS if servers is None else servers:
        note = (t("Films from the TV guide {name} has for live television, with its channel logos. Only read, from the server "
                  "set under Connections.", name=kind.capitalize()) if servers is None else
                t("Films from the TV guide {name} has for live television, with its channel logos. Only read.",
                  name=kind.capitalize()))
        body += radio(kind, kind.capitalize(), note, cfg["guide"] == kind)
    body += ('<div id="link">' + field(e(t("XMLTV address")), "epg_url", "" if current else link, "url",
                                      'id="epg_url" placeholder="https://"') + "</div>")
    return body + (f'<div id="box">{receiver_fields(cfg, stored)}</div>' if box else "")


def bad_url(url):
    """A server address: just the protocol, name, port and maybe a directory. No password or parameters (e.g. a pasted token)."""
    try:
        p = urllib.parse.urlsplit(url)
        p.port  # a wrong port raises ValueError
    except ValueError:
        return True
    return (p.scheme not in ("http", "https") or not p.hostname or "@" in p.netloc or "?" in url or "#" in url
            or not re.fullmatch(r"[!-~]+", url))


def save_receiver(form, s):
    """Returns a list of problems and changes the receiver settings in s."""
    if "enigma2_url" not in form:  # a page opened before an update
        return []
    one = lambda name: form.get(f"enigma2_{name}", [""])[0]
    url, login, password, problems = one("url").strip().rstrip("/"), one("login").strip(), one("password"), []
    if url and bad_url(receiver.address(url)):
        problems.append(t("Receiver: the address must look like this: 192.168.1.50 or 192.168.1.50:80. Login and password have their own fields."))
        url = url.rpartition("@")[2]  # a password pasted with the address does not go back to the form
    if ":" in login or len(login) > 64 or len(password) > 200 or not (login + password).isprintable():
        problems.append(t("Receiver: the login or password has characters that are not allowed."))
    if password and not login:
        problems.append(t("Receiver: with a password, give the login too."))
    old = "" if one("clear") or not login or not url else s["password"]
    # a saved password must not go to another address
    if old and not password and receiver.address(url) != receiver.address(s["url"]):
        problems.append(t("Receiver: after changing the address, type the password again."))
    s.update(url=url, login=login, password=password or old)
    return problems


def link_picked(picked, typed, saved):
    """The address of a guide by link that a form means: a ready one from the list, or what the field has, where
    the saved address is shown with its secrets hidden."""
    if picked in guides.URLS:
        return picked
    return saved if typed == masked(saved) else typed


def guide_key(source):
    """Under which the ticks of a guide are kept. The address can carry a token: it is not written again."""
    kind = source.partition(":")[0]
    return kind if kind in tvguide.OWN else epg.source(source)


def other_guide(before, after):
    """Whether the ticks change hands: not at a new address of one receiver."""
    return bool(before and after) and guide_key(before) != guide_key(after)


def guide_check(form):
    """Which ticked channels the guide picked in an unsaved form lacks. Asks saved servers only, saves nothing."""
    cfg = config.load()
    one = lambda name: form.get(name, [""])[0].strip()
    picked, new = one("guide"), dict(cfg)
    if picked in tvguide.OWN:
        new["guide"] = picked
        server = cfg["enigma2" if picked == "receiver" else picked]
        if not server["url"] or picked != "receiver" and not server["key"]:
            return {"ok": False, "text": t("Its channels can be checked once the server or receiver is saved.")}
    else:
        new.update(guide="", epg_url=link_picked(picked, one("epg_url"), cfg["epg_url"]))
        if not re.fullmatch(r"https?://[!-~]+", new["epg_url"]):
            return {"ok": False, "text": t("The TV guide address must start with http:// or https://")}
    before, after = tvguide.chosen(cfg), tvguide.chosen(new)
    returned = cfg["kept_channels"].get(guide_key(after)) if other_guide(before, after) else None
    try:
        there = tvguide.offered(new)
    except Exception as ex:
        log.warning("TV guide, channels: %s", reason(ex))
        return {"ok": False, "text": t("Could not check which channels this guide has: {error}", error=reason(ex))}
    known = {**tvguide.remembered(), **epg.names()}
    ticks = returned or form.get("channel", [])
    gone = [c for c in ticks if c not in there]
    text = i18n.n(len(gone), "{count} ticked channel is not in this guide: {names}. Choose what to do with it.",
                  "{count} ticked channels are not in this guide: {names}. Choose what to do with them.",
                  names=", ".join(known.get(c, c) for c in gone)) if gone else t("This guide has all your ticked channels.")
    if returned:
        text = t("The ticks you had with this guide come back.") + " " + text
    answer = {"ok": not gone, "text": text}
    if gone:  # for the choice: which ones, whether any tick is left without them, and the channels to choose anew from
        often = collections.Counter(there.values())
        channels = [[c, f"{name} ({c})" if often[name] > 1 else name] for c, name in there.items()]
        answer.update(gone=gone, left=len(ticks) - len(gone), channels=sorted(channels, key=lambda c: c[1].casefold()))
    return answer


def untick(form):
    """"Untick the missing ones" of the chosen guide: the ticks as the list has them now, without those the guide
    lacks. Nothing else of the settings changes. Returns the problems."""
    cfg = config.load()
    gone = set(tvguide.missing(cfg) or ())
    if not gone:  # done already, or the guide is not downloaded
        return []
    left = [c for c in form.get("channel") or cfg["channels"] if c not in gone]
    if not left:
        return [t("Choose at least one channel.")]
    cfg["channels"] = left
    config.save(cfg)
    return []


class Handler(BaseHTTPRequestHandler):
    engine = None
    server_version = "antenarr"
    sys_version = ""
    timeout = 60

    def log_message(self, fmt, *args):
        pass

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionError, TimeoutError):  # the browser dropped the connection
            self.close_connection = True

    def session(self):
        """(session id, form token) or (None, None). Every visit keeps the session for another week."""
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            now = time.time()
            with LOCK:
                expiry, token, end = SESSIONS.get(value, (0, None, 0))
                if name == "antenarr" and expiry > now:
                    SESSIONS[value] = (min(now + SESSION_IDLE, end), token, end)
                    return value, token
        return None, None

    def own_form(self):
        """Whether the form was sent by this panel and not a foreign page. It covers signing in and the first password too,
        which have no token yet. Without both headers (e.g. curl) it lets through: that is not a browser."""
        site, origin = self.headers.get("Sec-Fetch-Site"), self.headers.get("Origin")
        if site:
            return site in ("same-origin", "none")
        hosts = (self.headers.get("Host"), self.headers.get("X-Forwarded-Host"))
        return not origin or urllib.parse.urlsplit(origin).netloc in [h for h in hosts if h]

    def reply(self, body="", status=200, location=None, cookie=None, kind="text/html; charset=utf-8", cache="no-store"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(303 if location else status)
        if location:
            self.send_header("Location", location)
        if cookie is not None:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            self.send_header("Set-Cookie", f"antenarr={cookie}; Path=/; HttpOnly; SameSite=Strict{secure}; "
                                           f"Max-Age={SESSION_LIFE if cookie else 0}")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)

    def login(self, location="/"):
        now = time.time()
        for sid in [s for s, (expiry, *_) in list(SESSIONS.items()) if expiry < now]:
            SESSIONS.pop(sid, None)
        sid = secrets.token_urlsafe(32)
        SESSIONS[sid] = (now + SESSION_IDLE, secrets.token_urlsafe(32), now + SESSION_LIFE)
        self.reply(location=location, cookie=sid)

    def gate(self, problem=(), status=200, language="", code=""):
        """The sign-in page, or the first password page, which also asks for the language and the setup code.
        problem: English texts, translated here. language and code: from the first password form or link."""
        cfg = config.load()
        first = not cfg["password"]
        if not first:
            shown = cfg["language"]
        elif language in i18n.LANGUAGES:
            shown = language
        else:
            shown = i18n.from_header(self.headers.get("Accept-Language"))
        rules = 'autocomplete="new-password" minlength="8"' if first else 'autocomplete="current-password"'
        with i18n.using(shown):
            intro = t("Set a panel password. At least 8 characters.") if first else t("Enter the panel password.")
            choice = setup = ""
            if first:
                options = "".join(f'<option value="{key}"{" selected" if key == shown else ""} lang="{key}">{name}</option>'
                                  for key, name in i18n.LANGUAGES.items())
                choice = f'<label class="field">{e(t("Language"))}<select name="language">{options}</select></label>'
                if not os.path.exists(config.path("setup-code")):  # asked for again after the service started
                    announce(self.server.server_port)
                code = code or urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("code", [""])[0]
                if same(code, config.setup_code()):  # from the link of the installer
                    setup = hidden("code", code)
                else:
                    hint = t("The installer printed a link with the code. It is also in the service log "
                             "(Docker: docker compose logs antenarr, otherwise: journalctl -u antenarr).")
                    setup = (field(e(t("Setup code")), "code", "", "text", 'required autocomplete="off"')
                             + f'<p class="note">{e(hint)}</p>')
            self.reply(small_page(t("Sign in"), (
                f'<form class="box" method="post" action="/{"start" if first else "login"}"><div class="brand">{brand()}</div>'
                f'<p>{e(intro)}</p>{errors([t(x) for x in problem])}' + choice + setup
                + field(e(t("New password") if first else t("Password")), "password", "", "password", f"required autofocus {rules}")
                + f'<button class="btn primary">{e(t("Save and enter") if first else t("Enter"))}</button></form>')), status)

    def failed(self, problem, status):
        self.reply(small_page(t("Error"), f'<div class="box"><div class="brand">{brand()}</div>{errors([problem])}'
                                          f'<a class="btn" href="/">{e(t("Back to the panel"))}</a></div>'), status)

    def safely(self, action):
        """An error in a view is a readable page, not a dropped connection."""
        try:
            action()
        except (ConnectionError, TimeoutError):
            raise
        except Exception as ex:
            log.error("panel error\n%s", scrub(traceback.format_exc()))
            self.failed(t("Something went wrong: {error}", error=reason(ex)), 500)

    def do_GET(self):
        self.safely(self.get)

    def do_POST(self):
        self.safely(self.post)

    def get(self):
        path, _, query = self.path.partition("?")
        if path in ("/health", "/zdrowie"):  # the second one: monitors set up before the rename
            return self.reply("ok")
        if path in ICONS:  # also before signing in
            name = ICONS[path]
            if config.current_theme == "turquoise":
                name = name.replace("icon-", "icon-turquoise-")
            with open(os.path.join(os.path.dirname(__file__), name), "rb") as fh:
                return self.reply(fh.read(), kind="image/png", cache="public, max-age=86400")
        sid, token = self.session()
        inside = sid and config.load()["password"]
        if path == "/manifest.webmanifest":
            return self.reply(manifest(), kind="application/manifest+json", cache="public, max-age=86400")
        if path.startswith("/poster/"):
            return self.poster(path) if inside else self.reply("", 401)
        if path.startswith("/cover/"):
            name = path.removeprefix("/cover/")
            known = inside and name in self.engine.radarr.posters()
            found = details.poster(name) if known else None
            return (self.reply(found[1], kind=found[0], cache="private, max-age=604800") if found else
                    self.reply("", 404 if inside else 401))
        if path.startswith("/logo/"):
            found = logos.image(path.removeprefix("/logo/")) if inside else None
            return (self.reply(found[1], kind=found[0], cache="private, max-age=86400") if found else
                    self.reply("", 404 if inside else 401))
        if not inside:
            return self.gate()
        if path == "/setup":
            return self.reply(wizard.page(self.engine, token, query))
        if path == "/radarr":
            q = urllib.parse.parse_qs(query)
            sort, words = by_rating(q.get("order", [""])[0]), q.get("q", [""])[0] if q.get("from") == ["program"] else None
            body = choose(self.engine, token, q.get("film", [""])[0], sort, words)
            return self.reply(body) if body else self.reply(location=missing_url(sort) if words is None else program_url(words))
        gone = urllib.parse.parse_qs(query).get("hidden", [""])[0]
        if path == "/":
            return self.reply(overview(self.engine, token, gone))
        if path == "/missing":
            sort = by_rating(urllib.parse.parse_qs(query).get("order", [""])[0])
            return self.reply(missing(self.engine, token, sort=sort, hidden_key=gone))
        if path == "/then":
            return self.reply(then_page(self.engine, token, query))
        if path == "/program":
            return self.reply(program.page(self.engine, token, query, gone))
        if path == "/thanks":  # its old address
            return self.reply(location="/mine")
        if path == "/settings" or path.startswith("/settings/"):
            topic = path.removeprefix("/settings").removeprefix("/")
            if topic and topic not in prefs.SCREENS:
                return self.reply(not_found(self.engine, token), 404)
            return self.reply(prefs.screen(self.engine, token, topic, saved="saved=1" in query))
        if path != "/mine":
            return self.reply(not_found(self.engine, token), 404)
        self.reply(mine(self.engine, token))

    def poster(self, path):
        try:
            found = poster(self.engine, path)
        except Exception as ex:
            log.warning("poster: %s", reason(ex))
            return self.reply("", 502)
        if not found:
            return self.reply("", 404)
        self.reply(found[1], kind=found[0], cache="private, max-age=86400")

    def hide(self, key, place, sort="", q=""):
        """"Not interested" in a film of the lists. Nothing is deleted anywhere."""
        st = self.engine.status
        found = [f for items in (*st.get("rows", {}).values(), st.get("missing", [])) for f in items if radarr.film_key(f) == key]
        if found:  # its addresses on the servers: they find it also under another title
            f = dict(found[0], links={url: url for x in found for url in x.get("links", {}).values()})
        else:  # a page older than the last pass
            title, _, year = key.rpartition("|")
            if not title or len(key) > 300 or not re.fullmatch(r"([0-9]{4})?", year):
                return self.reply(location=after_url(place, sort, q=q))
            f = {"title": title, "year": int(year) if year else None, "dir": []}
        key = unwanted.add(f)
        self.engine.nudge()  # the rows on the servers
        self.reply(location=after_url(place, sort, key, q))

    def add_movie(self, token, key, tmdb, sort="", q=None):
        f, cfg = lacking(self.engine, key), config.load()
        try:
            if not f or not re.fullmatch(r"[0-9]{1,9}", tmdb):
                raise RuntimeError(t("this film is no longer on the list, refresh the page"))
            added = self.engine.radarr.add(cfg, f, int(tmdb))
        except Exception as ex:
            log.warning("Radarr: %s", reason(ex))
            return self.problem(token, sort, t("Not added to Radarr: {error}", error=reason(ex)), q)
        if added:  # Radarr did not have it
            try:
                thanks.added(added, f["title"], bool(self.engine.holdings(cfg, {added["tmdb"]})))
            except Exception as ex:
                log.warning("thanks: %s", reason(ex))
        self.reply(location=missing_url(sort, f) if q is None else program_url(q, f))

    def problem(self, token, sort, text, q=None):
        """The list the film was on, with an error message."""
        if q is not None:
            return self.reply(program.page(self.engine, token, urllib.parse.urlencode({"q": q}), problems=[text]))
        self.reply(missing(self.engine, token, [text], sort))

    def start(self, value):
        """The first password. Nothing is hashed unless there is none yet and the setup code is right."""
        language = value("language") if value("language") in i18n.LANGUAGES else \
            i18n.from_header(self.headers.get("Accept-Language"))
        if config.load()["password"]:
            return self.reply(location="/")
        if not may_try(self.client_address[0]):
            return self.gate([mark("Too many attempts. Try again in 5 minutes.")], 429, language)
        code = value("code").strip()
        if not same(code, config.setup_code()):
            return self.gate([mark("Wrong setup code.")], 403, language)
        if len(value("password")) < 8:
            return self.gate([mark("The password is too short.")], language=language, code=code)
        password = hash_password(value("password"))
        with config.LOCK:  # two first visits at once: only one sets the password
            cfg = config.load()
            first = not cfg["password"]
            if first:
                cfg.update(password=password, language=language)
                config.save(cfg)
                config.forget_setup_code()
        if not first:
            return self.reply(location="/")
        with LOCK:
            TRIES.pop(self.client_address[0], None)
        self.engine.refresh()  # the language decides the row names and, for Polish, the TV guide
        new = not any(cfg[kind]["url"] for kind in KINDS)  # only a new password on a set up install: no wizard
        self.login("/setup" if new else "/")

    def rehash(self, password, saved):
        """A password kept from an earlier version gets today's hashing, at the first sign-in."""
        better = hash_password(password)
        with config.LOCK:
            cfg = config.load()
            if cfg["password"] == saved:  # not changed in the meantime
                config.save(dict(cfg, password=better))

    def post(self):
        path = urllib.parse.urlsplit(self.path).path
        length = self.headers.get("Content-Length") or "0"
        if not re.fullmatch(r"[0-9]{1,9}", length) or int(length) > 200_000:
            return self.reply(t("too big"), 413)
        form = urllib.parse.parse_qs(self.rfile.read(int(length)).decode("utf-8", "replace"))
        value = lambda name: form.get(name, [""])[0]
        if not self.own_form():
            return self.failed(t("The form came from another page. Open the panel and try again."), 403)
        if path == "/start":
            return self.start(value)
        saved = config.load()["password"]
        if path == "/login" and saved:
            if not may_try(self.client_address[0]):
                return self.gate([mark("Too many attempts. Try again in 5 minutes.")], 429)
            if check_password(value("password"), saved):
                with LOCK:
                    TRIES.pop(self.client_address[0], None)
                if old_hash(saved):
                    self.rehash(value("password"), saved)
                return self.login()
            time.sleep(2)
            return self.gate([mark("Wrong password.")])
        sid, token = self.session()
        if not sid or not saved or not same(value("token"), token):
            return self.reply(location="/")
        if path == "/logout":
            SESSIONS.pop(sid, None)
            return self.reply(location="/", cookie="")
        if path == "/refresh":
            self.engine.refresh()
            time.sleep(1)
            return self.reply(location="/")
        if path == "/radarr":
            words = value("q") if value("from") == "program" else None
            return self.add_movie(token, value("film"), value("tmdb"), by_rating(value("order")), words)
        if path == "/hide":
            return self.hide(value("film"), value("from"), by_rating(value("order")), value("q"))
        if path == "/unhide":
            unwanted.remove(value("film"))
            self.engine.nudge()
            return self.reply(location=after_url(value("from"), by_rating(value("order")), q=value("q")))
        if path == "/setup":
            location, body = wizard.send(self.engine, token, form)
            return self.reply(location=location) if location else self.reply(body)
        if path == "/guide-check":
            return self.reply(json.dumps(guide_check(form)), kind="application/json")
        if path == "/settings":  # a page open since before the Settings were split into screens
            return self.reply(prefs.screen(self.engine, token, problems=[t(
                "This page was open since before an update, so nothing was saved. Open the topic and save there.")]))
        if path.startswith("/settings/") and (topic := path.removeprefix("/settings/")) in prefs.SAVERS:
            with config.LOCK:
                problems, draft = prefs.save(topic, form)
            if problems:
                return self.reply(prefs.screen(self.engine, token, topic, problems, draft))
            self.engine.refresh()
            then = value("then")  # the page the user was leaving for
            return self.reply(location=then if re.fullmatch(prefs.THEN, then) else f"/settings/{topic}?saved=1")
        if path == "/untick":
            with config.LOCK:
                problems = untick(form)
            if problems:
                return self.reply(prefs.screen(self.engine, token, "tv", problems))
            self.engine.refresh()
            return self.reply(location="/settings/tv")
        if path == "/password":
            if not may_try(self.client_address[0]):
                return self.reply(prefs.screen(self.engine, token, "account", [t("Too many attempts. Try again in 5 minutes.")]), 429)
            if not check_password(value("old"), saved):
                return self.reply(prefs.screen(self.engine, token, "account", [t("The password was not changed: the current one is different.")]))
            if len(value("new")) < 8:
                return self.reply(prefs.screen(self.engine, token, "account", [t("The password was not changed: the new one is too short.")]))
            password = hash_password(value("new"))
            with config.LOCK:
                config.save(dict(config.load(), password=password))
            with LOCK:
                TRIES.pop(self.client_address[0], None)
            SESSIONS.clear()
            return self.reply(location="/")
        self.reply(location="/")


class Panel(ThreadingHTTPServer):
    """A thread per connection, so both their number and their time are limited: a slow or busy sender
    cannot take all the memory. The limits leave room for a reverse proxy, which asks for a page full of
    posters at once and for everyone from one address."""
    OPEN, OPEN_PER_ADDRESS, SECONDS = 256, 128, 120

    def __init__(self, address, handler):
        self.open = {}  # connection -> (deadline, sender's address)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        senders = [sender for _, sender in list(self.open.values())]
        if len(senders) >= self.OPEN or senders.count(client_address[0]) >= self.OPEN_PER_ADDRESS:
            return self.shutdown_request(request)
        self.open[request] = time.monotonic() + self.SECONDS, client_address[0]
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        self.open.pop(request, None)
        super().shutdown_request(request)

    def service_actions(self):
        """Run by serve_forever twice a second: ends connections that last too long."""
        super().service_actions()
        now = time.monotonic()
        for request, (deadline, _) in list(self.open.items()):
            if deadline < now:
                try:
                    request.shutdown(socket.SHUT_RDWR)
                except OSError:  # already closed
                    pass


def serve(engine, port):
    Handler.engine = engine
    Panel(("0.0.0.0", port), Handler).serve_forever()
