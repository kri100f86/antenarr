"""The setup wizard: one thing per page, each saved by itself. A step starts with what is saved and only adds to it,
so running the wizard again on a working install loses nothing. A new install is taken here after the first password."""
import collections, copy, re, urllib.parse

from . import config, guides, radarr, tvguide, unwanted, web
from .i18n import mark, t
from .servers import KINDS, reason

STEPS = ("server", "guide", "channels", "radarr")  # then "done", the summary
TITLES = {"server": mark("Your films"), "guide": mark("TV guide"), "channels": mark("Channels"), "radarr": mark("Radarr"),
          "done": mark("Summary")}


def after(step):
    i = STEPS.index(step) + 1
    return STEPS[i] if i < len(STEPS) else "done"


def link(step, **more):
    return "/setup?" + urllib.parse.urlencode({"step": step, **more})


def button(href, text, primary=False):
    return f'<a class="btn{" primary" if primary else ""}" href="{web.e(href)}">{web.e(text)}</a>'


def frame(step, heading, intro, body, head=""):
    number = STEPS.index(step) + 1 if step in STEPS else len(STEPS)
    count = ("" if step == "done" else
             f'<p class="note">{web.e(t("Step {step} of {steps}", step=number, steps=len(STEPS)))}</p>')
    bar = "".join('<span class="on"></span>' if i < number else "<span></span>" for i in range(len(STEPS)))
    return web.document(f"{t(TITLES[step])} · {web.NAME}", (
        f'<main class="wizard"><header class="wiztop"><div class="brand">{web.brand()}</div>{button("/", t("Close"))}</header>'
        f'{count}<div class="steps" style="--n:{len(STEPS)}" aria-hidden="true">{bar}</div><h1>{web.e(heading)}</h1>'
        f'<p class="hint">{web.e(intro)}</p>{body}{web.footer()}</main>'), head)


def form(token, step, body, label, skip="", skip_text=""):
    """label: of the button that saves the step; without it the step can only be left."""
    i = STEPS.index(step)
    left = button(link(STEPS[i - 1]), t("Back")) if i else ""
    right = button(skip, skip_text or t("Skip")) if skip else ""
    save = f'<button class="btn primary">{web.e(label)}</button>' if label else ""
    return (f'<form method="post" action="/setup">{web.hidden("token", token)}{web.hidden("step", step)}{body}'
            f'<div class="wiznav">{left}<span class="grow"></span>{right}{save}</div></form>')


def change(edit):
    """Reads, changes and writes the settings as one unit."""
    with config.LOCK:
        cfg = config.load()
        edit(cfg)
        config.save(cfg)


def typed(values):
    """(the address as typed, with http:// when left out, and the token or key) of a connection form."""
    address = values.get("url", [""])[0].strip().rstrip("/")
    if address and "://" not in address:
        address = "http://" + address
    return address, values.get("key", [""])[0].strip()


def address_problems(s, address, key, name):
    if not address:
        return [t("Type the address.")]
    if web.bad_url(address):
        return [t("{name}: the address must look like this: http://ADDRESS:PORT", name=name)]
    if key and not re.fullmatch(r"[\w.~-]+", key, re.ASCII):
        return [t("{name}: the token or key has characters that are not allowed.", name=name)]
    if not key and not s["key"]:
        return [t("{name}: paste the token or key.", name=name)]
    if not key and address != s["url"]:  # a saved token must not go to another address
        return [t("{name}: after changing the address, type the token or key again.", name=name)]
    return []


def connection(address, port, key_label, saved):
    """The fields of an address and a token or key."""
    placeholder = t("Saved (empty = no change)") if saved else t("Paste")
    return (web.field(web.e(t("Address")), "url", address, "text",
                      f'maxlength="200" inputmode="url" autocapitalize="off" spellcheck="false" '
                      f'placeholder="http://{web.e(t("ADDRESS"))}:{port}"')
            + web.field(web.e(key_label), "key", "", "password", f'autocomplete="off" placeholder="{web.e(placeholder)}"'))


