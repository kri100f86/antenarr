"""What the panel is for: films in your library, the rows and Radarr. It records nothing."""
import re

import test_antenarr as base
from antenarr import config


setUpModule, tearDownModule = base.setUpModule, base.tearDownModule  # its own temporary state directory


class ScopeTest(base.Base):
    def test_nothing_about_recording(self):
        self.plex.dvrs = 1
        self.engine.run()
        self.login()
        pages = "".join(re.sub(r"(?s)<(style|script|svg)\b.*?</\1>", "", self.ask("GET", path).text)
                        for path in ("/", "/missing", "/settings", "/setup", "/setup?step=guide",
                                     "/setup?step=channels", "/setup?step=radarr", "/setup?step=done"))
        self.assertIn("Nieobecny", pages)  # the missing film is listed
        self.assertIn('name="radarr_on"', pages)
        self.assertNotRegex(pages, r"(?i)\bnagr|record|DVR")
        self.assertEqual(self.ask("GET", "/recordings").status, 404)
        self.assertEqual([p for s in (self.plex, self.jelly) for _, p, _ in s.seen if p.lower().startswith("/livetv")], [])

    def test_saving_keeps_settings_without_a_field(self):
        cfg = config.load()
        cfg["extra"] = {"on": True}
        cfg["home"]["extra"] = False
        config.save(cfg)
        self.login()
        form = self.form(home_shown=1, home=["today"], channel=["K0", "K1", "K2"])
        self.assertEqual(self.ask("POST", "/settings", form).status, 303)
        cfg = config.load()
        self.assertEqual((cfg["extra"], cfg["home"]["extra"], cfg["home"]["today"], cfg["home"]["tiles"]),
                         ({"on": True}, False, True, False))
