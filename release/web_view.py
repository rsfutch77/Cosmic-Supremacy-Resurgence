"""
web_view.py: the launcher's window as a web page in the game's own skin

The view `launcher.Launcher` draws through, by pywebview over release\\webui.
The page draws what this file tells it (window.ui.set and friends in app.js)
and hands the player's presses back through `Bridge`, pywebview's js_api.

Threading: one controller thread runs every Launcher call, timer and posted
press, one at a time. A prompt waits by running that same loop, so timers keep
running underneath a dialog.
"""
from __future__ import annotations

import ctypes
import heapq
import itertools
import json
import os
import queue
import sys
import threading
import time
import traceback

import launcher as L

PAGE_W, PAGE_H = 720, 540
SCAN_W, SCAN_H = 420, 190       # the scan-pending window

# The launcher's meaning colours (launcher.OK and the rest), mapped to ones
# that read on the table's slate and on the status line's light blue. Each
# holds 4.5:1 on every row colour, hovered included (WCAG 1.4.3).
ON_DARK = {L.TEXT: "#e8eef2", L.DIM: "#aebdca", L.FAINT: "#9aa9b6",
           L.ACCENT: "#a3d8fe", L.OK: "#3ddc84", L.WARN: "#ffb020",
           L.BAD: "#ff8a80"}
ON_LIGHT = {L.OK: "#17803d", L.WARN: "#9a5b00", L.BAD: "#b3261e"}
ON_LIGHT_TEXT = "#0a1a33"


def webui_dir() -> str:
    """The page's folder: bundled in a release, beside this file in a checkout."""
    bundled = L.bundled("webui")
    if os.path.isdir(bundled):
        return bundled
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "webui")


def ensure_art(webui: str) -> None:
    """Extract the game's UI art beside the page when it is not there yet.

    A release carries it, extracted by build.ps1. A checkout extracts it once
    from the client the repo tracks.
    """
    art = os.path.join(webui, "art")
    if os.path.isdir(art) and os.listdir(art):
        return
    import extract_ui_art
    exe = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "client", "CosmicSupremacy.exe")
    extract_ui_art.main(["extract_ui_art", exe, art])


class Bridge:
    """What the page can ask for. Each call posts its work to the controller
    thread and returns at once. A press before the Launcher exists is dropped.
    """

    def __init__(self, view: "WebView"):
        self._view = view

    def _post(self, act):
        """Post `act(app)` to the controller thread."""
        view = self._view
        view.post(lambda: view.app is not None and act(view.app))

    def ready(self):
        self._view._page_ready.set()

    def play(self, mode_id, fresh=False):
        def act(app):
            mode = next((m for m in app.modes if m.get("id") == mode_id), None)
            if mode is not None:
                app.on_play(mode, fresh=fresh)
        self._post(act)

    def new_game(self, mode_id):
        self.play(mode_id, fresh=True)

    def page(self, name):
        if name == "galaxies":
            self._post(lambda app: app.show_galaxies())
        elif name in ("home", "log"):
            self._post(lambda app: app.show_page(name))

    def change_name(self):
        self._post(lambda app: app.on_change_name())

    def account(self):
        self._post(lambda app: app.on_account())

    def sort(self, key):
        self._post(lambda app: app.sort_by(key))

    def refresh(self):
        self._post(lambda app: app.refresh_games())

    def row(self, index):
        self._post(lambda app: self._view.row_pressed(index))

    def replay(self, index):
        self._post(lambda app: self._view.replay_pressed(index))

    def control(self, key):
        def act(app):
            action = {"load": app.on_load, "save": app.on_save,
                      "turn": app.on_next_turn}.get(key)
            if action is not None:
                action()
        self._post(act)

    def send_log(self):
        self._post(lambda app: app.offer_log())

    def update(self):
        self._post(lambda app: app.on_update())

    def log_refs(self):
        self._post(lambda app: app.show_log_refs())

    def open_site(self, name):
        """Open one of the site's pages in the browser. Only the names in
        `launcher.SITE_PAGES` open anything."""
        url = L.SITE_PAGES.get(str(name))
        if url:
            import webbrowser
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True,
                             name="open-site").start()

    def resolve(self, pid, value, text=None):
        self._view.resolve(pid, value, text)

    def minimize(self):
        self._view.window.minimize()

    def close(self):
        self._post(lambda app: app.on_close())


