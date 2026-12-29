"""Interface language. English text is the key; every other language is a catalog.

t("Save")                                   -> "Zapisz" when the language is Polish
t("Guide: {error}", error="x")              -> the same, with values filled in
n(5, "{count} film", "{count} films")       -> the right plural form
mark("Settings")                            -> returns the text; marks a constant that t() translates later

The language is one server-wide setting (config.json), so row names in Plex and Jellyfin follow it too.
"""
import contextlib
import threading

LANGUAGES = {"en": "English", "pl": "Polski"}
DEFAULT = "en"

_current = DEFAULT
_local = threading.local()


def set_language(code):
    global _current
    _current = code if code in LANGUAGES else DEFAULT


def language():
    return getattr(_local, "code", None) or _current


@contextlib.contextmanager
def using(code):
    """Another language for this thread only, e.g. a page shown before the language is chosen."""
    before = getattr(_local, "code", None)
    _local.code = code if code in LANGUAGES else DEFAULT
    try:
        yield
    finally:
        _local.code = before


def mark(text):
    return text


def t(text, /, **values):
    if language() == "pl":
        text = PL.get(text, text)
    return text.format(**values) if values else text


def n(count, one, many, /, **values):
    """English has two forms, Polish three; the catalog is keyed by the English singular."""
    forms = PL.get(one) if language() == "pl" else None
    if forms:
        last, hundred = count % 10, count % 100
        text = forms[0 if count == 1 else 1 if last in (2, 3, 4) and hundred not in (12, 13, 14) else 2]
    else:
        text = one if count == 1 else many
    return text.format(count=count, **values)


def from_header(accept):
    """The first language of an Accept-Language header that the panel speaks."""
    wanted = []
    for place, part in enumerate((accept or "").split(",")):
        code, _, quality = part.strip().partition(";")
        try:
            weight = float(quality.strip()[2:]) if quality.strip().startswith("q=") else 1.0
        except ValueError:
            weight = 0.0
        code = code.strip().lower().split("-")[0]
        if code in LANGUAGES and weight > 0:
            wanted.append((-weight, place, code))
    return min(wanted)[2] if wanted else DEFAULT