def status_line(text):
    return f'<div class="status"><span class="dot"></span>{web.e(t("Connected"))} · {web.e(text)}</div>'


# Step: Plex or Jellyfin

def ready(s):
    return bool(s["on"] and s["url"] and s["key"] and s["libraries"])


def server_step(engine, token, cfg, kind="", problems=(), address=None):
    """address: what was typed and not saved. No connecting then, as a saved token must not go to a new address."""
    if kind not in KINDS:
        kind = next((k for k in KINDS if ready(cfg[k])), next((k for k in KINDS if cfg[k]["url"]), "plex"))
    s, problems, found, libs = cfg[kind], list(problems), "", []
    if address is None and s["url"] and s["key"]:
        try:
            server = KINDS[kind](s, timeout=8)
            info = server.info()
            found, libs = info, server.libraries()
        except Exception as ex:
            problems.append(t("No connection: {error}", error=reason(ex)))
    current = ' aria-current="page"'
    tabs = "".join(f'<a href="{web.e(link("server", kind=k))}"{current if k == kind else ""}>{k.capitalize()}'
                   f'{" ✓" if ready(cfg[k]) else ""}</a>' for k in KINDS)
    how = (t("To find the token, open any film in Plex in a web browser, choose ⋯, then Get Info, then View XML. "
             "The token is at the end of the address, after X-Plex-Token=.") if kind == "plex" else
           t("Make the key in Jellyfin: Dashboard, API Keys, the + button."))
    body = (web.errors(problems) + web.hidden("kind", kind)
            + connection(s["url"] if address is None else address, 32400 if kind == "plex" else 8096,
                         t("Plex token (X-Plex-Token)") if kind == "plex" else t("Jellyfin API key"), s["key"])
            + f'<p class="note">{web.e(how)}</p>')
    if found:
        body += status_line(found)
        if libs:
            ticked = [x for x, _ in libs if x in s["libraries"]] or [x for x, _ in libs]
            body += (web.hidden("listed", 1) + f'<div class="field">{web.e(t("Film libraries"))}<div class="checks">'
                     + "".join(web.check("lib", x, x in ticked, title) for x, title in libs) + "</div></div>")
        else:
            body += f'<p class="note">{web.e(t("This server has no film library."))}</p>'
    skip = link(after("server")) if not libs and any(ready(cfg[k]) for k in KINDS) else ""
    return frame("server", t("Where are your films?"),
                 t("Choose the program you watch your films in. Antenarr adds rows there with the films that are on TV."),
                 f'<nav class="chips" aria-label="{web.e(t("Servers"))}">{tabs}</nav>'
                 + form(token, "server", body, t("Next") if libs else t("Connect"), skip, t("Leave as it is")))


def server_save(engine, token, values):
    one = lambda name: values.get(name, [""])[0].strip()
    kind = one("kind") if one("kind") in KINDS else "plex"
    cfg = config.load()
    s = cfg[kind]
    address, key = typed(values)
    if address != s["url"] or key or one("listed") != "1":  # first the connection, then its libraries
        problems = address_problems(s, address, key, kind.capitalize())
        if not problems:
            try:
                KINDS[kind](dict(s, url=address, key=key or s["key"]), timeout=8).info()
            except Exception as ex:
                problems = [t("No connection: {error}", error=reason(ex))]
        if problems:
            return None, server_step(engine, token, cfg, kind, problems, address.rpartition("@")[2])
        change(lambda new: new[kind].update(url=address, key=key or new[kind]["key"]))
        return link("server", kind=kind), None
    # the library id goes into a file name and a request address
    libs = [x for x in dict.fromkeys(values.get("lib", [])) if re.fullmatch(r"[A-Za-z0-9-]{1,64}", x)]
    if not libs:
        return None, server_step(engine, token, cfg, kind, [t("Tick at least one library.")])
    change(lambda new: new[kind].update(on=True, libraries=libs))
    return link(after("server")), None