class ScanBridge:
    """What the scan-pending window can ask for: its buttons."""

    def __init__(self, view: "WebView"):
        self._view = view

    def ready(self):
        view = self._view
        view.post(view._scan_page_ready)

    def press(self, name):
        view = self._view
        view.post(lambda: view.app is not None
                  and view.app.on_scan_press(str(name)))


class _Either:
    """Set when either of two Events is, for `_pump(until=...)`."""

    def __init__(self, a, b):
        self.a, self.b = a, b

    def is_set(self) -> bool:
        return self.a.is_set() or self.b.is_set()


class WebView:
    """The launcher's window: every method the Launcher calls on its view."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.app = None
        self.window = None
        self._calls: "queue.Queue" = queue.Queue()
        self._timers: list = []
        self._seq = itertools.count()
        self._page_ready = threading.Event()
        self._closed = False
        self._closing = False
        self._icon = None
        self._shown = False
        self._hwnd = None
        self._prompt_ids = itertools.count(1)
        self._answers: dict = {}
        self._row_actions: list = []
        self._row_replays: list = []
        # What the page shows now, so a repaint that changes nothing sends
        # nothing.
        self._sent: dict = {}
        # The scan-pending window, its page loaded, and what it shows.
        self._scan_win = None
        self._scan_ready = False
        self._scan_state = None

    def run(self, make_app) -> None:
        """Open the window and run `make_app()` on the controller thread once
        the page is up. Returns when the window has closed."""
        import webview
        webui = webui_dir()
        ensure_art(webui)
        self.window = webview.create_window(
            self.cfg["product"], os.path.join(webui, "index.html"),
            js_api=Bridge(self), width=PAGE_W, height=PAGE_H, resizable=False,
            frameless=True, easy_drag=False, background_color="#001428")
        self.window.events.shown += self._on_shown
        self.window.events.closing += self._on_closing
        self.window.events.closed += self._on_closed
        self.window.events.restored += self._on_restored
        # Named, so a missing runtime fails here.
        webview.start(self._controller, (make_app,), gui="edgechromium",
                      http_server=True,
                      debug=L.dev_switches() and "--debug" in sys.argv)

    def _controller(self, make_app) -> None:
        self._page_ready.wait()
        try:
            self.app = make_app()
        except Exception:
            self._report(traceback.format_exc())
            self.close()
            return
        self._pump()

    def post(self, fn) -> None:
        """Run `fn` on the controller thread. Safe from any thread."""
        self._calls.put(fn)

    def _pump(self, until: "threading.Event | None" = None) -> None:
        """Run posted calls and due timers until the window closes, or until
        `until` is set. This is the controller thread's event loop, and a
        prompt waiting for its answer runs it too."""
        while not self._closed and not (until is not None and until.is_set()):
            wait = 0.25
            if self._timers:
                wait = max(0.0, min(wait, self._timers[0][0] - time.monotonic()))
            try:
                fn = self._calls.get(timeout=wait)
            except queue.Empty:
                fn = None
            if fn is not None:
                self._run(fn)
            now = time.monotonic()
            while self._timers and self._timers[0][0] <= now and not self._closed:
                _due, _seq, timer = heapq.heappop(self._timers)
                self._run(timer)

    def _run(self, fn) -> None:
        try:
            fn()
        except Exception:
            # A failed callback is reported and the loop carries on.
            self._report(traceback.format_exc())

    def _report(self, detail: str) -> None:
        sys.stderr.write(detail)
        if self.app is not None:
            self.app._persist("window: " + detail.strip().replace("\n", "\n    "))

    def _js(self, fn: str, arg) -> None:
        if self.window is not None and not self._closed:
            self.window.run_js(f"window.ui.{fn}({json.dumps(arg)})")

    def show_scan(self, state) -> None:
        """The scan-pending window, kept above the game, or None to close it.

        `state` is `{"title", "text", "countdown", "buttons"}`, the buttons
        named `retry`, `restart` and `close`; `retry` waits out `countdown`
        seconds. The client draws nothing while it waits on an answer, so
        this is its own window, not a prompt here.
        """
        if state is None:
            win, self._scan_win = self._scan_win, None
            self._scan_state = None
            if win is not None:
                try:
                    win.destroy()
                except Exception:                           # noqa: BLE001
                    pass
            return
        self._scan_state = state
        if self._scan_win is None:
            import webview
            self._scan_ready = False
            self._scan_win = webview.create_window(
                "Scan", os.path.join(webui_dir(), "scan.html"),
                js_api=ScanBridge(self), width=SCAN_W, height=SCAN_H,
                resizable=False, frameless=True, easy_drag=True, on_top=True,
                background_color="#001428")
            return
        if self._scan_ready:
            self._scan_win.run_js(f"window.scan.set({json.dumps(state)})")

    def _scan_page_ready(self) -> None:
        self._scan_ready = True
        if self._scan_win is not None and self._scan_state is not None:
            self._scan_win.run_js(
                f"window.scan.set({json.dumps(self._scan_state)})")

    def _set(self, **state) -> None:
        self._js("set", state)

    def _changed(self, key, value) -> bool:
        if self._sent.get(key) == value:
            return False
        self._sent[key] = value
        return True

    def _on_shown(self) -> None:
        self._shown = True
        self._hwnd = self.window.native.Handle.ToInt64()
        self._dress()

    def _on_restored(self) -> None:
        if self.app is not None:
            self.post(self.app.on_restored)

    def is_minimized(self) -> bool:
        """Whether the window is minimised to the taskbar, asked of Windows
        by the handle taken when it was shown, so any thread may ask."""
        if self._hwnd is None or self._closed:
            return False
        return bool(ctypes.windll.user32.IsIconic(self._hwnd))

    def _dress(self) -> None:
        """Exact size, the taskbar icon, and taskbar minimize for a window with
        no title bar."""
        user32 = ctypes.windll.user32
        hwnd = self.window.native.Handle.ToInt64()
        # pywebview subtracts a title bar and borders a frameless window does
        # not have, so the size is set here in this monitor's pixels.
        scale = user32.GetDpiForWindow(hwnd) / 96
        swp_nomove, swp_nozorder = 0x2, 0x4
        user32.SetWindowPos(hwnd, None, 0, 0, round(PAGE_W * scale),
                            round(PAGE_H * scale), swp_nomove | swp_nozorder)
        if self._icon:
            lr_loadfromfile, image_icon, wm_seticon = 0x10, 1, 0x80
            for which, size in ((1, 32), (0, 16)):
                h = user32.LoadImageW(None, self._icon, image_icon, size, size,
                                      lr_loadfromfile)
                if h:
                    user32.SendMessageW(hwnd, wm_seticon, which, h)
        # A borderless form has no minimize box, which taskbar minimize needs.
        gwl_style, ws_minimizebox = -16, 0x00020000
        user32.SetWindowLongW.restype = ctypes.c_long
        style = user32.GetWindowLongW(hwnd, gwl_style)
        user32.SetWindowLongW(hwnd, gwl_style, style | ws_minimizebox)

    def _on_closing(self):
        """Alt+F4 and the taskbar's Close ask the Launcher, as the X does."""
        if self._closing or self.app is None:
            return True
        self.post(self.app.on_close)
        return False

    def _on_closed(self) -> None:
        self._closed = True
        self.post(lambda: None)

    def build(self, app) -> None:
        self.app = app
        self._set(
            product=app.cfg["product"],
            modes=self._modes(app),
            columns=[{"key": c.key, "heading": c.heading}
                     for c in L.GALAXY_COLUMNS],
            controls=[{"key": k, "label": label} for k, label in L.CONTROLS],
            page="home")
        self.show_sort(app.sort_key, app.sort_desc)

    def _modes(self, app) -> list:
        return [{"id": m.get("id"), "title": m["title"], "blurb": m["blurb"],
                 "ready": L.is_playable(m),
                 "continues": bool(m.get("continues")),
                 "done": L.mode_done(m, getattr(app, "data_dir", None))}
                for m in app.modes]

    def show_modes(self, app) -> None:
        """Redraw the mode rows, for a change such as a finished Tutorial."""
        self._set(modes=self._modes(app))

    def after(self, ms: int, fn) -> None:
        heapq.heappush(self._timers,
                       (time.monotonic() + ms / 1000.0, next(self._seq), fn))

    def close(self) -> None:
        self._closing = True
        self._closed = True
        if self.window is not None:
            self.window.destroy()

    def set_icon(self, path: str) -> None:
        self._icon = path
        if self._shown:
            self._dress()

    def show_identity(self, player) -> None:
        self._set(name=player or "")

    def show_account(self, email) -> None:
        self._set(account=email or "")

    def show_build(self, text: str) -> None:
        if self._changed("build", text):
            self._set(build=text)

    def show_update(self, text: str) -> None:
        if self._changed("update", text or ""):
            self._set(update=text or "")

    def show_news(self, item) -> None:
        """The news panel under the modes: a dict of title, date, text and an
        image data URI, all drawn as plain text; None shows none."""
        if self._changed("news", item or None):
            self._set(news=item or None)

    def set_status(self, text: str, colour: str) -> None:
        self._set(status={"text": text,
                          "colour": ON_LIGHT.get(colour, ON_LIGHT_TEXT)})

    def show_capture(self, text: str, colour: str) -> None:
        value = {"text": text, "colour": ON_LIGHT.get(colour, ON_LIGHT_TEXT)}
        if self._changed("capture", value):
            self._set(capture=value)

    def disable_modes(self) -> None:
        self._set(modesDisabled=True)

    def show_controls(self, show: bool) -> None:
        if self._changed("controls_shown", bool(show)):
            self._set(controlsShown=bool(show))

    def set_control(self, key: str, enabled=None, text=None) -> None:
        now = dict(self._sent.get(("control", key)) or {})
        if enabled is not None:
            now["enabled"] = bool(enabled)
        if text is not None:
            now["text"] = text
        if self._changed(("control", key), now):
            self._set(control=dict(now, key=key))

    def set_turn_label(self, text: str) -> None:
        if self._changed("turn_label", text):
            self._set(turnLabel=text)

    def show_page(self, name: str) -> None:
        self._set(page=name)

    def show_sort(self, key: str, desc: bool) -> None:
        self._set(sort={"key": key, "desc": bool(desc)})

    def set_games_status(self, text: str, colour: str, quiet: bool = False) -> None:
        """A quiet line is shown but not announced to a screen reader."""
        self._set(gamesStatus={"text": text,
                               "colour": ON_DARK.get(colour, colour),
                               "quiet": bool(quiet)})

    def draw_galaxies(self, rows, note: str = "") -> None:
        self._sent = {k: v for k, v in self._sent.items()
                      if not (isinstance(k, tuple) and k[0] == "cell")}
        if rows is None:
            self._row_actions = []
            self._row_replays = []
            self._set(galaxies={"rows": None, "note": note})
            return
        # A greyed-out button presses nothing, whatever the page sends.
        self._row_actions = [row.on_action if row.enabled else None
                             for row in rows]
        self._row_replays = [getattr(row, "on_replay", None) for row in rows]
        drawn = []
        for r, row in enumerate(rows):
            for i, cell in enumerate(row.cells):
                self._sent[("cell", r, i)] = tuple(cell)
            drawn.append({"cells": [[t, ON_DARK.get(c, c)] for t, c in row.cells],
                          "action": row.action, "enabled": row.enabled,
                          "replay": self._row_replays[r] is not None})
        self._set(galaxies={"rows": drawn, "note": ""})

    def row_pressed(self, index: int) -> None:
        if 0 <= index < len(self._row_actions) and self._row_actions[index]:
            self._row_actions[index]()

    def replay_pressed(self, index: int) -> None:
        replays = getattr(self, "_row_replays", [])
        if 0 <= index < len(replays) and replays[index]:
            replays[index]()

    def set_cell(self, row: int, column: int, text: str, colour: str) -> None:
        key = ("cell", row, column)
        if key in self._sent and self._changed(key, (text, colour)):
            self._set(cell={"row": row, "column": column, "text": text,
                            "colour": ON_DARK.get(colour, colour)})

    def set_hint(self, text: str) -> None:
        if self._changed("hint", text or ""):
            self._set(hint=text or "")

    def append_log(self, msg: str) -> None:
        self._js("log", [msg])

    def show_log_refs_link(self) -> None:
        self._set(logRefs=True)

    def _prompt(self, spec: dict):
        """Show a dialog and run the controller loop until it is answered.

        Returns (value, text): the pressed button's value, and the input's text
        for a prompt that has one. A window closed underneath answers the
        prompt's cancel value.
        """
        pid = next(self._prompt_ids)
        done = threading.Event()
        self._answers[pid] = [done, (spec.get("cancel"), None)]
        self._js("prompt", dict(spec, id=pid))
        self._pump(until=done)
        return self._answers.pop(pid)[1]

    def resolve(self, pid, value, text) -> None:
        """The page's answer to a prompt. Called on a js_api thread."""
        slot = self._answers.get(pid)
        if slot is not None:
            slot[1] = (value, text)
            slot[0].set()
            self.post(lambda: None)

    def _buttons(self, *pairs):
        return [{"label": label, "value": value} for label, value in pairs]

    def warn(self, msg: str) -> None:
        self._prompt({"title": self.cfg["product"], "text": msg,
                      "buttons": self._buttons(("OK", True)),
                      "cancel": True, "default": True})

    def error(self, msg: str) -> None:
        self.warn(msg)

    def ask_yes_no(self, msg: str) -> bool:
        value, _ = self._prompt({"title": self.cfg["product"], "text": msg,
                                 "buttons": self._buttons(("No", False),
                                                          ("Yes", True)),
                                 "cancel": False, "default": True})
        return bool(value)

    def ask_ok_cancel(self, title: str, msg: str) -> bool:
        value, _ = self._prompt({"title": title, "text": msg,
                                 "buttons": self._buttons(("Cancel", False),
                                                          ("OK", True)),
                                 "cancel": False, "default": True})
        return bool(value)

    def ask_open_file(self, title: str, initialdir: str, filetypes) -> str:
        import webview
        types = tuple(f"{label} ({pattern})" for label, pattern in filetypes)
        picked = self.window.create_file_dialog(
            webview.OPEN_DIALOG, directory=initialdir, file_types=types)
        return picked[0] if picked else ""

    def ask_name(self, text: str, current: str, rules: str, validate,
                 title: str = "Your name"):
        """Ask until `validate` takes a name or the player cancels. A refusal
        comes back in the same dialog, above the rules."""
        problem = ""
        while True:
            value, raw = self._prompt({
                "title": title, "text": text, "note": rules,
                "error": problem,
                "input": {"label": "Name", "value": current,
                          "maxlength": L.NAME_LIMIT},
                "buttons": self._buttons(("Cancel", None), ("Save", "save")),
                "cancel": None, "default": "save"})
            if value != "save":
                return None
            name, problem = validate(raw or "")
            if name:
                return name
            current = raw or ""

    def ask_fields(self, title: str, text: str, fields, buttons,
                   error: str = "", note: str = "", default=None):
        """A dialog of several inputs. `fields` holds (name, label, kind,
        value), kind being "text", "email" or "password"; `buttons` holds
        (label, value). Returns (pressed value, {name: text}), with None for
        the value when cancelled."""
        value, got = self._prompt({
            "title": title, "text": text, "note": note, "error": error,
            "inputs": [{"name": name, "label": label, "type": kind,
                        "value": value or ""}
                       for name, label, kind, value in fields],
            "buttons": self._buttons(*buttons), "wide": len(buttons) > 4,
            "cancel": None, "default": default})
        return value, (got if isinstance(got, dict) else {})

    def wait_for(self, text: str, work, cancel=None):
        """Run `work()` off the controller thread with `text` on screen, keep
        the window answering meanwhile, and return or raise what it did.

        With `cancel`, an Event, the dialog has a Cancel button that sets it,
        and `work` is waited for until it gives up.
        """
        pid = next(self._prompt_ids)
        finished, pressed = threading.Event(), threading.Event()
        box = {}

        def runner():
            try:
                box["result"] = work()
            except Exception as exc:
                box["error"] = exc
            finished.set()
            self.post(lambda: None)

        spec = {"id": pid, "kind": "busy", "title": self.cfg["product"],
                "text": text, "buttons": []}
        if cancel is not None:
            self._answers[pid] = [pressed, (None, None)]
            spec["buttons"] = self._buttons(("Cancel", "cancel"))
        self._js("prompt", spec)
        threading.Thread(target=runner, daemon=True, name="wait_for").start()
        self._pump(until=_Either(finished, pressed))
        if not finished.is_set() and cancel is not None:
            cancel.set()
            self._pump(until=finished)
        self._answers.pop(pid, None)
        self._js("dismiss", pid)
        if not finished.is_set():
            raise RuntimeError("the window closed before " + text)
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def choose(self, title: str, body: str, choices):
        value, _ = self._prompt({
            "title": title, "text": body,
            "buttons": [{"label": label, "value": value, "primary": primary}
                        for label, value, primary in choices],
            "cancel": None})
        return value

    def beta_notice(self, heading: str, lead: str, body: str) -> bool:
        value, _ = self._prompt({
            "kind": "notice", "title": heading, "text": lead, "body": body,
            "buttons": self._buttons(("Not yet", False), ("Join", True)),
            "cancel": False})
        return bool(value)

    def log_refs(self, title: str, body: str, refs) -> None:
        self._prompt({"title": title, "text": body,
                      "refs": [{"id": ref, "when": when} for ref, when in refs],
                      "copy": L.LOG_COPY, "copied": L.LOG_COPIED,
                      "buttons": self._buttons(("Close", None)),
                      "cancel": None, "default": None})
