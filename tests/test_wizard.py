"""The setup wizard: a new install is taken there, each step saves only its own part, a second run loses nothing."""
import html.parser, os, unittest

import test_antenarr as base
from antenarr import config


setUpModule, tearDownModule = base.setUpModule, base.tearDownModule  # its own temporary state directory


class Form(html.parser.HTMLParser):
    """What a browser would send for the form of the wizard page as it is shown."""

    def __init__(self, page):
        super().__init__()
        self.fields, self.inside, self.select, self.options = {}, False, None, []
        self.feed(page)

    def add(self, name, value):
        self.fields.setdefault(name, []).append(value)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.inside = a.get("action") == "/setup"
        elif not self.inside:
            return
        elif tag == "input" and a.get("name"):
            if a.get("type") not in ("checkbox", "radio") or "checked" in a:
                self.add(a["name"], a.get("value") or "")
        elif tag == "select":
            self.select, self.options = a["name"], []
        elif tag == "option":
            self.options.append((a.get("value") or "", "selected" in a))

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "select" and self.select:
            chosen = [v for v, on in self.options if on] or [v for v, _ in self.options[:1]]
            self.add(self.select, chosen[0] if chosen else "")
            self.select = None


class WizardTest(base.Base):
    def new_install(self):
        os.remove(config.path("config.json"))
        r = self.first(base.PASSWORD, language="pl")
        self.assertEqual((r.status, r.getheader("Location")), (303, "/setup"))
        self.cookie = r.getheader("Set-Cookie").split(";")[0].partition("=")[2]
        self.token = base.web.SESSIONS[self.cookie][1]

    def shown(self, step, **more):
        r = self.ask("GET", base.web.wizard.link(step, **more))
        self.assertEqual(r.status, 200)
        return r.text

    def send(self, step, page=None, **fields):
        """The step as it is shown, with the given fields changed; None takes a field out."""
        form = Form(page or self.shown(step)).fields
        form.update(fields)
        return self.ask("POST", "/setup", {k: v for k, v in form.items() if v is not None})

    def goes(self, response, step):
        self.assertEqual(response.status, 303, response.text)
        self.assertTrue(response.getheader("Location").startswith("/setup?step=" + step), response.getheader("Location"))

    def test_only_a_new_install_is_taken_to_the_wizard(self):
        r = self.login()
        self.assertEqual(r.getheader("Location"), "/")
        self.assertEqual(self.ask("GET", "/").status, 200)
        self.assertIn('href="/setup"', self.ask("GET", "/settings").text)
        cfg = config.load()
        cfg["password"] = ""  # a password set again after being lost: the servers are there
        config.save(cfg)
        r = self.first(base.PASSWORD)
        self.assertEqual((r.status, r.getheader("Location")), (303, "/"))

    def test_the_wizard_needs_a_sign_in(self):
        self.assertNotIn('name="step"', self.ask("GET", "/setup").text)
        before = config.load()
        self.ask("POST", "/setup", {"step": "channels", "channel": ["K0"], "token": "x"})
        self.assertEqual(config.load(), before)

    def test_from_a_new_install_to_the_summary(self):
        self.new_install()
        self.assertIn("Krok 1 z 4", self.shown("server"))
        key = base.KEY["plex"]
        self.goes(self.send("server", url=[self.plex.url], key=[key]), "server")
        page = self.shown("server", kind="plex")
        self.assertIn("Połączono", page)
        self.assertEqual(Form(page).fields["lib"], ["1"])  # ticked for a start
        self.assertFalse(config.load()["plex"]["on"])  # not before the libraries are saved
        self.goes(self.send("server", page), "guide")
        self.assertEqual((config.load()["plex"]["on"], config.load()["plex"]["libraries"]), (True, ["1"]))
        self.goes(self.send("guide", guide=["own"], epg_url=[self.tv.url + "/tv.xml"]), "channels")
        page = self.shown("channels")
        self.assertIn('value="K0"', page)
        self.goes(self.send("channels", channel=["K0", "K1", "K2"]), "radarr")
        self.assertIn("Pomiń", self.shown("radarr"))
        self.assertIn('http-equiv="refresh"', self.shown("done"))  # the pass has not run yet
        self.engine.run()
        page = self.shown("done")
        self.assertIn("Gotowe, działa", page)
        self.assertIn("Pierwszy Film", page)
        self.assertFalse(config.load()["radarr"]["on"])

    def test_a_second_run_changes_nothing(self):
        self.engine.run()
        self.login()
        before = config.load()
        for step in ("server", "guide", "channels"):
            response = self.send(step)
            self.assertEqual(response.status, 303, (step, response.text))
        self.assertEqual(config.load(), before)
        self.shown("radarr")
        self.assertEqual(config.load(), before)

    def test_a_saved_token_does_not_go_to_a_new_address(self):
        self.login()
        before, other = config.load(), self.other(base.plex, films=[])
        r = self.send("server", url=[other.url], key=[""])
        self.assertIn("po zmianie adresu", r.text)
        self.assertEqual((config.load(), other.seen), (before, []))

    def test_what_is_wrong_is_told_at_its_step(self):
        self.login()
        before, gone = config.load(), "http://127.0.0.1:1"
        self.assertIn("Brak połączenia", self.send("server", url=[gone], key=["abc"]).text)
        self.assertIn("Zaznacz przynajmniej jedną bibliotekę", self.send("server", lib=None).text)
        r = self.send("guide", guide=["own"], epg_url=[gone + "/tv.xml"])
        self.assertIn("Nie udało się odczytać", r.text)
        self.assertIn("Zostaw bez zmian", r.text)
        self.assertIn("Zaznacz przynajmniej jeden kanał", self.send("channels", channel=None).text)
        r = self.send("radarr", url=[gone], key=["abc"])
        self.assertIn("Brak połączenia", r.text)
        self.assertEqual(config.load(), before)

    def test_radarr_is_saved_with_a_profile_and_a_folder(self):
        rad = base.start(base.fake_radarr, app="Radarr", movies={}, polish={}, added=[], refuse="", found={})
        self.addCleanup(rad.server_close)
        self.addCleanup(rad.shutdown)
        self.login()
        self.goes(self.send("radarr", url=[rad.url + "/filmy"], key=[base.KEY["radarr"]]), "radarr")
        self.assertFalse(config.load()["radarr"]["on"])
        self.assertIn("Wybierz profil jakości i folder", self.send("radarr").text)  # two of each: none is assumed
        self.goes(self.send("radarr", profile=["4"], folder=["/filmy/pl"]), "done")
        s = config.load()["radarr"]
        self.assertEqual((s["on"], s["profile"], s["folder"]), (True, 4, "/filmy/pl"))

    def test_the_summary_names_the_step_to_correct(self):
        cfg = config.load()
        cfg["channels"] = ["brak.pl"]
        config.save(cfg)
        self.engine.run()
        self.login()
        page = self.shown("done")
        self.assertIn("Coś trzeba poprawić", page)
        self.assertIn('href="/setup?step=channels"', page)


if __name__ == "__main__":
    unittest.main()