# Step: the TV guide

def guide_step(engine, token, cfg, problems=(), draft=None):
    shown = draft or cfg
    address = shown["epg_url"] if shown["epg_url"] != cfg["epg_url"] else web.masked(cfg["epg_url"])
    servers = [k for k in KINDS if cfg[k]["url"] and cfg[k]["key"]]
    body = (web.errors(problems) + f'<section class="card">{web.guide_picker(shown, cfg, address, servers)}</section>'
            f'<p class="note">{web.e(t("The listed guides are services of others, with their own terms, for your own use."))}</p>')
    skip = link(after("guide")) if problems and tvguide.chosen(cfg) else ""
    return frame("guide", t("Where does the TV guide come from?"),
                 t("Choose your country and one of the ready guides. Not sure? Take the first one."),
                 form(token, "guide", body, t("Next"), skip, t("Leave as it is")))


def guide_save(engine, token, values):
    one = lambda name: values.get(name, [""])[0].strip()
    cfg = config.load()
    new, picked, problems = copy.deepcopy(cfg), one("guide"), []
    if picked == "receiver":
        new["guide"] = picked
        problems = web.save_receiver(values, new["enigma2"])
        if not new["enigma2"]["url"]:
            problems.append(t("Receiver: enter the address."))
    elif picked in tvguide.OWN:
        new["guide"] = picked
        if not (cfg[picked]["url"] and cfg[picked]["key"]):
            problems.append(t("{name}: connect this server in the first step.", name=picked.capitalize()))
    elif picked:
        address = web.link_picked(picked, one("epg_url"), cfg["epg_url"])
        if address != cfg["epg_url"] and "***" in address:
            problems.append(t("Type the whole TV guide address again: *** only stands for its hidden part."))
        if not re.fullmatch(r"https?://[!-~]+", address):
            problems.append(t("The TV guide address must start with http:// or https://"))
        new.update(guide="", epg_url=address,
                   guide_country=guides.country_of(address, one("guide_country") or cfg["guide_country"]))
    else:
        problems.append(t("Choose a TV guide."))
    there = {}
    if not problems:  # a guide that cannot be read is told here, not at the end
        try:
            there = tvguide.offered(new)
            if not there:
                problems.append(t("This TV guide has no channels."))
        except Exception as ex:
            problems.append(t("Could not read this TV guide: {error}", error=reason(ex)))
    if problems:
        return None, guide_step(engine, token, cfg, problems, new)
    before, now = tvguide.chosen(cfg), tvguide.chosen(new)

    def edit(latest):
        had = latest["channels"]
        latest.update({name: new[name] for name in ("guide", "epg_url", "guide_country", "enigma2")})
        if web.other_guide(before, now):  # as in Settings: the ticks of each guide are kept for the way back
            kept = latest["kept_channels"]
            latest["channels"] = kept.get(web.guide_key(now)) or [c for c in had if c in there]
            if had:
                kept.pop(web.guide_key(before), None)
                kept[web.guide_key(before)] = had
                for old in list(kept)[:-8]:
                    del kept[old]

    change(edit)
    engine.refresh()
    return link(after("guide")), None


# Step: channels

