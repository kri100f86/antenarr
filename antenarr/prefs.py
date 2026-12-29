"""The Settings: a short list of topics, each on its own screen with its own "Save".

A screen saves only what it shows. Its form names the groups of fields it has (the hidden "shown"), and a group it
does not name stays as it was. So a form of another screen, an old page or a cut request cannot switch a server
off, clear the chosen libraries or channels, or put a number back to its default."""
import collections, functools, re

from . import config, epg, guides, i18n, radarr, receiver, tvguide, unwanted, web
from .i18n import mark, t
from .servers import KINDS, reason

TOPICS = ("tv", "view", "collections", "connections", "account")  # the list, in this order
DEVICES = (*KINDS, "radarr", "decoder")  # under Connections
TITLES = {"tv": (mark("Guide and channels"), "antenna"), "view": (mark("App view"), "tv"),
          "collections": (mark("Plex and Jellyfin collections"), "rows"), "connections": (mark("Connections"), "server"),
          "account": (mark("Account"), "lock"), "plex": ("Plex", "server"), "jellyfin": ("Jellyfin", "server"),
          "radarr": ("Radarr", "plus"), "decoder": (mark("Decoder"), "antenna")}
LOOKS = {"default": mark("Default"), "turquoise": mark("Turquoise")}  # config.THEMES
LINK_NOTE = mark('Fill in only if your browser cannot open the address above (for example localhost or a container name). '
                 '"Show in Radarr" opens this one.')
SECONDS = 5  # a screen of one device waits this long for it; the lists never ask a device
# where a saved form may go on to: a page of the panel
THEN = r"/(settings(/[a-z]+)?|missing|program|mine|then|setup)?(#[a-z]+)?"


# Saving: one function per screen

def _one(form, name):
    return form.get(name, [""])[0].strip()


def _number(form, name, low, high, now, problems):
    """A number field. An absent or empty one leaves the value as it is."""
    text = _one(form, name)
    if not text:
        return now
    if not re.fullmatch(r"-?[0-9]{1,9}", text):
        problem = t("The number of days, the hour and the minutes must be numbers.")
        if problem not in problems:
            problems.append(problem)
        return now
    return min(high, max(low, int(text)))


def _connection(kind, form, s, problems):
    """The address, the key and the switch of a server form, checked. An empty key field keeps the saved key."""
    url, key = _one(form, f"{kind}_url").rstrip("/"), _one(form, f"{kind}_key")
    name, on = kind.capitalize(), bool(_one(form, f"{kind}_on"))
    if url and web.bad_url(url):
        problems.append(t("{name}: the address must look like this: http://ADDRESS:PORT", name=name))
    if key and not re.fullmatch(r"[\w.~-]+", key, re.ASCII):
        problems.append(t("{name}: the token or key has characters that are not allowed.", name=name))
    if on and not (url and (key or s["key"])):
        problems.append(t("{name}: an enabled server needs an address and a token or key.", name=name))
    if s["url"] and not url:
        # without the address the collections could no longer be removed from the server
        if any(config.load_json("state.json", {}, strict=True).get(kind, {}).values()):
            problems.append(t("{name}: first turn the server off and save, and clear the address once the collections are removed.", name=name))
        s["key"] = key = ""
    # a saved token must not go to another address
    if url != s["url"] and s["key"] and not key:
        problems.append(t("{name}: after changing the address, type the token or key again.", name=name))
    return url, key, on


def _server(kind, form, shown, cfg, problems):
    if kind not in shown:
        return
    s = cfg[kind]
    url, key, on = _connection(kind, form, s, problems)
    # the library id goes into a file name and a request address
    libs = [x for x in dict.fromkeys(form.get(f"{kind}_lib", [])) if re.fullmatch(r"[A-Za-z0-9-]{1,64}", x)]
    s.update(on=on, url=url, key=key or s["key"], libraries=libs)
    if cfg["guide"] == kind and not (s["url"] and s["key"]):
        problems.append(t("{name}: the TV guide comes from this server, so it needs an address and a token or key.",
                          name=kind.capitalize()))


