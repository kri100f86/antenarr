"""The "Guide" screen: the films of this evening and of tomorrow, each with how to open it or get it, and a search."""
import time, urllib.parse
from datetime import datetime, timedelta, time as hour

from . import config, radarr, unwanted, web
from .engine import day
from .i18n import mark, t
from .match import norm

EVENING = hour(19, 45)  # "from about 8 p.m."
FOUND = 40  # the search shows no more


def once(items):
    """The first showing of each film."""
    seen = {}
    for f in items:
        seen.setdefault((f["title"], f["year"]), f)
    return list(seen.values())


def start(f):
    return f["start"]


def evenings(items, now, day_start):
    """What is still to see this evening, and all of tomorrow. The day is the TV day, which runs into the night."""
    today = day(now, day_start)
    since = datetime.combine(today, EVENING).timestamp()
    on = lambda wanted: sorted((f for f in items if day(f["start"], day_start) == wanted), key=start)
    return once(f for f in on(today) if f["start"] >= since and f["stop"] > now), once(on(today + timedelta(days=1)))


def search(items, words, now):
    """Films with these words in the title: the coming ones, then the ones that have been on, the last first."""
    hits = [f for f in items if words in norm(f["title"])]
    ahead = sorted((f for f in hits if f["stop"] > now), key=start)
    return once(ahead + sorted((f for f in hits if f["stop"] <= now), key=start, reverse=True))[:FOUND]


def cards(engine, cfg, token, items, q):
    """A film in the library opens; a missing one can be added to Radarr; both say when they are on again."""
    lost = {radarr.film_key(f): f for f in engine.status.get("missing", [])}
    helper, gone = radarr.ready(cfg), unwanted.films()
    repeats, pictures = web.Repeats(time.time()), config.load_json("logos.json", {})
    out = []
    for f, found in zip(items, engine.find_all(cfg, items)):
        if not unwanted.visible([dict(f, links=found["links"])], gone):  # hidden under its name on a server
            continue
        hide = web.hide_button(token, f, "program", q=q)
        first = lost.get(radarr.film_key(f))  # the showing the missing list has, which Radarr is asked about
        if found["links"] or not first:
            out.append(web.then_card(f, found, pictures, repeats, hide))
            continue
        entry = engine.radarr.entry(cfg, first) if helper else None
        add = web.radarr_action(engine, cfg, token, first, named=False, q=q) if helper else ""
        action = f'{web.repeat(repeats, f)}<div class="act">{add}<span class="grow"></span>{hide}</div>'
        out.append(web.miss_card(f, *radarr.shown(entry, f), pictures, action))
    return out


def part(engine, cfg, token, key, name, title, items, q, nothing, every):
    """every: the same list with the hidden films in it, to tell "none" from "none that is wanted"."""
    out = cards(engine, cfg, token, items, q)
    if not out:
        nothing = web.only_hidden() if every else nothing
        return f'<section class="sec" id="{key}"><header><h2>{web.icon(name)}{web.e(title)}</h2></header>{nothing}</section>'
    return web.section(key, name, title, len(out), f'<div class="missgrid">{"".join(out)}</div>')


def page(engine, token, query="", hidden_key="", problems=()):
    q = urllib.parse.parse_qs(query).get("q", [""])[0].strip()[:100]
    cfg, now, e = config.load(), time.time(), web.e
    body = web.errors(problems)
    body += (f'<form class="find" method="get" action="/program" role="search"><input type="search" name="q" value="{e(q)}" '
             f'placeholder="{e(t("Find a film in the guide"))}" aria-label="{e(t("Find a film in the guide"))}" maxlength="100">'
             f'<button class="btn">{web.icon("search")}{e(t("Search"))}</button></form>'
             f'<p class="then"><a class="btn" href="/then">{web.icon("past")}{e(t("What was on?"))}</a></p>')
    everything = config.load_json("films.json", {}).get("data") or []
    films = unwanted.visible(everything)
    if engine.radarr.error and radarr.ready(cfg):
        body += web.errors([f"Radarr: {engine.radarr.error}"])
    if not everything:
        body += web.unready(cfg) or web.empty("alert", t("No TV guide yet"),
                                              t('The list appears after a successful update. Details are in "Now".'))
    elif q and norm(q):
        nothing = web.empty("search", t("No such film in the guide"), t("The search looks at the titles of films on your channels."))
        body += (f'<p class="hint"><a href="/program">{e(t("Show this evening and tomorrow"))}</a></p>'
                 + part(engine, cfg, token, "found", "search", t("Found"), search(films, norm(q), now), q, nothing,
                        search(everything, norm(q), now)))
    else:
        tonight, tomorrow = evenings(films, now, cfg["day_start"])
        all_tonight, all_tomorrow = evenings(everything, now, cfg["day_start"])
        body += (f'<nav class="chips" aria-label="{e(t("Day"))}"><a href="#tonight">{e(t("This evening"))}</a>'
                 f'<a href="#tomorrow">{e(t("Tomorrow"))}</a></nav>')
        body += part(engine, cfg, token, "tonight", "tv", t("This evening"), tonight, q,
                     web.empty("film", t("No more films this evening"), t("Only films from your channels are here.")),
                     all_tonight)
        body += part(engine, cfg, token, "tomorrow", "cal", t("Tomorrow"), tomorrow, q,
                     web.empty("film", t("No films for tomorrow yet"), t("Only films from your channels are here.")),
                     all_tomorrow)
    body += web.toast(token, hidden_key, "program", q=q)
    return web.page(engine, token, "/program", t("Guide"), "cal", body)
