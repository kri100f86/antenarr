""""Not interested", "when is it on again?", "what was on?" and the one button that opens a film."""
import re, time, unittest, urllib.parse
from datetime import date, datetime, timedelta, timezone

import test_antenarr as base
from antenarr import config, program, unwanted, web
from antenarr.match import same_film


setUpModule, tearDownModule = base.setUpModule, base.tearDownModule  # its own temporary state directory
FIRST, MISSING = "Pierwszy Film|1999", "Nieobecny|2011"
stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def show(channel, start, title, year, director=""):
    people = f"<credits><director>{director}</director></credits>" if director else ""
    return (f'<programme channel="{channel}" start="{stamp(start)}" stop="{stamp(start + 7200)}"><title>{title}</title>{people}'
            f"<date>{year}</date><category>film</category></programme>")


class SameFilmTest(unittest.TestCase):
    def test_title_year_and_director(self):
        film = lambda title="Ósmy dzień", year=1996, *who: {"title": title, "year": year, "dir": list(who)}
        self.assertTrue(same_film(film(), film("ÓSMY DZIEŃ!", 1997)))
        self.assertTrue(same_film(film(year=None), film(year=2010)))
        self.assertFalse(same_film(film(), film(year=2010)))
        self.assertFalse(same_film(film(), film("Ósmy dzień tygodnia")))
        self.assertFalse(same_film(film("A", 1996, "Jan Kos"), film("A", 1996, "Anna Nowak")))


class Base(base.Base):
    def setUp(self):
        super().setUp()
        self.engine.run()
        self.login()

    def post(self, path, **fields):
        return self.ask("POST", path, dict(fields, token=self.token))

    def cards(self, path="/"):
        """Titles of the film cards of a page, without the hidden ones."""
        return re.findall(r"<h3[^>]*>([^<]*)</h3>", self.ask("GET", path).text)

    def on_servers(self):
        return {kind: {i for c in s.colls.values() for i in c["ids"]} for kind, s in (("plex", self.plex), ("jellyfin", self.jelly))}

    def guide(self, *shows):
        self.tv.data = base.programme(self.now, "".join(shows))
        config.save_json("epg.json", {})  # read the guide again at once
        self.engine.run()


class EveningsTest(unittest.TestCase):
    DAY = datetime(2026, 3, 10).timestamp()

    def film(self, title, hours, long=2):
        start = self.DAY + hours * 3600
        return {"title": title, "year": 2000, "start": start, "stop": start + long * 3600}

    def titles(self, films):
        return [f["title"] for f in films]

    def test_this_evening_and_tomorrow(self):
        films = [self.film("noon", 12), self.film("early", 19), self.film("eight", 20), self.film("night", 24.5),
                 self.film("morning after", 34), self.film("next evening", 44), self.film("two days on", 68),
                 self.film("eight", 22)]
        tonight, tomorrow = program.evenings(films, self.DAY + 18 * 3600, 5)
        self.assertEqual(self.titles(tonight), ["eight", "night"])  # a film is named once, the night belongs to the day
        self.assertEqual(self.titles(tomorrow), ["morning after", "next evening"])
        tonight, _ = program.evenings(films, self.DAY + 22.5 * 3600, 5)  # the 20:00 one is over
        self.assertEqual(self.titles(tonight), ["eight", "night"])
        self.assertEqual(tonight[0]["start"], self.DAY + 22 * 3600)

    def test_search_coming_first_then_what_was_on(self):
        films = [self.film("Old one", 1), self.film("Older one", -30), self.film("Next one", 30), self.film("Soon one", 20),
                 self.film("Other", 21), self.film("Soon one", 40)]
        found = program.search(films, "one", self.DAY + 10 * 3600)
        self.assertEqual(self.titles(found), ["Soon one", "Next one", "Old one", "Older one"])


class ProgramTest(Base):
    def main(self, path="/program"):
        return self.ask("GET", path).text.partition("<main")[2]

    def test_menu_gear_and_mine(self):
        page = self.ask("GET", "/").text
        for link in ('href="/program"', 'href="/missing"', 'href="/mine"'):
            self.assertIn(link, page)
        self.assertRegex(page, r'<a class="gear[^"]*" href="/settings"')
        self.assertRegex(self.ask("GET", "/settings").text, r'<a class="gear on')
        self.assertIn("<title>Program · Antenarr</title>", self.ask("GET", "/program").text)
        r = self.ask("GET", "/thanks")
        self.assertEqual((r.status, r.getheader("Location")), (303, "/mine"))
        self.assertIn("Zebrane</h1>", self.main("/mine"))
        self.assertNotIn("Dzięki Antenarr", self.main("/mine"))

    def test_both_days_and_the_way_to_what_was_on(self):
        page = self.main()
        for text in ('id="tonight"', 'id="tomorrow"', "Wieczorem", "Jutro", 'href="/then"', 'action="/program"'):
            self.assertIn(text, page)

    def test_search_opens_the_owned_and_names_the_missing(self):
        page = self.main("/program?q=pierwszy")
        self.assertIn("Pierwszy Film", page)
        self.assertIn('class="open', page)
        self.assertNotIn("Nieobecny", page)
        page = self.main("/program?q=NIEOBECNY")
        self.assertIn("Nieobecny", page)
        self.assertNotIn('class="open', page)
        self.assertIn("Nie ma takiego filmu w programie", self.main("/program?q=zzz"))
        self.assertIn('value="&lt;b&gt;"', self.main("/program?q=" + urllib.parse.quote("<b>")))

    def test_hiding_comes_back_to_the_search(self):
        r = self.post("/hide", film=FIRST, q="pierwszy", **{"from": "program"})
        where = r.getheader("Location")
        self.assertEqual((r.status, where), (303, "/program?" + urllib.parse.urlencode({"q": "pierwszy", "hidden": FIRST})))
        page = self.main(where)
        self.assertIn("Ukryto: Pierwszy Film", page)
        self.assertNotIn('class="open', page)
        self.assertIn("Tu są tylko ukryte filmy", page)  # not "no such film"
        self.assertNotIn("Nie ma takiego filmu", page)
        r = self.post("/unhide", film=FIRST, q="pierwszy", **{"from": "program"})
        self.assertEqual(r.getheader("Location"), "/program?q=pierwszy")
        self.assertIn('class="open', self.main("/program?q=pierwszy"))