def _radarr(form, shown, cfg, problems):
    if "radarr" not in shown:
        return
    s = cfg["radarr"]
    url, key, on = _connection("radarr", form, s, problems)
    profile, folder, same_place = _one(form, "radarr_profile"), _one(form, "radarr_folder")[:500], url == s["url"]
    link = _one(form, "radarr_link").rstrip("/")  # only for the browser: the key never goes there
    if link and web.bad_url(link):
        problems.append(t("Radarr: the address for links must look like this: http://ADDRESS:PORT"))
    s.update(on=on, url=url, link=link, key=key or s["key"], search=bool(_one(form, "radarr_search")),  # another Radarr: other profiles and folders
             profile=int(profile) if same_place and re.fullmatch(r"[0-9]{1,9}", profile) else 0,
             folder=folder if same_place else "")


def _decoder(form, shown, cfg, problems):
    if "decoder" not in shown:
        return
    # an emptied field is not sent by the browser at all
    problems += web.save_receiver({"enigma2_url": [""], **form}, cfg["enigma2"])
    if cfg["guide"] == "receiver" and not cfg["enigma2"]["url"]:
        problems.append(t("Receiver: enter the address."))


def _view(form, shown, cfg, problems):
    if _one(form, "home_shown"):  # an unticked box is not sent, so this says that the boxes were there
        cfg["home"] = {**cfg["home"], **{key: key in form.get("home", []) for key in config.DEFAULTS["home"]}}
    if _one(form, "language") in i18n.LANGUAGES:
        cfg["language"] = _one(form, "language")
    if _one(form, "theme") in config.THEMES:
        cfg["theme"] = _one(form, "theme")


def _collections(form, shown, cfg, problems):
    for key in config.ROWS:
        if f"row_{key}" not in shown:
            continue
        name = _one(form, f"row_{key}_name")[:60]
        # a default name is not stored, so it follows the language and the number of days
        cfg["rows"][key] = {"on": bool(_one(form, f"row_{key}_on")), "name": "" if config.is_default_name(key, name) else name,
                            **{place: bool(_one(form, f"row_{key}_{place}")) for place in config.PLACES}}
    cfg["days"] = _number(form, "days", 1, 7, cfg["days"], problems)


def _tv(form, shown, cfg, problems):
    """The guide and the channels of it, saved together."""
    before = tvguide.chosen(cfg)
    cfg["day_start"] = _number(form, "day_start", 0, 12, cfg["day_start"], problems)
    cfg["interval_min"] = _number(form, "interval_min", 1, 120, cfg["interval_min"], problems)
    url, picked = _one(form, "epg_url"), _one(form, "guide")
    if picked or url:
        if picked:
            cfg["guide"] = picked if picked in tvguide.OWN else ""
        if cfg["guide"] in tvguide.OWN:  # the link stays as it is, for the way back
            if cfg["guide"] == "receiver":
                if not cfg["enigma2"]["url"]:
                    problems.append(t("Receiver: enter the address."))
            elif not (cfg[cfg["guide"]]["url"] and cfg[cfg["guide"]]["key"]):
                problems.append(t("{name}: for its TV guide, type the address and the token or key under Connections.",
                                  name=cfg["guide"].capitalize()))
        else:
            url = web.link_picked(picked, url, cfg["epg_url"])
            if url != cfg["epg_url"] and "***" in url:
                problems.append(t("Type the whole TV guide address again: *** only stands for its hidden part."))
            # a new install in English has no TV guide yet: the rest can be saved first
            if (url or cfg["epg_url"]) and not re.fullmatch(r"https?://[!-~]+", url):
                problems.append(t("The TV guide address must start with http:// or https://"))
            cfg["guide_country"] = guides.country_of(url, _one(form, "guide_country") or cfg["guide_country"])
            cfg["epg_url"] = url
    had, listed = cfg["channels"], "channels" in shown
    chosen, after = form.get("channel", []) if listed else had, tvguide.chosen(cfg)
    switched = web.other_guide(before, after)
    # what to do with the ticks the new guide lacks, picked under the list of them that /guide-check gave
    choice = _one(form, "gone") if before != after else ""
    # "fresh": the form has the channels chosen anew, which the ticks of an earlier time must not replace
    cfg["channels"] = (switched and choice != "fresh" and cfg["kept_channels"].get(web.guide_key(after))) or chosen
    if choice == "drop":
        lacked = set(form.get("lacked", []))
        cfg["channels"] = [c for c in cfg["channels"] if c not in lacked]
    if listed and not cfg["channels"] and (had or epg.channels()):
        problems.append(t("Choose at least one channel."))
    left = had if choice == "fresh" else chosen or had
    if switched and left:  # the ticks of the guide left are kept for the way back
        kept = cfg["kept_channels"]
        kept.pop(web.guide_key(before), None)
        kept[web.guide_key(before)] = left
        for old in list(kept)[:-8]:
            del kept[old]
    if problems and choice:  # the list comes back as it was, and the choice is to be made again
        cfg["channels"] = had if choice == "fresh" else chosen