def channels_step(engine, token, cfg, problems=(), ticks=None):
    there, problems = {}, list(problems)
    try:
        there = tvguide.offered(cfg) if tvguide.chosen(cfg) else {}
    except Exception as ex:
        problems.append(t("Could not read this TV guide: {error}", error=reason(ex)))
    heading = t("Which channels do you have?")
    intro = t("Tick the channels you can watch. Films on other channels are left out.")
    if not there:
        body = web.errors(problems or [t("No TV guide yet: go back and choose one.")])
        return frame("channels", heading, intro, form(token, "channels", body, ""))
    ticked = [c for c in (cfg["channels"] if ticks is None else ticks) if c in there]
    on = set(ticked)
    rest = sorted((c for c in there if c not in on), key=lambda c: there[c].casefold())
    often = collections.Counter(there.values())  # two channels with one name are told apart by the identifier
    boxes = "".join(web.check("channel", c, c in on, f"{there[c]} ({c})" if often[there[c]] > 1 else there[c])
                    for c in [*ticked, *rest])
    # ticks this guide lacks for now stay; those of a guide left entirely do not come along
    kept = ("".join(web.hidden("kept", c) for c in cfg["channels"] if c not in there)
            if any(c in there for c in cfg["channels"]) else "")
    search = web.e(t("Search channels"))
    body = (web.errors(problems) + kept
            + f'<div class="search">{web.icon("search")}<input type="search" id="search" placeholder="{search} ({len(there)})" '
            f'aria-label="{search}"></div><p class="note" id="none" hidden>{web.e(t("No such channel."))}</p>'
            f'<div class="channels">{boxes}</div>')
    return frame("channels", heading, intro, form(token, "channels", body, t("Next")))


def channels_save(engine, token, values):
    ticked = values.get("channel", [])
    if not ticked:
        return None, channels_step(engine, token, config.load(), [t("Tick at least one channel.")], [])
    change(lambda new: new.update(channels=list(dict.fromkeys([*ticked, *values.get("kept", [])]))))
    engine.refresh()
    return link(after("channels")), None


# Step: Radarr, which can be skipped

def radarr_step(engine, token, cfg, problems=(), address=None):
    s, problems, found, lists = cfg["radarr"], list(problems), "", ""
    if address is None and s["url"] and s["key"]:
        try:
            server = radarr.Radarr(s, timeout=8)
            info, profiles, folders = server.info(), server.profiles(), [(x, x) for x in server.folders()]
            only = lambda options: options[0][0] if len(options) == 1 else ""
            found = info
            lists = (web.select(web.e(t("Quality profile")), "profile", profiles, s["profile"] or only(profiles))
                     + web.select(web.e(t("Films folder")), "folder", folders, s["folder"] or only(folders)))
        except Exception as ex:
            problems.append(t("No connection: {error}", error=reason(ex)))
    body = (web.errors(problems) + connection(s["url"] if address is None else address, 7878, t("Radarr API key"), s["key"])
            + f'<p class="note">{web.e(t("The key is in Radarr under Settings, General."))}</p>')
    if found:
        body += (web.hidden("listed", 1) + status_line(found) + lists
                 + web.switch("search", s["search"], web.e(t("Search right after adding"))))
    return frame("radarr", t("Do you use Radarr?"),
                 t('Radarr is a program that fetches films. With it, "Missing" gets an "Add to Radarr" button. '
                   "Without Radarr, skip this step."),
                 form(token, "radarr", body, t("Next") if found else t("Connect"), link(after("radarr"))))


def radarr_save(engine, token, values):
    one = lambda name: values.get(name, [""])[0].strip()
    cfg = config.load()
    s = cfg["radarr"]
    address, key = typed(values)
    if address != s["url"] or key or one("listed") != "1":
        problems = address_problems(s, address, key, "Radarr")
        if not problems:
            try:
                radarr.Radarr(dict(s, url=address, key=key or s["key"]), timeout=8).info()
            except Exception as ex:
                problems = [t("No connection: {error}", error=reason(ex))]
        if problems:
            return None, radarr_step(engine, token, cfg, problems, address.rpartition("@")[2])

        def edit(new):
            if address != new["radarr"]["url"]:  # another Radarr: other profiles and folders
                new["radarr"].update(profile=0, folder="")
            new["radarr"].update(url=address, key=key or new["radarr"]["key"])

        change(edit)
        return link("radarr"), None
    profile, folder = one("profile"), one("folder")[:500]
    if not (re.fullmatch(r"[0-9]{1,9}", profile) and folder):
        return None, radarr_step(engine, token, cfg, [t("Choose a quality profile and a folder.")])
    change(lambda new: new["radarr"].update(on=True, profile=int(profile), folder=folder, search=bool(one("search"))))
    engine.refresh()
    return link(after("radarr")), None