class HideTest(Base):
    def test_hidden_from_the_lists_the_rows_and_back(self):
        self.assertIn("Pierwszy Film", self.cards())
        self.assertEqual(self.on_servers(), {"plex": {"11", "12"}, "jellyfin": {"aa1"}})
        r = self.post("/hide", film=FIRST, **{"from": "home"})
        self.assertEqual((r.status, r.getheader("Location")), (303, "/?" + urllib.parse.urlencode({"hidden": FIRST})))
        self.assertTrue(self.engine.wake.is_set())
        self.assertFalse(self.engine.reload)  # no need to read the libraries again
        page = self.ask("GET", r.getheader("Location")).text
        self.assertIn("Ukryto: Pierwszy Film", page)
        self.assertIn('action="/unhide"', page)
        self.assertNotIn("Pierwszy Film", self.cards())
        self.assertIn("Drugi &lt;Film&gt;", self.cards())
        self.assertNotIn("Ukryto:", self.ask("GET", "/").text)
        self.engine.run()
        self.assertEqual(self.on_servers(), {"plex": {"12"}, "jellyfin": set()})
        self.assertEqual(len(self.plex.films), 3)  # nothing is deleted from the library
        self.assertEqual(len(unwanted.films()[0]["links"]), 2)
        r = self.post("/unhide", film=FIRST, **{"from": "home"})
        self.assertEqual(r.getheader("Location"), "/")
        self.assertIn("Pierwszy Film", self.cards())  # at once, before the next pass
        self.engine.run()
        self.assertEqual(self.on_servers(), {"plex": {"11", "12"}, "jellyfin": {"aa1"}})

    def test_missing_film_and_the_list_in_settings(self):
        self.assertEqual(self.cards("/missing"), ["Nieobecny"])
        r = self.post("/hide", film=MISSING, order="rating", **{"from": "missing"})
        self.assertEqual(r.getheader("Location"), "/missing?order=rating&" + urllib.parse.urlencode({"hidden": MISSING}))
        page = self.ask("GET", r.getheader("Location")).text
        self.assertIn("Ukryto: Nieobecny", page)
        self.assertIn("Tu są tylko ukryte filmy", page)
        self.assertNotIn('<span class="count">', page)
        settings = self.ask("GET", "/settings/view").text
        self.assertIn("Nieobecny (2011)", settings)
        self.assertIn(">Przywróć<", settings)
        r = self.post("/unhide", film=MISSING, **{"from": "settings"})
        self.assertEqual(r.getheader("Location"), "/settings/view#unwanted")
        self.assertEqual(self.cards("/missing"), ["Nieobecny"])
        self.assertIn("Nic nie jest ukryte", self.ask("GET", "/settings/view").text)

    def test_later_broadcasts_on_other_channels(self):
        self.post("/hide", film=MISSING, **{"from": "missing"})
        self.guide(show("K1", self.now + 86400, "NIEOBECNY", 2012, "Ktoś Inny"), show("K2", self.now + 90000, "Nieobecny", 1960))
        self.assertEqual([(f["title"], f["year"]) for f in unwanted.visible(self.engine.status["missing"])], [("Nieobecny", 1960)])

    def test_only_with_the_session_and_token(self):
        self.assertEqual(self.ask("POST", "/hide", {"film": FIRST, "token": "zle"}).getheader("Location"), "/")
        self.cookie = None
        self.ask("POST", "/hide", {"film": FIRST, "token": self.token})
        self.assertEqual(unwanted.films(), [])

    def test_damaged_list_is_not_written_over(self):
        with open(config.path("unwanted.json"), "w") as fh:
            fh.write("{broken")
        before = self.on_servers()
        self.assertEqual(self.post("/hide", film=FIRST, **{"from": "home"}).status, 500)
        self.plex.seen.clear(), self.jelly.seen.clear()
        st = self.engine.run()
        self.assertTrue(st["errors"])
        self.assertEqual(self.on_servers(), before)
        self.assertEqual(base.read("unwanted.json"), b"{broken")

    def test_a_film_the_last_pass_no_longer_has(self):
        self.post("/hide", film="Dawny film|1980", **{"from": "home"})
        self.assertEqual([(x["title"], x["year"]) for x in unwanted.films()], [("Dawny film", 1980)])
        self.post("/hide", film="bez roku", **{"from": "home"})
        self.assertEqual(len(unwanted.films()), 1)

    def test_the_same_film_under_another_title_on_a_server(self):
        unwanted.add({"title": "Inaczej", "year": 1999, "dir": [], "links": {"plex": "http://x/11"}})
        self.assertEqual(unwanted.visible([{"title": "Pierwszy", "year": 1999, "links": {"plex": "http://x/11"}},
                                           {"title": "Drugi", "year": 2005, "links": {"plex": "http://x/12"}}]),
                         [{"title": "Drugi", "year": 2005, "links": {"plex": "http://x/12"}}])