SAVERS = {"tv": _tv, "view": _view, "collections": _collections, "radarr": _radarr, "decoder": _decoder,
          **{kind: functools.partial(_server, kind) for kind in KINDS}}


def save(topic, form):
    """Saves the screen of a topic. Returns (problems, settings with the form in them)."""
    cfg, problems = config.load(), []
    SAVERS[topic](form, set(form.get("shown", [])), cfg, problems)
    if not problems:
        config.save(cfg)
    return problems, cfg


# The list of topics. States come from the saved settings and the last pass: nothing is asked of a device.

def _device(engine, cfg, key):
    """(state in words, something is wrong, it is in use)."""
    status = engine.status
    if key == "decoder":
        if not cfg["enigma2"]["url"]:
            return t("not connected"), False, False
        if cfg["guide"] != "receiver":
            return t("saved"), False, True
        if status.get("fix") == "guide":
            return t("no TV guide from it"), True, True
        return (t("connected") if status.get("rows") else t("not checked yet")), False, True
    s = cfg[key]
    if not (s["url"] and s["key"]):
        return t("not connected"), False, False
    if not s["on"]:
        return t("switched off"), False, False
    if key == "radarr":
        ok, bad = engine.radarr.name and not engine.radarr.error, engine.radarr.error
    else:
        ok = key in status.get("servers", {})
        bad = not ok and key in status.get("failed", [])
    return (t("no connection") if bad else t("connected") if ok else t("not checked yet")), bool(bad), True


def _device_name(key):
    return t("Decoder") if key == "decoder" else key.capitalize()


def _state(engine, cfg, topic):
    """(a line about a topic, something is wrong)."""
    if topic == "tv":
        url, guide = cfg["epg_url"], cfg["guide"]
        country = guides.country_of(url, cfg["guide_country"])
        if guide in tvguide.OWN:
            source = t("Decoder") if guide == "receiver" else guide.capitalize()
        elif country:
            source = next(t(name) for code, name, _ in guides.COUNTRIES if code == country)
        elif url:
            source = t("Own link")
        else:
            return t("No TV guide"), True
        parts = [source, i18n.n(len(cfg["channels"]), "{count} channel", "{count} channels")]
        fix = engine.status.get("fix")
        wrong = t("not working") if fix == "guide" else t("check the channels") if fix == "channels" else ""
        if not wrong and (gone := tvguide.missing(cfg)):
            wrong = i18n.n(len(gone), "{count} not in the guide", "{count} not in the guide")
        return " · ".join(parts + [wrong] if wrong else parts), bool(wrong)
    if topic == "view":
        parts = [i18n.LANGUAGES[cfg["language"]], t(LOOKS[cfg["theme"]])]
        if count := len(unwanted.films()):
            parts.append(i18n.n(count, "{count} hidden film", "{count} hidden films"))
        return " · ".join(parts), False
    if topic == "collections":
        rows = sum(bool(cfg["rows"][key]["on"]) for key in config.ROWS)
        if not rows:
            return t("All rows off"), False
        return " · ".join((i18n.n(rows, "{count} row on", "{count} rows on"),
                           i18n.n(cfg["days"], "last {count} day", "last {count} days"))), False
    if topic == "connections":
        states = {key: _device(engine, cfg, key) for key in DEVICES}
        if wrong := [f"{_device_name(key)}: {text}" for key, (text, bad, _) in states.items() if bad]:
            return ", ".join(wrong), True
        used = [_device_name(key) for key, (_, _, on) in states.items() if on]
        return (", ".join(used) if used else t("Nothing is connected")), not used
    return t("Password and sign-out"), False


def _link(url, picture, title, state, bad):
    tone = ' class="bad"' if bad else ""
    return (f'<a class="tlink" href="{url}">{web.icon(picture)}<span><b>{web.e(title)}</b>'
            f'<small{tone}>{web.e(state)}</small></span><span class="go" aria-hidden="true">›</span></a>')