PL = {
    "Setup code": "Kod instalacji",
    "Wrong setup code.": "Zły kod instalacji.",
    "The installer printed a link with the code. It is also in the service log (Docker: docker compose logs antenarr, otherwise: journalctl -u antenarr).":
        "Instalator wypisał odnośnik z kodem. Kod jest też w logu usługi (Docker: docker compose logs antenarr, poza Dockerem: journalctl -u antenarr).",
    'config.json has no password. To set a new one, add "password": "" to it, or delete the file.':
        'W config.json brakuje hasła. Żeby ustawić nowe, dopisz do niego "password": "" albo usuń plik.',
    "Type the whole TV guide address again: *** only stands for its hidden part.":
        "Wpisz cały adres przewodnika TV od nowa: *** tylko zastępuje jego ukrytą część.",
    "the address redirects to a place that is not followed; enter the final address in Settings":
        "adres przekierowuje w miejsce, do którego aplikacja nie przechodzi; wpisz w Ustawieniach adres docelowy",
    "the TV guide file declares its own XML entities and is not read":
        "plik przewodnika TV deklaruje własne encje XML i nie jest czytany",
    "the TV guide file is packed in a way that is not read": "plik przewodnika TV jest spakowany w nieobsługiwany sposób",
    "Default": "Domyślny",
    "Turquoise": "Turkusowy",
    "Appearance": "Wygląd",
    "Language and appearance": "Język i wygląd",
    # config.py
    'The file {name} is damaged or unreadable. Fix it or delete it on the server.': 'Plik {name} jest uszkodzony albo nieczytelny. Popraw go lub usuń na serwerze.',
    'Now on TV': 'Teraz w TV',
    'Today on TV': 'Dziś w TV',
    'Yesterday on TV': 'Wczoraj w TV',
    'Two days ago on TV': 'Przedwczoraj w TV',
    'Last day on TV': ('Z ostatniego dnia', 'Z ostatnich {count} dni', 'Z ostatnich {count} dni'),
    # epg.py
    'the TV guide file is too big': 'plik programu jest za duży',
    'the file has no TV guide in it': 'w pliku nie ma programu TV',
    # servers.py
    'the server redirects to another address; enter the final address in Settings': 'serwer przekierowuje pod inny adres; wpisz w ustawieniach adres docelowy',
    'the server rejected the token or key (HTTP {code})': 'serwer odrzucił token lub klucz (HTTP {code})',
    'the server does not answer': 'serwer nie odpowiada',
    'no connection ({reason})': 'brak połączenia ({reason})',
    'the token or key has characters that are not allowed': 'token lub klucz ma niedozwolone znaki',
    'unexpected answer from the server': 'nieoczekiwana odpowiedź serwera',
    'a film disappeared from the server during the refresh': 'film zniknął z serwera w trakcie odświeżania',
    "the server's answer is too big": 'zbyt duża odpowiedź serwera',
    'Jellyfin did not give an administrator account': 'Jellyfin nie podał konta administratora',
    'this is not an image': 'to nie jest obrazek',
    'no Plex answers at this address': 'pod tym adresem nie odpowiada Plex',
    'no Jellyfin answers at this address': 'pod tym adresem nie odpowiada Jellyfin',
    'Jellyfin did not create the collection': 'Jellyfin nie utworzył kolekcji',
    # details.py
    'action': 'akcja',
    'adventure': 'przygodowy',
    'animation': 'animacja',
    'comedy': 'komedia',
    'crime': 'kryminał',
    'documentary': 'dokument',
    'drama': 'dramat',
    'family': 'familijny',
    'fantasy': 'fantasy',
    'history': 'historyczny',
    'horror': 'horror',
    'music': 'muzyczny',
    'mystery': 'tajemnica',
    'romance': 'romans',
    'science fiction': 'science fiction',
    'tv movie': 'telewizyjny',
    'thriller': 'thriller',
    'war': 'wojenny',
    'western': 'western',
    'Trailer': 'Zwiastun',
    # radarr.py
    'no Radarr answers at this address': 'pod tym adresem nie odpowiada Radarr',
    'Radarr refused: {why}': 'Radarr odmówił: {why}',
    'this film is no longer on the list, refresh the page': 'tego filmu nie ma już na liście, odśwież stronę',
    'choose a quality profile and folder in Settings': 'wybierz w Ustawieniach profil jakości i folder',
    # logos.py
    'this is not an image, or it is too big': 'to nie jest obrazek albo jest za duży',
    # engine.py
    'Error: {error}': 'Błąd: {error}',
    'No TV guide yet: choose one in Settings.': 'Brak programu TV: wybierz go w Ustawieniach.',
    'TV guide unavailable: {error}': 'Program TV niedostępny: {error}',
    'No channels selected: choose them in Settings.': 'Nie wybrano kanałów: wybierz je w Ustawieniach.',
    'The TV guide is empty or out of date; collections are unchanged.': 'Program TV jest pusty albo nieaktualny, kolekcje bez zmian.',
    'No films on the selected channels: a film is recognised by its category in the TV guide. Collections are unchanged.': 'Na wybranych kanałach nie ma filmów: film jest rozpoznawany po kategorii w programie TV. Kolekcje bez zmian.',
    '{server}, library {library}: {error}': '{server}, biblioteka {library}: {error}',
    'returned no films, nothing changed': 'nie zwróciła filmów, bez zmian',
    '%d %b %H:%M': '%d.%m %H:%M',
    # web1.py
    'Jellyfin': 'Jellyfin',
    'Now': 'Teraz',
    'Today': 'Dziś',
    'Yesterday': 'Wczoraj',
    'Two days ago': 'Przedwczoraj',
    'Tiles with numbers': 'Kafelki z liczbami',
    'My home screen': 'Moja strona główna',
    "Everyone's home screen": 'Strona główna wszystkich',
    'Recommended in the library': 'Polecane w bibliotece',
    'TV films you have in Plex and Jellyfin': 'Filmy z telewizji, które masz w Plex i Jellyfin',
    '{count} film': ('{count} film', '{count} filmy', '{count} filmów'),
    'in {time}': 'za {time}',
    '{time} left': 'jeszcze {time}',
    'film is over': 'już po filmie',
    'not connected': 'nie podłączony',
    'switched off': 'wyłączony',
    'connected': 'połączony',
    'error': 'błąd',
    'not checked yet': 'jeszcze nie sprawdzony',
    'On now': 'Co leci',
    'Missing': 'Czego brakuje',
    'Settings': 'Ustawienia',
    'Log out': 'Wyloguj',
    # web2.py
    'Broadcast progress': 'Postęp emisji',
    'Open in': 'Otwórz w',
    'Last day': ('Ostatni dzień', 'Ostatnie {count} dni', 'Ostatnie {count} dni'),
    '%d %b': '%d.%m',
    'Go to Settings': 'Przejdź do ustawień',
    'No server connected': 'Nie podłączono serwera',
    'Connect Plex or Jellyfin to see films from your library.': 'Podłącz Plex lub Jellyfin, żeby zobaczyć filmy ze swojej biblioteki.',
    'Tick libraries and save': 'Zaznacz biblioteki i zapisz',
    'No film library has been chosen yet.': 'Nie wybrano jeszcze żadnej biblioteki filmów.',
    'Add to Radarr': 'Dodaj do Radarr',
    'Updating…': 'Trwa aktualizacja…',
    'The page will refresh by itself.': 'Strona odświeży się sama.',
    'Nothing to see here': 'Nic tu nie widać',
    'Everything on this page is hidden or switched off.': 'Wszystko na tej stronie jest ukryte albo wyłączone.',
    'Choose what to show': 'Wybierz, co pokazać',
    'Not owned': 'Brakuje',
    'Nothing from your library': 'Nic z Twojej biblioteki',
    'TV shows none of your films in this time.': 'W tym przedziale TV nie gra żadnego z Twoich filmów.',
    '%d %b, %H:%M': '%d.%m, %H:%M',
    'not yet': 'jeszcze nie było',
    'Last update: {at}': 'Ostatnia aktualizacja: {at}',
    'Refresh now': 'Odśwież teraz',
    # web3.py
    'Show in Radarr': 'Pokaż w Radarr',
    'Thanks to Antenarr': 'Dzięki Antenarr',
    'Films that Antenarr itself added to Radarr, when Radarr did not have them. Counted since {day}; nothing earlier is guessed.': 'Filmy, które Antenarr sam dodał do Radarr, gdy Radarr ich nie miał. Liczone od {day}, wcześniejszej historii nie zgadujemy.',
    '%d %b %Y': '%d.%m.%Y',
    'In the library': 'W bibliotece',
    'Waiting': 'Czeka',
    'Added through Radarr': 'Dodane przez Radarr',
    'Added {when}': 'Dodane {when}',
    'in the library': 'jest w bibliotece',
    'waiting': 'czeka',
    'no longer in the library': 'już nie ma w bibliotece',
    'Nothing yet': 'Jeszcze nic',
    'Add a film to Radarr in "Missing" and it shows here.': 'Dodaj film do Radarr w „Czego brakuje”, a pojawi się tutaj.',
    'in Radarr, waiting': 'w Radarr, czeka',
    'in Radarr, the file is there': 'w Radarr, plik już jest',
    'Choose the film in Radarr': 'Wybierz film w Radarr',
    'Radarr found no such film': 'Radarr nie znalazł takiego filmu',
    'To add films to Radarr, choose a quality profile and folder in {open}Settings{close}.': 'Żeby dodawać filmy do Radarr, wybierz profil jakości i folder w {open}Ustawieniach{close}.',
    'Radarr is checking titles: {done} of {total}.': 'Radarr sprawdza tytuły: {done} z {total}.',
    'Radarr is adding posters and ratings: {done} of {total}.': 'Radarr uzupełnia plakaty i oceny: {done} z {total}.',
    'votes: {votes}': 'głosów: {votes}',
    'Ratings': 'Oceny',
    'Original title:': 'Tytuł oryginalny:',
    'Uncertain match.': 'Dopasowanie niepewne.',
    'The poster, ratings and links are of the film:': 'Plakat, oceny i odnośniki są od filmu:',
    'Expand or collapse the description': 'Rozwiń lub zwiń opis',
    'Search:': 'Szukaj:',
    'On TV:': 'W TV:',
    'The title or year do not point to one film, so choose the right one.': 'Tytuł lub rok nie wskazują jednego filmu, więc wybierz właściwy.',
    'year unknown': 'rok nieznany',
    'No description.': 'Bez opisu.',
    'Choose a film': 'Wybierz film',
    'Back to the list': 'Wróć do listy',
    'from the last day': ('z ostatniego dnia', 'z ostatnich {count} dni', 'z ostatnich {count} dni'),
    'Films {since} and upcoming ones that are not in your library. Sometimes the film is there, but under another title.': 'Filmy {since} i nadchodzące, których nie ma w Twojej bibliotece. Czasem film jest, ale pod innym tytułem.',
    'Order': 'Kolejność',
    'By date': 'Po terminie',
    'By rating': 'Po ocenie',
    'By IMDb rating, or TMDB or Trakt when there is none. Films with few votes or no rating are at the end.': 'Według oceny IMDb, a gdy jej nie ma, TMDB lub Trakt. Filmy z małą liczbą głosów i bez oceny są na końcu.',
    'Upcoming': 'Nadchodzące',
    'Nothing is missing': 'Niczego nie brakuje',
    'You have all the films {since} and the upcoming ones.': 'Masz wszystkie filmy {since} i nadchodzące.',
    'Not checked yet': 'Jeszcze nie sprawdzono',
    'The list appears after a successful update. Details are in "On now".': 'Lista pojawi się po udanej aktualizacji. Szczegóły są w „Co leci”.',
    # web4.py
    'No such page': 'Nie ma takiej strony',
    'Check the address or go back to "On now".': 'Sprawdź adres albo wróć do „Co leci”.',
    'Saved (empty = no change)': 'Zapisany (puste = bez zmian)',
    'Paste': 'Wklej',
    'Enabled': 'Włączony',
    'Turning it off removes the collections created by the app.': 'Wyłączenie usuwa kolekcje utworzone przez aplikację.',
    'Address': 'Adres',
    'ADDRESS': 'ADRES',
    'Plex token (X-Plex-Token)': 'Token Plex (X-Plex-Token)',
    'Jellyfin API key': 'Klucz API Jellyfin',
    'Connected': 'Połączono',
    'Film libraries': 'Biblioteki filmów',
    'This server has no film library.': 'Na tym serwerze nie ma biblioteki filmów.',
    'Tick libraries and save.': 'Zaznacz biblioteki i zapisz.',
    'No connection: {error}': 'Brak połączenia: {error}',
    'Where Plex shows the rows, you choose for each of them in the "Rows" section.': 'Gdzie Plex pokazuje rzędy, wybierasz przy każdym z nich w części „Rzędy”.',
    'Jellyfin shows rows as collections, without its own rows on the home screen.': 'Jellyfin pokazuje rzędy jako kolekcje, bez własnych rzędów na stronie głównej.',
    'Choose': 'Wybierz',
    'Films in "Missing" will get "Add to Radarr". Nothing is added by itself. Radarr also helps to find films that you have under another title.': 'Przy filmach w „Czego brakuje” pojawi się „Dodaj do Radarr”. Nic nie dodaje się samo. Radarr pomaga też znaleźć filmy, które masz pod innym tytułem.',
    'Radarr API key': 'Klucz API Radarr',
    'Address for links (optional)': 'Adres do linków (opcjonalnie)',
    'Fill in only if your browser cannot open the address above (for example localhost or a container name). "Show in Radarr" opens this one.': 'Wypełnij tylko, gdy przeglądarka nie otwiera adresu powyżej (np. localhost albo nazwy kontenera). „Pokaż w Radarr” otworzy ten.',
    'Radarr: the address for links must look like this: http://ADDRESS:PORT': 'Radarr: adres do linków musi wyglądać tak: http://ADRES:PORT',
    'Quality profile': 'Profil jakości',
    'Films folder': 'Folder na filmy',
    'Choose a quality profile and a folder, then save.': 'Wybierz profil jakości i folder, potem zapisz.',
    'Save the address and key, then you can choose a quality profile and a folder.': 'Zapisz adres i klucz, a potem wybierzesz profil jakości i folder.',
    'Search right after adding': 'Szukaj od razu po dodaniu',
    'Password': 'Hasło',
    'What "On now" in Antenarr shows. Rows and collections in Plex and Jellyfin stay unchanged.': 'Co widać w „Co leci” w Antenarr. Rzędy i kolekcje w Plex i Jellyfin zostają bez zmian.',
    'Home page': 'Strona główna',
    'A row switched off in the Rows section does not show in On now either.': 'Rząd wyłączony w części „Rzędy” nie pokaże się też w „Co leci”.',
    # web5.py
    'Language': 'Język',
    'The language of the panel and of row names in Plex and Jellyfin.': 'Język panelu i nazw rzędów w Plex i Jellyfin.',
    'Servers': 'Serwery',
    'Rows': 'Rzędy',
    'TV guide': 'Program TV',
    'Account': 'Konto',
    'Settings sections': 'Działy ustawień',
    'The boxes under a name say where Plex shows the row. With none, only the collection in the library is left.': 'Pola pod nazwą mówią, gdzie Plex pokazuje rząd. Bez żadnego zostaje sama kolekcja w bibliotece.',
    'Turn on the row {name}': 'Włącz rząd {name}',
    'Name of the row {name}': 'Nazwa rzędu {name}',
    'How many last days (1-7)': 'Ile ostatnich dni (1-7)',
    'For the last days row (today not counted) and the Missing list.': 'Dla rzędu z ostatnich dni (dzisiejszego nie liczy) i listy „Czego brakuje”.',
    'The TV day starts at the hour': 'Doba TV zaczyna się o godzinie',
    'Refresh every (minutes)': 'Odświeżaj co (minuty)',
    '{count} selected': ('{count} wybrany', '{count} wybrane', '{count} wybranych'),
    'Choose a TV guide or type your own link, then save. Channels appear here after that.': 'Wybierz program TV albo wpisz własny link i zapisz. Potem wybierzesz tu kanały.',
    'Country': 'Kraj',
    'Films from the TV guide {name} has for live television, with its channel logos. Only read, from the server in the Servers section.': 'Filmy z programu TV, który {name} ma dla telewizji na żywo, z jego logotypami kanałów. Tylko odczyt, z serwera z części „Serwery”.',
    '{name}: for its TV guide, type the address and the token or key in the Servers section.': '{name}: żeby brać stąd program TV, wpisz adres i token albo klucz w części „Serwery”.',
    'Plex has no TV guide: set up live television in Plex first': 'Plex nie ma programu TV: najpierw skonfiguruj w Plexie telewizję na żywo (Live TV)',
    'Plex has not downloaded its TV guide yet': 'Plex nie pobrał jeszcze swojego programu TV',
    'Jellyfin has no TV channels: set up Live TV in Jellyfin first': 'Jellyfin nie ma kanałów TV: najpierw skonfiguruj w nim telewizję na żywo (Live TV)',
    'Jellyfin has not downloaded its TV guide yet': 'Jellyfin nie pobrał jeszcze swojego programu TV',
    'Choose a country': 'Wybierz kraj',
    'Own link': 'Własny link',
    'The listed guides are services of others, with their own terms, for your own use.': 'Programy z listy to cudze usługi, na własnych warunkach, do użytku własnego.',
    'Each guide names channels its own way. After saving, check the ticked channels: a channel the new guide does not have brings no films. Your ticks for the present guide are kept for the way back.': 'Każdy program nazywa kanały po swojemu. Po zapisaniu sprawdź zaznaczone kanały: z kanału, którego nowy program nie ma, filmów nie będzie. Zaznaczenie dla obecnego programu zostaje zapamiętane i wróci razem z nim.',
    'The channel list of this guide is not downloaded yet. Reload the page in a moment; if this stays, the start page says why.': 'Lista kanałów tego programu jeszcze nie jest pobrana. Odśwież stronę za chwilę; jeśli to nie znika, powód jest na stronie głównej.',
    '{count} selected channel has disappeared from the TV guide: {names}. No new films will come from it; untick it in Settings to hide this.': ('{count} wybrany kanał zniknął z programu TV: {names}. Nowych filmów z niego nie będzie; odznacz go w Ustawieniach, żeby ukryć ten komunikat.', '{count} wybrane kanały zniknęły z programu TV: {names}. Nowych filmów z nich nie będzie; odznacz je w Ustawieniach, żeby ukryć ten komunikat.', '{count} wybranych kanałów zniknęło z programu TV: {names}. Nowych filmów z nich nie będzie; odznacz je w Ustawieniach, żeby ukryć ten komunikat.'),
    '{count} ticked channel is not in this TV guide and is skipped: {names}. It stays ticked for a guide that has it.': ('{count} zaznaczonego kanału nie ma w tym programie TV, więc jest pomijany: {names}. Zaznaczenie zostaje i zadziała z programem, który ten kanał ma.', '{count} zaznaczonych kanałów nie ma w tym programie TV, więc są pomijane: {names}. Zaznaczenia zostają i zadziałają z programem, który te kanały ma.', '{count} zaznaczonych kanałów nie ma w tym programie TV, więc są pomijane: {names}. Zaznaczenia zostają i zadziałają z programem, który te kanały ma.'),
    '{count} ticked channel is not in this guide: {names}. Choose what to do with it.': ('{count} zaznaczonego kanału nie ma w tym programie: {names}. Wybierz, co z nim zrobić.', '{count} zaznaczonych kanałów nie ma w tym programie: {names}. Wybierz, co z nimi zrobić.', '{count} zaznaczonych kanałów nie ma w tym programie: {names}. Wybierz, co z nimi zrobić.'),
    'This guide has all your ticked channels.': 'Ten program ma wszystkie zaznaczone kanały.',
    'The ticks you had with this guide come back.': 'Wróci zaznaczenie z czasu, gdy ten program był wybrany.',
    'Checking which ticked channels this guide has…': 'Sprawdzam, które zaznaczone kanały ma ten program…',
    'Could not check which channels this guide has: {error}': 'Nie udało się sprawdzić kanałów tego programu: {error}',
    'Its channels can be checked once the server or receiver is saved.': 'Kanały sprawdzę po zapisaniu serwera albo dekodera.',
    'Do not change the guide': 'Nie zmieniaj programu',
    'Untick the missing ones': 'Odznacz brakujące',
    'Choose channels anew': 'Wybierz kanały od nowa',
    'Keep and skip': 'Zostaw i pomijaj',
    'The missing channels': 'Brakujące kanały',
    'Saving unticks them. The ticks of the present guide are kept for the way back.': 'Po zapisaniu będą odznaczone. Zaznaczenie obecnego programu zostaje zapamiętane na wypadek powrotu.',
    'Tick at least one channel in the list below, then save.': 'Zaznacz na liście poniżej co najmniej jeden kanał i zapisz.',
    'They stay ticked and this guide skips them.': 'Zostaną zaznaczone, a ten program je pominie.',
    'Could not check. Refresh the page and try again.': 'Nie udało się sprawdzić. Odśwież stronę i spróbuj ponownie.',
    'Poland': 'Polska',
    'Albania': 'Albania',
    'Austria': 'Austria',
    'Brazil': 'Brazylia',
    'Bulgaria': 'Bułgaria',
    'Czechia': 'Czechy',
    'Denmark': 'Dania',
    'Finland': 'Finlandia',
    'Hong Kong': 'Hongkong',
    'Ireland': 'Irlandia',
    'Italy': 'Włochy',
    'Kenya': 'Kenia',
    'Luxembourg': 'Luksemburg',
    'Malaysia': 'Malezja',
    'Netherlands': 'Holandia',
    'New Zealand': 'Nowa Zelandia',
    'Nigeria': 'Nigeria',
    'Romania': 'Rumunia',
    'Serbia': 'Serbia',
    'Slovakia': 'Słowacja',
    'South Africa': 'RPA',
    'Sweden': 'Szwecja',
    'Turkey': 'Turcja',
    'Uruguay': 'Urugwaj',
    'USA': 'USA',
    'United Kingdom': 'Wielka Brytania',
    'France': 'Francja',
    'Germany': 'Niemcy',
    'Belgium': 'Belgia',
    'Switzerland': 'Szwajcaria',
    'Canada': 'Kanada',
    'logos': 'logotypy',
    'no logos': 'bez logotypów',
    '{count} past day': ('{count} miniony dzień', '{count} minione dni', '{count} minionych dni'),
    'no past days': 'bez minionych dni',
    'no directors': 'brak reżyserów',
    'free-to-air channels': 'kanały naziemne (darmowe)',
    'free channels': 'kanały darmowe',
    'all channels': 'wszystkie kanały',
    'Pluto TV channels only, about one day ahead': 'tylko kanały Pluto TV, około dzień do przodu',
    'Belgian channels in French': 'kanały belgijskie po francusku',
    'Swiss channels in French': 'kanały szwajcarskie po francusku',
    'Canadian channels in French': 'kanały kanadyjskie po francusku',
    'Search channels': 'Szukaj kanału',
    'XMLTV address': 'Adres XMLTV',
    'Decoder (Enigma2)': 'Dekoder (Enigma2)',
    'Films from the guide of your receiver, about a week ahead. Antenarr remembers the past days itself.': 'Filmy z programu Twojego dekodera, mniej więcej tydzień do przodu. Minione dni Antenarr pamięta sam.',
    'Address, also with the port': 'Adres, także z portem',
    'ADDRESS or ADDRESS:PORT': 'ADRES albo ADRES:PORT',
    'Login (if the receiver needs one)': 'Login (jeśli dekoder go wymaga)',
    'Password saved (empty = no change)': 'Zapisane (puste = bez zmian)',
    'No password': 'Bez hasła',
    'Remove the saved password': 'Usuń zapisane hasło',
    'Receiver: the address must look like this: 192.168.1.50 or 192.168.1.50:80. Login and password have their own fields.': 'Dekoder: adres musi wyglądać tak: 192.168.1.50 albo 192.168.1.50:80. Login i hasło mają osobne pola.',
    'Receiver: enter the address.': 'Dekoder: podaj adres.',
    'Receiver: the login or password has characters that are not allowed.': 'Dekoder: login lub hasło ma niedozwolone znaki.',
    'Receiver: with a password, give the login too.': 'Dekoder: do hasła podaj też login.',
    'Receiver: after changing the address, type the password again.': 'Dekoder: po zmianie adresu wpisz hasło jeszcze raz.',
    'the receiver rejected the login or password (HTTP {code})': 'dekoder odrzucił login lub hasło (HTTP {code})',
    'the receiver does not answer': 'dekoder nie odpowiada',
    'no OpenWebif answers at this address': 'pod tym adresem nie odpowiada OpenWebif',
    'the first channel list of the receiver has no TV channels': 'pierwsza lista kanałów dekodera nie ma kanałów TV',
    'the receiver has no TV guide yet': 'dekoder nie ma jeszcze programu TV',
    'No such channel.': 'Nie ma takiego kanału.',
    'Saving covers everything except the password.': 'Zapis obejmuje wszystko poza hasłem.',
    'Save settings': 'Zapisz ustawienia',
    'Panel password': 'Hasło do panelu',
    'Current password': 'Obecne hasło',
    'New password (at least 8 characters)': 'Nowe hasło (co najmniej 8 znaków)',
    'Change password': 'Zmień hasło',
    'Session': 'Sesja',
    'Signing out affects only this device.': 'Wylogowanie dotyczy tylko tego urządzenia.',
    'Sign out': 'Wyloguj',
    '{name}: the address must look like this: http://ADDRESS:PORT': '{name}: adres musi wyglądać tak: http://ADRES:PORT',
    '{name}: the token or key has characters that are not allowed.': '{name}: token lub klucz ma niedozwolone znaki.',
    '{name}: an enabled server needs an address and a token or key.': '{name}: włączony serwer potrzebuje adresu i tokenu lub klucza.',
    '{name}: first turn the server off and save, and clear the address once the collections are removed.': '{name}: najpierw wyłącz serwer i zapisz, a po usunięciu kolekcji wyczyść adres.',
    '{name}: after changing the address, type the token or key again.': '{name}: po zmianie adresu wpisz token lub klucz jeszcze raz.',
    'The number of days, the hour and the minutes must be numbers.': 'Liczba dni, godzina i minuty muszą być liczbami.',
    'The TV guide address must start with http:// or https://': 'Adres programu musi zaczynać się od http:// lub https://',
    'Choose at least one channel.': 'Wybierz choć jeden kanał.',
    # web6.py
    'Set a panel password. At least 8 characters.': 'Ustaw hasło do panelu. Co najmniej 8 znaków.',
    'Enter the panel password.': 'Podaj hasło do panelu.',
    'Sign in': 'Logowanie',
    'Source code on GitHub': 'Kod źródłowy na GitHubie',
    'New password': 'Nowe hasło',
    'Save and enter': 'Zapisz i wejdź',
    'Enter': 'Wejdź',
    'Error': 'Błąd',
    'Back to the panel': 'Wróć do panelu',
    'Something went wrong: {error}': 'Coś poszło nie tak: {error}',
    'Not added to Radarr: {error}': 'Nie dodano do Radarr: {error}',
    'too big': 'za duże',
    'The form came from another page. Open the panel and try again.': 'Formularz przyszedł z innej strony. Otwórz panel i spróbuj ponownie.',
    'The password is too short.': 'Hasło jest za krótkie.',
    'Too many attempts. Try again in 5 minutes.': 'Za dużo prób. Spróbuj za 5 minut.',
    'Wrong password.': 'Złe hasło.',
    'The password was not changed: the current one is different.': 'Hasło nie zostało zmienione: obecne jest inne.',
    'The password was not changed: the new one is too short.': 'Hasło nie zostało zmienione: nowe jest za krótkie.',
    # the setup wizard
    'Your films': 'Twoje filmy',
    'Radarr': 'Radarr',
    'Channels': 'Kanały',
    'Summary': 'Podsumowanie',
    'Step {step} of {steps}': 'Krok {step} z {steps}',
    'Close': 'Zamknij',
    'Back': 'Wstecz',
    'Skip': 'Pomiń',
    'Next': 'Dalej',
    'Connect': 'Połącz',
    'Leave as it is': 'Zostaw bez zmian',
    'Type the address.': 'Wpisz adres.',
    '{name}: paste the token or key.': '{name}: wklej token lub klucz.',
    'To find the token, open any film in Plex in a web browser, choose ⋯, then Get Info, then View XML. The token is at the end of the address, after X-Plex-Token=.': 'Token znajdziesz tak: otwórz w przeglądarce dowolny film w Plex, wybierz ⋯, potem „Uzyskaj informacje” i „Pokaż XML”. Token jest na końcu adresu, po X-Plex-Token=.',
    'Make the key in Jellyfin: Dashboard, API Keys, the + button.': 'Klucz utworzysz w Jellyfin: Kokpit, Klucze API, przycisk +.',
    'Tick at least one library.': 'Zaznacz przynajmniej jedną bibliotekę.',
    'Where are your films?': 'Gdzie masz filmy?',
    'Choose the program you watch your films in. Antenarr adds rows there with the films that are on TV.': 'Wybierz program, w którym oglądasz swoje filmy. Antenarr doda w nim rzędy z filmami, które lecą w telewizji.',
    '{name}: connect this server in the first step.': '{name}: najpierw połącz ten serwer w pierwszym kroku.',
    'Choose a TV guide.': 'Wybierz program TV.',
    'This TV guide has no channels.': 'W tym programie TV nie ma żadnych kanałów.',
    'Could not read this TV guide: {error}': 'Nie udało się odczytać tego programu TV: {error}',
    'Where does the TV guide come from?': 'Skąd brać program TV?',
    'Choose your country and one of the ready guides. Not sure? Take the first one.': 'Wybierz kraj i jeden z gotowych programów. Nie wiesz który? Weź pierwszy.',
    'Films from the TV guide {name} has for live television, with its channel logos. Only read.': 'Filmy z programu TV, który {name} ma dla telewizji na żywo, z jego logotypami kanałów. Tylko odczyt.',
    'Which channels do you have?': 'Które kanały masz?',
    'Tick the channels you can watch. Films on other channels are left out.': 'Zaznacz kanały, które możesz oglądać. Filmy z pozostałych są pomijane.',
    'No TV guide yet: go back and choose one.': 'Nie ma jeszcze programu TV: wróć i wybierz go.',
    'Tick at least one channel.': 'Zaznacz przynajmniej jeden kanał.',
    'The key is in Radarr under Settings, General.': 'Klucz znajdziesz w Radarr: Settings, General.',
    'Choose a quality profile and a folder.': 'Wybierz profil jakości i folder.',
    'Do you use Radarr?': 'Używasz Radarr?',
    'Radarr is a program that fetches films. With it, "Missing" gets an "Add to Radarr" button. Without Radarr, skip this step.': 'Radarr to program do pobierania filmów. Z nim w „Czego brakuje” pojawia się przycisk „Dodaj do Radarra”. Jeśli go nie masz, pomiń ten krok.',
    'Looking for your films…': 'Szukam Twoich filmów…',
    'Antenarr is reading the TV guide and your library. The first time it can take a few minutes.': 'Antenarr czyta program TV i Twoją bibliotekę. Za pierwszym razem może to potrwać kilka minut.',
    'No film library is connected.': 'Nie ma połączonej żadnej biblioteki filmów.',
    'Run the wizard again': 'Przejdź kreator jeszcze raz',
    'Correct the step: {name}': 'Popraw krok: {name}',
    'Something needs correcting': 'Coś trzeba poprawić',
    'What you have set up is saved.': 'To, co ustawiono, jest zapisane.',
    'Go to Antenarr': 'Przejdź do Antenarra',
    '{server}: {films} in your library': '{server}: {films} w Twojej bibliotece',
    'TV guide of your channels: {films}': 'Program TV Twoich kanałów: {films}',
    'On TV now from your library: {films}': 'Teraz w TV z Twojej biblioteki: {films}',
    'On TV today from your library: {films}': 'Dziś w TV z Twojej biblioteki: {films}',
    'On TV, but not in your library: {films}': 'Były lub będą w TV, a nie masz ich: {films}',
    'For example': 'Na przykład',
    'No film from your library is on these channels at the moment. New ones show up as the TV guide moves on.': 'W tej chwili na tych kanałach nie leci żaden film z Twojej biblioteki. Pojawią się, gdy będą w programie.',
    'Radarr does not answer: check its step.': 'Radarr nie odpowiada: sprawdź jego krok.',
    'Done, it works': 'Gotowe, działa',
    'Antenarr now looks after this by itself. You can change everything in Settings.': 'Antenarr pilnuje teraz tego sam. Wszystko możesz zmienić w Ustawieniach.',
    'Set up step by step': 'Ustaw krok po kroku',
    'Setup wizard': 'Kreator ustawień',
    'The most important settings step by step. Your present ones stay.': 'Najważniejsze ustawienia krok po kroku. Obecne zostają.',
}