# The summary

def looking(engine):
    return engine.reload or engine.lock.locked()


def done_step(engine, token, cfg):
    status = engine.status
    if looking(engine) or not (status.get("at") or status.get("errors")):
        if not looking(engine):
            engine.refresh()
        body = (f'<div class="banner" role="status"><span class="spin"></span><b>{web.e(t("Updating…"))}</b>'
                f'<span class="note">{web.e(t("The page will refresh by itself."))}</span></div>')
        return frame("done", t("Looking for your films…"),
                     t("Antenarr is reading the TV guide and your library. The first time it can take a few minutes."),
                     body, '<meta http-equiv="refresh" content="4">')
    problems, step = list(status.get("errors", [])), status.get("fix") or ("server" if status.get("failed") else "channels")
    servers = status.get("servers", {})
    if not problems and not any(s["libraries"] for s in servers.values()):
        problems, step = [t("No film library is connected.")], "server"
    again = button(link("server"), t("Run the wizard again"))
    if problems:
        fix = button(link(step), t("Correct the step: {name}", name=t(TITLES[step])), True)
        return frame("done", t("Something needs correcting"), t("What you have set up is saved."),
                     web.errors(problems) + f'<div class="wiznav">{button("/", t("Go to Antenarr"))}<span class="grow"></span>{fix}</div>')
    rows, missing = status.get("rows", {}), status.get("missing", [])
    found = [t("{server}: {films} in your library", server=kind.capitalize(),
               films=web.films_count(sum(lib["films"] for lib in s["libraries"].values())))
             for kind, s in servers.items()]
    found += [t("TV guide of your channels: {films}", films=web.films_count(len(engine.airing))),
              t("On TV now from your library: {films}", films=web.films_count(len(rows.get("now", [])))),
              t("On TV today from your library: {films}", films=web.films_count(len(rows.get("today", [])))),
              t("On TV, but not in your library: {films}", films=web.films_count(len(missing)))]
    body = '<ul class="found card">' + "".join(f'<li>{web.icon("film")}<span>{web.e(x)}</span></li>' for x in found) + "</ul>"
    examples = {(f["title"], f.get("year")): f for key in ("now", "today", "recent", "yesterday", "two_days_ago")
                for f in unwanted.visible(rows.get(key, []))}
    if examples:
        pictures = config.load_json("logos.json", {})
        body += (f'<h2>{web.e(t("For example"))}</h2><div class="grid">'
                 + "".join(web.film_card(f, pictures, True) for f in list(examples.values())[:6]) + "</div>")
    else:
        body += f'<p class="note">{web.e(t("No film from your library is on these channels at the moment. New ones show up as the TV guide moves on."))}</p>'
    if cfg["radarr"]["on"] and engine.radarr.error:
        body += web.errors([t("Radarr does not answer: check its step.")]) + button(link("radarr"), "Radarr")
    body += f'<div class="wiznav">{again}<span class="grow"></span>{button("/", t("Go to Antenarr"), True)}</div>'
    return frame("done", t("Done, it works"), t("Antenarr now looks after this by itself. You can change everything in Settings."), body)


PAGES = {"guide": guide_step, "channels": channels_step, "radarr": radarr_step, "done": done_step}
SAVERS = {"server": server_save, "guide": guide_save, "channels": channels_save, "radarr": radarr_save}


def page(engine, token, query):
    q = urllib.parse.parse_qs(query)
    step, cfg = q.get("step", [""])[0], config.load()
    if step not in PAGES:
        return server_step(engine, token, cfg, q.get("kind", [""])[0])
    return PAGES[step](engine, token, cfg)


def send(engine, token, values):
    """A step's form. Returns (where to go, None) or (None, the page with what is wrong)."""
    save = SAVERS.get(values.get("step", [""])[0])
    return save(engine, token, values) if save else (link("server"), None)