def _list(engine, token, cfg, problems):
    e = web.e
    body = web.errors(problems) + '<nav class="topics">' + "".join(
        _link(f"/settings/{topic}", TITLES[topic][1], t(TITLES[topic][0]), *_state(engine, cfg, topic))
        for topic in TOPICS) + "</nav>"
    body += (f'<p class="note wizlink"><a class="btn sm" href="/setup">{e(t("Run the setup wizard again"))}</a>'
             f'<span>{e(t("Step by step, with your present choices. Nothing is reset."))}</span></p>')
    return web.page(engine, token, "/settings", t("Settings"), "gear", body)


# The screens. Each gives the parts of the frame: lead, cards, how, advanced, after.

def _guide_screen(engine, token, cfg, stored, draft):
    e, icon, hidden = web.e, web.icon, web.hidden
    known = epg.names()
    source = tvguide.chosen(stored)
    ready = epg.current(source)  # not right after a change of the guide: the old list is still on disk
    every = cfg["channels"] + [c for c in known if ready and c not in cfg["channels"]]
    often = collections.Counter(known.values())  # two channels with one name are told apart by the identifier
    absent = tvguide.remembered()  # names of ticks that this guide lacks
    labels = {c: f"{known[c]} ({c})" if often[known.get(c)] > 1 else known.get(c) or absent.get(c, c) for c in every}

    guide = f'<section class="card wide" id="guide"><h2>{icon("antenna")}{e(t("Source of the guide"))}</h2>'
    changed = tvguide.chosen(cfg) != source
    # a new address in a form with errors is what the user has just typed
    link = cfg["epg_url"] if cfg["epg_url"] != stored["epg_url"] else web.masked(cfg["epg_url"])
    guide += web.guide_picker(cfg, stored, link, box=False)
    if not stored["enigma2"]["url"]:
        guide += (f'<p class="note">{e(t("To take the guide from the decoder, connect it first."))} '
                  f'<a href="/settings/decoder">{e(t("Connect the decoder"))}</a></p>')
    if stored["channels"]:  # shown by the script when another guide is picked
        warning = t("Each guide names channels its own way. After saving, check the ticked channels: "
                    "a channel the new guide does not have brings no films. Your ticks for the present guide "
                    "are kept for the way back.")
        choices = "".join(
            f'<label class="check"><input type="radio" name="gone" value="{value}" data-hint="{e(hint)}"'
            f'{" checked" if value == "drop" else ""} disabled><span>{e(text)}</span></label>'
            for value, text, hint in (
                ("drop", t("Untick the missing ones"),
                 t("Saving unticks them. The ticks of the present guide are kept for the way back.")),
                ("fresh", t("Choose channels anew"), t("Tick at least one channel under “Choose channels”, then save.")),
                ("keep", t("Keep and skip"), t("They stay ticked and this guide skips them."))))
        url = stored["epg_url"]
        listed = guides.country_of(url, stored["guide_country"])
        saved = stored["guide"] if stored["guide"] in tvguide.OWN else url if listed else "own"
        guide += (f'<div class="err" role="alert" id="switched" data-saved="{e(saved)}" data-link="{e("" if listed else web.masked(url))}" '
                  f'data-busy="{e(t("Checking which ticked channels this guide has…"))}" '
                  f'data-failed="{e(t("Could not check. Refresh the page and try again."))}"{"" if changed else " hidden"}>'
                  f'{icon("alert")}<span>{e(warning)}</span>'
                  f'<div class="checks" id="gone" role="radiogroup" aria-label="{e(t("The missing channels"))}" hidden>'
                  f'{choices}<p class="note"></p></div>'
                  f'<button type="button" class="btn sm" hidden>{e(t("Do not change the guide"))}</button></div>')
    guide += "</section>"

    count = t("Selected: {count}", count=len(cfg["channels"]))
    counted = f' data-count="{e(t("Selected: {count}", count="{}"))}"'  # the script counts the ticks
    card = (f'<section class="card wide" id="chosen"><h2>{icon("rows")}{e(t("Channels"))}'
            f'<span class="pill"{counted}>{e(count)}</span></h2>{hidden("shown", "channels")}')
    if not tvguide.chosen(cfg):
        card += f'<p class="note">{e(t("Choose a TV guide or type your own link, then save. Channels appear here after that."))}</p>'
    elif source and not ready:
        wait = t("The channel list of this guide is not downloaded yet. Reload the page in a moment; "
                 "if this stays, the start page says why.")
        card += f'<p class="note">{e(wait)}</p>'
    if gone := tvguide.missing(stored):
        note = i18n.n(len(gone), "{count} ticked channel is not in this TV guide and is skipped: {names}. It stays ticked "
                      "for a guide that has it.", "{count} ticked channels are not in this TV guide and are skipped: {names}. "
                      "They stay ticked for a guide that has them.",
                      names=", ".join(labels.get(c) or absent.get(c, c) for c in gone))
        button = (f'<button class="btn sm" form="untick">{e(t("Untick the missing ones"))}</button>'
                  if len(gone) < len(stored["channels"]) else "")  # never all of them: the list cannot be empty
        card += f'<div id="lacking"><p class="note">{e(note)}</p>{button}</div>'
    if every:
        card += f'<a class="btn" href="#channels" data-open>{icon("search")}{e(t("Choose channels"))}</a>'
    search = e(t("Search channels"))
    card += (f'<div class="picker" id="picker"><h2 id="channels">{e(t("Choose channels"))}</h2>'
             f'<div class="search">{icon("search")}<input type="search" id="search" placeholder="{search} ({len(every)})" '
             f'aria-label="{search}"></div><label class="check only"><input type="checkbox" id="only">'
             f'<span>{e(t("Only selected"))}</span></label><p class="note" id="none" hidden>{e(t("No such channel."))}</p>'
             f'<div class="channels">' + "".join(web.check("channel", c, c in cfg["channels"], labels[c]) for c in every)
             + f'</div><div class="pickfoot"><span class="note"{counted}>{e(count)}</span>'
             f'<a class="btn primary" href="#chosen" data-close>{e(t("Done"))}</a></div></div></section>')

    advanced = (web.field(e(t("The TV day starts at the hour")), "day_start", cfg["day_start"], "number", 'min="0" max="12"')
                + web.field(e(t("Refresh every (minutes)")), "interval_min", cfg["interval_min"], "number", 'min="1" max="120"'))
    how = (t("Only films on the ticked channels count."),
           t("Before another guide is saved, Antenarr shows which ticked channels it lacks. The ticks of each guide are kept for the way back."),
           t("The listed guides are services of others, with their own terms, for your own use."))
    return {"lead": t("Films come from this guide, from the ticked channels."), "cards": guide + card, "how": how,
            "advanced": advanced,
            "after": f'<form id="untick" method="post" action="/untick" hidden>{hidden("token", token)}</form>'}