class RepeatTest(Base):
    def test_next_broadcast_and_the_rest(self):
        noon = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp() + 12 * 3600
        self.guide(show("K2", noon, "Pierwszy Film", 1999, "Anna Nowak"), show("K1", noon + 86400, "Pierwszy Film", 1999),
                   show("K1", noon - 7200, "Pierwszy Film", 1950))  # another film of the same title
        first = next(f for f in self.engine.status["rows"]["now"] if f["title"] == "Pierwszy Film")
        later = web.Repeats(time.time()).of(first)
        self.assertEqual([(x["ch"], x["start"]) for x in later], [("K2", noon), ("K1", noon + 86400)])
        page = self.ask("GET", "/").text
        self.assertIn("Powtórka: <b>Jutro, 12:00</b> <span>K2</span><details><summary>Jeszcze 1</summary>", page)
        self.assertIn("Brak powtórki w programie", page)  # the second film


class WhatWasOnTest(Base):
    def setUp(self):
        super().setUp()
        noon = datetime.fromtimestamp(self.now).replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
        self.noon = noon - (86400 if datetime.fromtimestamp(self.now).hour < 5 else 0)
        self.last_days()
        config.save_json("epg.json", {})
        self.engine.run()

    def on(self, days_ago, at, channel="K0"):
        day = date.fromtimestamp(self.noon - days_ago * 86400).isoformat()
        return self.ask("GET", "/then?" + urllib.parse.urlencode({"ch": channel, "day": day, "at": at})).text

    def test_the_film_of_that_hour(self):
        self.assertIn('href="/then"', self.ask("GET", "/program").text)
        form = self.ask("GET", "/then").text
        self.assertIn('<select name="ch">', form)
        self.assertNotIn("Wtedy leciał<", form)
        page = self.on(1, "13:30")  # started before the asked hour
        self.assertIn("Wtedy leciał</h2>", page)
        self.assertIn("<h3>Pierwszy Film</h3>", page)
        self.assertIn('class="btn open" data-kind="plex"', page)
        page = self.on(2, "13:00")
        self.assertIn("<h3>Drugi &lt;Film&gt;</h3>", page)
        near = self.on(1, "11:30")
        self.assertIn("O tej godzinie nie było filmu", near)
        self.assertIn("Blisko tej godziny</h2>", near)
        none = self.on(1, "18:00")
        self.assertIn("W programie, który mam, na kanale K0 nie ma wtedy filmu.", none)
        self.assertNotIn("<h3>", none)
        self.assertIn("O tej godzinie nie było filmu", self.on(1, "13:00", "K1"))

    def test_outside_the_guide_and_odd_requests(self):
        self.assertIn("Nie mam programu na ten czas", self.on(5, "06:00"))
        for query in ("ch=K0&day=x&at=99:99", "ch=%3Cscript%3E&at=&day="):
            r = self.ask("GET", "/then?" + query)
            self.assertEqual(r.status, 200)
            self.assertNotIn("<script>alert", r.text)


class OpenerTest(Base):
    def test_one_button_and_the_other_server_folded(self):
        page = self.ask("GET", "/").text
        cards = re.findall(r'<div class="opener">.*?</div>', page)
        both = next(c for c in cards if 'data-kind="jellyfin"' in c)
        self.assertRegex(both, r'^<div class="opener"><a class="btn open" data-kind="plex"[^>]*><span>Otwórz</span><small>Plex</small></a>'
                               r'<details class="more"><summary>Więcej</summary><a class="btn open" data-kind="jellyfin"')
        self.assertTrue(any("<details" not in c for c in cards))  # one server only: it opens at once

    def test_every_card_has_the_hide_button_and_one_time(self):
        page = self.ask("GET", "/").text
        films = re.findall(r'<article class="(?:film|now)".*?</article>', page)
        self.assertTrue(any('class="film"' in c for c in films))
        for card in films:
            self.assertEqual(card.count('action="/hide"'), 1, card)
            self.assertLessEqual(card.count('class="badge"'), 1, card)
