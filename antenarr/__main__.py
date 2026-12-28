"""python3 -m antenarr               the service: panel + periodic update
python3 -m antenarr --dry-run    one pass without changes in Plex and Jellyfin
python3 -m antenarr --once       one pass
python3 -m antenarr --setup-code  the code for the first password, nothing when one is set"""
import logging, os, signal, sys, threading

from . import config, migrate, web
from .engine import Engine


def stop(*_):
    sys.exit(0)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    os.makedirs(config.STATE_DIR, mode=0o700, exist_ok=True)
    if sys.argv[1:] == ["--setup-code"]:  # for the installer
        if not config.load()["password"]:
            print(config.setup_code())
        return
    signal.signal(signal.SIGTERM, stop)  # in a container the app is process 1, which ignores it otherwise
    migrate.run()
    port = int(os.environ.get("ANTENARR_PORT", "8484"))
    try:
        if not config.load()["password"] and not sys.argv[1:]:  # also sets the language
            web.announce(port)
    except RuntimeError as ex:  # broken settings: the panel starts and says what is wrong
        if sys.argv[1:]:
            raise
        logging.getLogger("antenarr").error("%s", ex)
    engine = Engine()
    if sys.argv[1:] in (["--dry-run"], ["--once"]):
        st = engine.run(dry=sys.argv[1] == "--dry-run")
        for kind, s in st["servers"].items():
            print(kind, s["name"], s["libraries"])
        print("rows:", {k: len(v) for k, v in st["rows"].items()}, "| errors:", st["errors"])
        return
    threading.Thread(target=engine.loop, daemon=True).start()
    web.serve(engine, port)


if __name__ == "__main__":
    main()
