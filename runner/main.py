"""Basecamp One desktop app for testers: starts the runner and opens the app window.

The app is the web build's page (site/), served on 127.0.0.1, with the model running here (ONNX Runtime on DirectML,
fp16-safe graphs of the .bcmodel packages in models/). The window is Edge or Chrome in app mode with its own profile
(the library, imported models and settings live there, tied to the fixed port); without either, the default browser. Closing the window ends the runner
after a short grace period; starting the app again while it runs only opens a new window.

  BasecampOne.exe [--port 8781] [--site <dir>] [--models <dir>] [--profile <dir>] [--no-window]
Development:  python main.py --site ../dist --models build/models --profile build/profile
"""
import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

VERSION = "0.1.0-dev"
PORT = 8781
IDLE_SECONDS = 20          # after the last window closed (a reload reconnects well within this)
START_SECONDS = 60         # after launch, for a first window that never connects (a slow machine opens it well within this)


def app_dir():
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/runner/hello", timeout=1) as reply:
            return json.load(reply).get("runner") == "basecamp-one"
    except Exception:
        return False


def app_browser():
    """A Chromium browser that can open a bare app window (--app): Edge, then Chrome. Edge can be uninstalled (it is
    not on every machine), so neither is assumed; without both the app opens in the default browser."""
    for name, parts in (("msedge", (r"Microsoft\Edge\Application\msedge.exe",)),
                        ("chrome", (r"Google\Chrome\Application\chrome.exe",))):
        found = shutil.which(name)
        if found:
            return found
        for root in ("%ProgramFiles(x86)%", "%ProgramFiles%", "%LOCALAPPDATA%"):
            for part in parts:
                candidate = Path(os.path.expandvars(root)) / part
                if candidate.is_file():
                    return str(candidate)
    return None


def open_window(url, profile):
    browser = app_browser()
    if browser:
        profile.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                          "--no-default-browser-check", "--window-size=1600,960"])
    else:
        webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="Basecamp One")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--site", type=Path, default=app_dir() / "site")
    parser.add_argument("--models", type=Path, default=app_dir() / "models")
    parser.add_argument("--profile", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BasecampOne" / "window")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--reattach", action="store_true",
                        help="after an update: no new window (the open one reloads); stop if none comes back")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    if sys.stdout is None:          # the built app has no console: messages and errors go to a log next to the profile
        log = args.profile.parent / "runner.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)

    if already_running(args.port):
        if not args.no_window:
            open_window(url, args.profile)
        return

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from server import Server
    from store import Store

    # The version is the VERSION file's (written by the build and replaced by every update), so an updated app never
    # reports the version it was built from; the constant is for development runs.
    version = VERSION
    try:
        version = json.loads((app_dir() / "VERSION").read_text(encoding="utf-8")).get("version") or VERSION
    except (OSError, ValueError):
        pass

    store = Store(args.models)
    for problem in store.problems:
        print("model package skipped:", problem, flush=True)
    if not store.catalogue():
        sys.exit(f"No models in {args.models}")

    loop = asyncio.new_event_loop()
    stop = loop.create_future()
    idle = {"timer": None}

    def on_idle(seconds=IDLE_SECONDS):
        if args.no_window:
            return
        def maybe_stop():
            if server.connection is None and not stop.done():
                stop.set_result(None)
        if idle["timer"]:                # only the newest countdown counts, so an older one cannot cut a reload short
            idle["timer"].cancel()
        idle["timer"] = threading.Timer(seconds, lambda: loop.call_soon_threadsafe(maybe_stop))
        idle["timer"].start()

    def on_install():                    # the update swaps files once this process has exited
        loop.call_soon_threadsafe(lambda: stop.done() or stop.set_result(None))

    server = Server(args.site, store, args.port, version, on_idle=on_idle, on_install=on_install)
    # A source checkout is updated with git pull. Only a packaged installation can swap its executable.
    if getattr(sys, "frozen", False):
        from updater import Updater
        server.updater = Updater(app_dir(), args.profile.parent, server.update_changed)
        server.updater.relaunch = ["--reattach", "--profile", str(args.profile), "--port", str(args.port)]
        server.updater.check()
    print(f"Basecamp One {version} on {url} ({len(store.catalogue())} models)", flush=True)
    if args.reattach:
        on_idle()                        # the open window reconnects within seconds; if it was closed, stop again
    elif not args.no_window:
        threading.Timer(0.5, open_window, (url, args.profile)).start()
        on_idle(START_SECONDS)           # if the window never connects (failed to open, closed while loading), stop anyway
    try:
        loop.run_until_complete(server.run(stop))
    except KeyboardInterrupt:
        pass
    finally:
        if idle["timer"]:
            idle["timer"].cancel()


if __name__ == "__main__":
    main()