def _view_screen(engine, token, cfg, stored, draft):
    e, icon, hidden = web.e, web.icon, web.hidden
    options = "".join(f'<option value="{code}"{" selected" if code == cfg["language"] else ""} lang="{code}">{name}</option>'
                      for code, name in i18n.LANGUAGES.items())
    themes = "".join(f'<option value="{code}"{" selected" if code == cfg["theme"] else ""}>{e(t(name))}</option>'
                     for code, name in LOOKS.items())
    cards = (f'<section class="card wide" id="language"><h2>{icon("gear")}{e(t("Language and appearance"))}</h2>'
             f'<label class="field">{e(t("Language"))}<select name="language">{options}</select></label>'
             f'<label class="field">{e(t("Appearance"))}<select name="theme">{themes}</select></label></section>')
    items = {"tiles": t("Tiles with numbers"), **{key: config.row_name(cfg, key) for key in config.ROWS}}
    only_here = t("Gone only in Antenarr")
    boxes = "".join(
        f'<label class="check hides"><input type="checkbox" name="home" value="{key}"{" checked" if cfg["home"][key] else ""}>'
        f'<span>{e(text)}<small>{e(only_here)}</small></span></label>' for key, text in items.items())
    cards += (f'<section class="card wide" id="home"><h2>{icon("tv")}{e(t("Home page"))}</h2>{hidden("home_shown", 1)}'
              f'<div class="checks">{boxes}</div>'
              f'<p class="note">{e(t("A row switched off under collections does not show here either."))}</p></section>')
    how = (t("This changes only what you see in Antenarr. Rows and collections in Plex and Jellyfin stay unchanged."),)
    return {"lead": t("How Antenarr looks. The language also names the rows in Plex and Jellyfin."), "cards": cards,
            "how": how, "after": _unwanted_card(token)}


def _unwanted_card(token):
    """The films marked "Not interested", to bring back. Outside the form: each button has its own."""
    e = web.e
    items = unwanted.films()
    rows = "".join(
        f'<li><span>{e(x["title"])}{e(" (" + str(x["year"]) + ")" if x["year"] else "")}</span>'
        f'{web.unhide_button(token, x["key"], "settings", "", t("Restore"))}</li>' for x in items)
    note = (t("These films are left out of the lists and of the rows in Plex and Jellyfin. Nothing was deleted.") if items else
            t('Nothing is hidden. "Not interested" on a film card hides a film.'))
    return (f'<div class="set topic" id="unwanted"><section class="card wide"><h2>{web.icon("hide")}{e(t("Hidden films"))}'
            f'<span class="pill">{web.films_count(len(items))}</span></h2><p class="note">{e(note)}</p>'
            + (f'<ul class="kept">{rows}</ul>' if rows else "") + "</section></div>")


def _collections_screen(engine, token, cfg, stored, draft):
    e, icon, hidden = web.e, web.icon, web.hidden
    cards = (f'<div class="warn">{icon("alert")}<span>{e(t("Turning a row off removes its collection from Plex and Jellyfin."))}</span></div>'
             f'<section class="card wide" id="rows"><h2>{icon("rows")}{e(t("Rows"))}</h2>')
    for key in config.ROWS:
        row, default, name = cfg["rows"][key], config.default_name(key, cfg["days"]), config.row_name(cfg, key)
        places = "".join(web.check(f"row_{key}_{place}", 1, row[place], t(text)) for place, text in web.PLACE_NAMES.items())
        cards += (f'<div class="row" role="group" aria-label="{e(default)}">{hidden("shown", f"row_{key}")}'
                  f'{web.switch(f"row_{key}_on", row["on"], f"<span>{e(name)}</span>")}'
                  f'<details class="rowmore"><summary>{e(t("Name and places"))}</summary>'
                  f'<input type="text" name="row_{key}_name" value="{e(name)}" maxlength="60" '
                  f'aria-label="{e(t("Name of the row {name}", name=default))}"><div class="checks">{places}</div></details></div>')
    cards += (web.field(e(t("How many last days (1-7)")), "days", cfg["days"], "number", 'min="1" max="7"')
              + f'<p class="note">{e(t("For the last days row (today not counted) and the Missing list."))}</p></section>')
    how = (t("The boxes under a name say where Plex shows the row. With none, only the collection in the library is left."),
           t("Jellyfin shows rows as collections, without its own rows on the home screen."))
    return {"lead": t("Antenarr keeps these rows as collections in Plex and Jellyfin."), "cards": cards, "how": how}


def _connections_screen(engine, token, cfg, stored, draft):
    cards = '<nav class="topics">' + "".join(
        _link(f"/settings/{key}", TITLES[key][1], _device_name(key), *_device(engine, stored, key)[:2])
        for key in DEVICES) + "</nav>"
    return {"lead": t("Servers and devices Antenarr talks to."), "cards": cards}


def _again(topic):
    return f'<a class="btn sm" href="/settings/{topic}">{web.icon("refresh")}{web.e(t("Check again"))}</a>'


def _found(text):
    return f'<div class="status"><span class="dot"></span>{web.e(text)}</div>'


def _server_screen(kind, engine, token, cfg, stored, draft):
    e, icon, hidden, field = web.e, web.icon, web.hidden, web.field
    s = cfg[kind]
    keep = "".join(hidden(f"{kind}_lib", x) for x in s["libraries"])  # when the list cannot be shown, the choice must not be lost
    saved = e(t("Saved (empty = no change)") if stored[kind]["key"] else t("Paste"))
    body = (f'<section class="card wide server {web.STYLE[kind]}" aria-label="{kind.capitalize()}"><h2>{icon("server")}{kind.capitalize()}'
            f'{web.switch(f"{kind}_on", s["on"], e(t("Enabled")))}</h2>{hidden("shown", kind)}'
            f'<p class="note">{e(t("Turning it off removes the collections created by the app."))}</p>'
            + field(e(t("Address")), f"{kind}_url", s["url"], "url",
                    f'placeholder="http://{e(t("ADDRESS"))}:{32400 if kind == "plex" else 8096}"')
            + field(e(t("Plex token (X-Plex-Token)") if kind == "plex" else t("Jellyfin API key")), f"{kind}_key", "", "password",
                    f'autocomplete="off" placeholder="{saved}"'))
    if not draft and s["url"] and s["key"]:
        try:
            server = KINDS[kind](s, timeout=SECONDS)
            found = _found(f'{t("Connected")} · {server.info()}')
            checks = "".join(web.check(f"{kind}_lib", lib, lib in s["libraries"], title) for lib, title in server.libraries())
            body += found + (f'<div class="field">{e(t("Film libraries"))}<div class="checks">{checks}</div></div>' if checks else
                             f'<p class="note">{e(t("This server has no film library."))}</p>')
            if checks and not s["libraries"]:
                body += f'<p class="note">{e(t("Tick libraries and save."))}</p>'
        except Exception as ex:
            body += web.errors([t("No connection: {error}", error=reason(ex))]) + keep
        body += _again(kind)
    else:
        body += keep
    how = [t("Antenarr looks in the ticked libraries for films from the guide and keeps the rows as collections there.")]
    how.append(t("Where Plex shows the rows, you choose under Plex and Jellyfin collections.") if kind == "plex" else
               t("Jellyfin shows rows as collections, without its own rows on the home screen."))
    return {"lead": t("Antenarr finds your films here and keeps the rows with them."), "cards": body + "</section>", "how": how}


def _radarr_screen(engine, token, cfg, stored, draft):
    e, icon, hidden, field, select = web.e, web.icon, web.hidden, web.field, web.select
    s = cfg["radarr"]
    body = (f'<section class="card server rad wide" aria-label="Radarr"><h2>{icon("plus")}Radarr'
            f'{web.switch("radarr_on", s["on"], e(t("Enabled")))}</h2>{hidden("shown", "radarr")}<div class="two">'
            + field(e(t("Address")), "radarr_url", s["url"], "url", f'placeholder="http://{e(t("ADDRESS"))}:7878"')
            + field(e(t("Radarr API key")), "radarr_key", "", "password",
                    f'autocomplete="off" placeholder="{e(t("Saved (empty = no change)") if stored["radarr"]["key"] else t("Paste"))}"')
            + "</div>")
    lists = hidden("radarr_profile", s["profile"] or "") + hidden("radarr_folder", s["folder"])  # without a connection the choice stays
    if not draft and s["url"] and s["key"]:
        try:
            server = radarr.Radarr(s, timeout=SECONDS)
            found = _found(f'{t("Connected")} · {server.info()}')
            chosen = (select(e(t("Quality profile")), "radarr_profile", server.profiles(), s["profile"])
                      + select(e(t("Films folder")), "radarr_folder", [(x, x) for x in server.folders()], s["folder"]))
            body, lists = body + found, f'<div class="two">{chosen}</div>'
            if not (s["profile"] and s["folder"]):
                lists += f'<p class="note">{e(t("Choose a quality profile and a folder, then save."))}</p>'
        except Exception as ex:
            body += web.errors([t("No connection: {error}", error=reason(ex))])
        lists += _again("radarr")
    elif not draft:
        body += f'<p class="note">{e(t("Save the address and key, then you can choose a quality profile and a folder."))}</p>'
    body += lists + web.switch("radarr_search", s["search"], e(t("Search right after adding"))) + "</section>"
    advanced = (field(e(t("Address for links (optional)")), "radarr_link", s["link"], "url",
                      f'placeholder="{e(s["url"]) or "http://" + e(t("ADDRESS")) + ":7878"}"')
                + f'<p class="note">{e(t(LINK_NOTE))}</p>')
    how = (t('Films in "Missing" will get "Add to Radarr". Nothing is added by itself. '
             "Radarr also helps to find films that you have under another title."),)
    return {"lead": t("“Add to Radarr” shows by missing films. Nothing is added by itself."), "cards": body, "how": how,
            "advanced": advanced}


def _decoder_screen(engine, token, cfg, stored, draft):
    e, icon, hidden = web.e, web.icon, web.hidden
    body = (f'<section class="card wide" id="decoder"><h2>{icon("antenna")}{e(t("Decoder (Enigma2)"))}</h2>'
            f'{hidden("shown", "decoder")}{web.receiver_fields(cfg, stored)}')
    if not draft and cfg["enigma2"]["url"]:
        try:
            channels, _ = receiver.Box(cfg["enigma2"], timeout=SECONDS).stations()
            body += _found(f'{t("Connected")} · {t("Channels on its first list: {count}", count=len(channels))}')
        except Exception as ex:
            body += web.errors([t("No connection: {error}", error=receiver.problem(ex))])
        body += _again("decoder")
    how = (t("Films from the guide of your receiver, about a week ahead. Antenarr remembers the past days itself."),
           t("Choose it as the source of the guide under Guide and channels."))
    return {"lead": t("The decoder can give the TV guide for about a week ahead."), "cards": body + "</section>", "how": how}


def _account_screen(engine, token, cfg, stored, draft):
    e, icon, hidden, field = web.e, web.icon, web.hidden, web.field
    cards = (f'<form class="card wide" method="post" action="/password">{hidden("token", token)}<h2>{icon("lock")}{e(t("Panel password"))}</h2>'
             + field(e(t("Current password")), "old", "", "password", 'required autocomplete="current-password"')
             + field(e(t("New password (at least 8 characters)")), "new", "", "password", 'required minlength="8" autocomplete="new-password"')
             + f'<button class="btn">{e(t("Change password"))}</button></form><form class="card wide" method="post" action="/logout">{hidden("token", token)}'
             f'<h2>{icon("out")}{e(t("Session"))}</h2><p class="note">{e(t("Signing out affects only this device."))}</p>'
             f'<button class="btn">{icon("out")}{e(t("Sign out"))}</button></form>')
    return {"lead": t("The password protects this panel."), "cards": cards}


SCREENS = {"tv": _guide_screen, "view": _view_screen, "collections": _collections_screen,
           "connections": _connections_screen, "account": _account_screen, "radarr": _radarr_screen,
           "decoder": _decoder_screen, **{kind: functools.partial(_server_screen, kind) for kind in KINDS}}


def screen(engine, token, topic="", problems=(), draft=None, saved=False):
    """The list of topics, or the screen of one. draft: an unsaved form with errors; nothing is asked of a device
    then, as a saved token must not go to a new address."""
    stored = config.load()
    if not topic:
        return _list(engine, token, stored, problems)
    e = web.e
    parts = SCREENS[topic](engine, token, draft or stored, stored, draft)
    title, picture = TITLES[topic]
    up, up_name = ("/settings/connections", t("Connections")) if topic in DEVICES else ("/settings", t("Settings"))
    body = f'<p class="back"><a href="{up}"><span aria-hidden="true">‹ </span>{e(up_name)}</a></p>' + web.errors(problems)
    if saved and not problems:
        body += f'<div class="status saved" role="status"><span class="dot"></span>{e(t("Saved."))}</div>'
    intro = f'<p class="lead">{e(parts["lead"])}</p>'
    if how := parts.get("how"):
        intro += (f'<details class="how"><summary>{e(t("How does it work?"))}</summary>'
                  + "".join(f'<p class="note">{e(x)}</p>' for x in how) + "</details>")
    if topic in SAVERS:
        more = parts.get("advanced")
        more = (f'<details class="adv"{" open" if problems else ""}><summary>{e(t("Advanced"))}</summary>'
                f'<div class="card">{more}</div></details>') if more else ""
        body += (f'<form class="set topic" method="post" action="/settings/{topic}" data-guard{" data-dirty" if draft else ""}>'
                 f'{web.hidden("token", token)}{web.hidden("then", "")}{intro}{parts["cards"]}{more}'
                 f'<div class="savebar"><button class="btn primary">{e(t("Save"))}</button></div></form>'
                 f'<dialog id="leave" aria-labelledby="leave-q"><p id="leave-q">{e(t("Save the changes?"))}</p><div class="act">'
                 f'<button type="button" class="btn primary" data-do="save">{e(t("Save"))}</button>'
                 f'<button type="button" class="btn" data-do="drop">{e(t("Discard"))}</button>'
                 f'<button type="button" class="btn" data-do="stay">{e(t("Stay"))}</button></div></dialog>')
    else:
        body += f'<div class="set topic">{intro}{parts["cards"]}</div>'
    return web.page(engine, token, "/settings", t(title), picture, body + parts.get("after", ""))
