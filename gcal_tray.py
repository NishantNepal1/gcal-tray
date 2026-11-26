#!/usr/bin/env python3
"""gcal-tray — a Google Calendar desktop client for GNOME.

* Main window: day / week / month / agenda views rendered in a WebKit view (ui/index.html)
* Top-bar indicator: next event + countdown, quick menu
* Desktop notifications before events start
"""
import datetime as dt
import json
import os
import signal
import subprocess
import sys
import threading
import uuid
import webbrowser

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

from google.auth.transport.requests import Request  # noqa: E402
from google.oauth2.credentials import Credentials  # noqa: E402
from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402
from googleapiclient.discovery import build  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly",
          "https://www.googleapis.com/auth/calendar.events"]
APP_DIR = os.path.dirname(os.path.realpath(__file__))
UI_FILE = os.path.join(APP_DIR, "ui", "index.html")
CONFIG_DIR = os.path.expanduser("~/.config/gcal-tray")
CREDS_FILE = os.path.join(CONFIG_DIR, "credentials.json")
TOKEN_FILE = os.path.join(CONFIG_DIR, "token.json")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")

DEFAULT_SETTINGS = {
    "days_ahead": 7,              # look-ahead for top bar, "Up next" and notifications
    "refresh_minutes": 5,
    "notify_minutes_before": 10,  # 0 disables notifications
    "max_label_chars": 28,
    "hour12": False,              # true → 2:30pm, false → 14:30
    "week_starts_on": 0,          # 0 = Sunday, 1 = Monday
    "default_view": "week",
    "hidden_calendars": [],
}

# GNOME accent-color → hex (orange uses Ubuntu's orange)
ACCENTS = {
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800",
    "orange": "#e95420", "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac",
    "slate": "#6f8396",
}


# ---------------------------------------------------------------- helpers
def load_settings():
    s = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE) as f:
            s.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"settings.json ignored: {e}", file=sys.stderr)
    save_settings(s)  # writes any new keys so they're discoverable
    return s


def save_settings(s):
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def parse_time(t):
    """(aware datetime, all_day) from a Google event start/end object."""
    if "dateTime" in t:
        return dt.datetime.fromisoformat(t["dateTime"].replace("Z", "+00:00")).astimezone(), False
    return dt.datetime.combine(dt.date.fromisoformat(t["date"]), dt.time.min).astimezone(), True


def parse_iso(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()


def now_local():
    return dt.datetime.now().astimezone()


def humanize_delta(delta):
    mins = int(delta.total_seconds() // 60)
    if mins < 1:
        return "now"
    if mins < 60:
        return f"in {mins}m"
    h, m = divmod(mins, 60)
    return f"in {h}h {m}m" if m else f"in {h}h"


def json_default(o):
    if isinstance(o, (dt.datetime, dt.date)):
        return o.isoformat()
    raise TypeError(type(o))


def api_error(err):
    if isinstance(err, HttpError):
        try:
            return json.loads(err.content)["error"]["message"]
        except Exception:
            return err.reason or str(err)
    return str(err) or type(err).__name__


def drop_none(d):
    if isinstance(d, dict):
        return {k: drop_none(v) for k, v in d.items() if v is not None}
    return d


def open_url(url):
    if url and url.startswith(("https://", "http://")):
        webbrowser.open(url)


# ---------------------------------------------------------------- Google API
class CalendarClient:
    def __init__(self):
        self.service = None
        self.calendars = []
        self.palette = {}
        self.lock = threading.Lock()  # httplib2 is not thread-safe

    @staticmethod
    def has_client_secret():
        return os.path.exists(CREDS_FILE)

    def authenticate(self):
        creds = None
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE) as f:
                granted = set(json.load(f).get("scopes") or [])
            if set(SCOPES) <= granted:
                creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        if not creds or not creds.valid:
            flow = InstalledAppFlow.from_client_secrets_file(CREDS_FILE, SCOPES)
            creds = flow.run_local_server(port=0, open_browser=True)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
        os.chmod(TOKEN_FILE, 0o600)
        self.service = build("calendar", "v3", credentials=creds, cache_discovery=False)

    def ensure(self):
        if not self.service:
            self.authenticate()
        if not self.calendars:
            self.load_meta()

    def load_meta(self):
        items, page = [], None
        while True:
            r = self.service.calendarList().list(pageToken=page).execute()
            items += r.get("items", [])
            page = r.get("nextPageToken")
            if not page:
                break
        cals = [{
            "id": c["id"],
            "name": c.get("summaryOverride") or c.get("summary") or c["id"],
            "color": c.get("backgroundColor", "#4285f4"),
            "primary": bool(c.get("primary")),
            "writable": c.get("accessRole") in ("owner", "writer"),
        } for c in items if c.get("selected") or c.get("primary")]
        cals.sort(key=lambda c: (not c["primary"], c["name"].lower()))
        self.calendars = cals
        try:
            colors = self.service.colors().get().execute()
            self.palette = {k: v["background"] for k, v in colors.get("event", {}).items()}
        except Exception:
            pass

    def fetch(self, time_min, time_max):
        out = []
        for cal in self.calendars:
            page = None
            while True:
                try:
                    resp = self.service.events().list(
                        calendarId=cal["id"], timeMin=time_min.isoformat(),
                        timeMax=time_max.isoformat(), singleEvents=True,
                        orderBy="startTime", maxResults=2500, pageToken=page,
                    ).execute()
                except HttpError as e:
                    print(f"skipping calendar {cal['name']}: {e}", file=sys.stderr)
                    break
                for ev in resp.get("items", []):
                    n = self._normalize(ev, cal)
                    if n:
                        out.append(n)
                page = resp.get("nextPageToken")
                if not page:
                    break
        out.sort(key=lambda e: (e["start"], not e["allDay"]))
        return out

    def save(self, e):
        """Create (no eid) or update an event from the UI's form payload."""
        body = {"summary": e.get("title") or "(No title)"}
        for k in ("location", "description"):
            if k in e:
                body[k] = e[k] or ""
        if e["allDay"]:
            body["start"] = {"date": e["startDate"], "dateTime": None}
            body["end"] = {"date": e["endDate"], "dateTime": None}
        else:
            body["start"] = {"dateTime": e["start"], "date": None}
            body["end"] = {"dateTime": e["end"], "date": None}
        if "colorId" in e:
            body["colorId"] = e["colorId"]
        if e.get("addMeet"):
            body["conferenceData"] = {"createRequest": {
                "requestId": uuid.uuid4().hex,
                "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        events = self.service.events()
        if e.get("eid"):
            if e["calId"] != e["origCalId"]:
                events.move(calendarId=e["origCalId"], eventId=e["eid"],
                            destination=e["calId"]).execute()
            return events.patch(calendarId=e["calId"], eventId=e["eid"], body=body,
                                conferenceDataVersion=1).execute()
        return events.insert(calendarId=e["calId"], body=drop_none(body),
                             conferenceDataVersion=1).execute()

    def delete(self, cal_id, eid):
        self.service.events().delete(calendarId=cal_id, eventId=eid).execute()

    def _normalize(self, ev, cal):
        if ev.get("status") == "cancelled":
            return None
        me = next((a for a in ev.get("attendees", []) if a.get("self")), None)
        response = me.get("responseStatus", "accepted") if me else "accepted"
        if response == "declined":
            return None
        start, all_day = parse_time(ev["start"])
        end, _ = parse_time(ev["end"])
        meet = ev.get("hangoutLink")
        if not meet:
            for ep in ev.get("conferenceData", {}).get("entryPoints", []):
                if ep.get("entryPointType") == "video":
                    meet = ep.get("uri")
                    break
        return {
            "id": f'{cal["id"]}|{ev["id"]}',
            "eid": ev["id"],
            "calId": cal["id"],
            "canEdit": cal["writable"],
            "recurring": bool(ev.get("recurringEventId")),
            "colorId": ev.get("colorId"),
            "calendar": cal["name"],
            "title": ev.get("summary") or "(No title)",
            "start": start,
            "end": end,
            "allDay": all_day,
            "startDate": ev["start"].get("date"),
            "endDate": ev["end"].get("date"),
            "color": self.palette.get(ev.get("colorId")) or cal["color"],
            "location": ev.get("location"),
            "meet": meet,
            "link": ev.get("htmlLink"),
            "description": (ev.get("description") or "")[:4000],
            "response": response,
            "attendees": len(ev.get("attendees", [])),
        }


# ---------------------------------------------------------------- main window
class CalendarWindow(Gtk.ApplicationWindow):
    VIEWS = (("day", "Day"), ("week", "Week"), ("month", "Month"), ("agenda", "Agenda"))

    def __init__(self, gtk_app, ctrl):
        super().__init__(application=gtk_app, title="Calendar")
        self.ctrl = ctrl
        self.ready = False
        self.pending = {}
        self._syncing = False
        self.theme = {}
        self.set_default_size(1280, 820)
        self.set_icon_name("x-office-calendar")
        self.connect("delete-event", lambda *_: self.hide() or True)  # close → keep running in top bar

        # --- header bar
        hb = Gtk.HeaderBar(show_close_button=True)
        today = Gtk.Button(label="Today")
        today.set_tooltip_text("Jump to today (T)")
        today.connect("clicked", lambda *_: self.js("gcal.nav(0)"))
        hb.pack_start(today)
        nav = Gtk.Box()
        nav.get_style_context().add_class("linked")
        for icon, tip, d in (("go-previous-symbolic", "Previous (←)", -1),
                             ("go-next-symbolic", "Next (→)", 1)):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda _b, d=d: self.js(f"gcal.nav({d})"))
            nav.pack_start(b, False, False, 0)
        hb.pack_start(nav)

        self.title_lbl = Gtk.Label(label="Calendar")
        self.title_lbl.get_style_context().add_class("title")
        hb.set_custom_title(self.title_lbl)

        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh.set_tooltip_text("Refresh (R)")
        refresh.connect("clicked", lambda *_: ctrl.refresh())
        hb.pack_end(refresh)
        views = Gtk.Box()
        views.get_style_context().add_class("linked")
        self.view_btns, group = {}, None
        for key, label in self.VIEWS:
            rb = Gtk.RadioButton.new_with_label_from_widget(group, label)
            rb.set_mode(False)
            rb.set_tooltip_text(f"{label} view ({label[0]})")
            group = group or rb
            rb.connect("toggled", self._on_view_toggled, key)
            views.pack_start(rb, False, False, 0)
            self.view_btns[key] = rb
        hb.pack_end(views)
        self.set_titlebar(hb)

        # --- web view
        mgr = WebKit2.UserContentManager()
        mgr.connect("script-message-received::gcal", self._on_message)
        mgr.register_script_message_handler("gcal")
        self.web = WebKit2.WebView.new_with_user_content_manager(mgr)
        debug = bool(os.environ.get("GCAL_DEBUG"))
        self.web.get_settings().set_enable_developer_extras(debug)
        self.web.connect("context-menu", lambda *_: not debug)
        self.web.connect("decide-policy", self._on_policy)
        self.add(self.web)

        self._gs = Gio.Settings.new("org.gnome.desktop.interface")
        self._gs.connect("changed", lambda _s, k: k in ("color-scheme", "accent-color") and self.apply_theme())
        self.apply_theme()
        self.web.load_uri(GLib.filename_to_uri(UI_FILE))
        hb.show_all()
        self.web.show()

    # --- theme
    def apply_theme(self):
        dark, accent = False, ACCENTS["blue"]
        try:
            dark = self._gs.get_string("color-scheme") == "prefer-dark"
            if self._gs.props.settings_schema.has_key("accent-color"):
                accent = ACCENTS.get(self._gs.get_string("accent-color"), accent)
        except Exception:
            pass
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", dark)
        bg_hex, line_hex = ("#121214", "#29292e") if dark else ("#fbfbfc", "#ebebef")
        if not hasattr(self, "_css"):
            self._css = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), self._css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._css.load_from_data((
            f"headerbar, headerbar:backdrop {{ background: {bg_hex}; background-image: none;"
            f" border-bottom: 1px solid {line_hex}; box-shadow: none; }}"
            f" headerbar .title {{ font-weight: 700; }}").encode())
        bg = Gdk.RGBA()
        bg.parse(bg_hex)
        self.web.set_background_color(bg)
        rgb = ",".join(str(int(accent[i:i + 2], 16)) for i in (1, 3, 5))
        self.theme = {"dark": dark, "accent": accent, "accentRgb": rgb}
        self.push(theme=self.theme)

    # --- JS bridge
    def js(self, code):
        try:
            self.web.evaluate_javascript(code, -1, None, None, None, None, None)
        except (AttributeError, TypeError):
            self.web.run_javascript(code, None, None, None)

    def push(self, **data):
        if not self.ready:
            self.pending.update(data)
            return
        self.js("gcal.receive(%s)" % json.dumps(data, default=json_default))

    def _on_message(self, _mgr, res):
        try:
            raw = res.get_js_value().to_string()
        except AttributeError:
            raw = res.to_string()
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        kind = msg.get("type")
        if kind == "ready":
            self.ready = True
            payload = {**self.pending, **self.ctrl.full_state(), "theme": self.theme}
            self.pending = {}
            self.push(**payload)
        elif kind == "state":
            self._set_state(msg.get("title", ""), msg.get("view"))
        else:
            self.ctrl.handle(msg)

    def _set_state(self, title, view):
        self.title_lbl.set_text(title)
        self.set_title(f"{title} — Calendar")
        btn = self.view_btns.get(view)
        if btn and not btn.get_active():
            self._syncing = True
            btn.set_active(True)
            self._syncing = False

    def _on_view_toggled(self, btn, key):
        if btn.get_active() and not self._syncing:
            self.js(f"gcal.setView('{key}')")

    def _on_policy(self, _web, decision, dtype):
        if dtype in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION,
                     WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            uri = decision.get_navigation_action().get_request().get_uri()
            if not uri.startswith("file://"):
                decision.ignore()
                open_url(uri)
                return True
        return False


# ---------------------------------------------------------------- controller
class App:
    def __init__(self, gtk_app):
        self.gtk_app = gtk_app
        os.makedirs(CONFIG_DIR, exist_ok=True)
        self.settings = load_settings()
        self.client = CalendarClient()
        self.upcoming = []
        self.notified = set()
        self.status = "Starting…"
        self.state = "ok"
        self.busy = 0
        self.visible_range = None
        self.range_gen = 0

        self.ind = AppIndicator.Indicator.new(
            "gcal-tray", "x-office-calendar", AppIndicator.IndicatorCategory.APPLICATION_STATUS)
        self.ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.ind.set_title("Google Calendar")
        self.window = CalendarWindow(gtk_app, self)
        self.build_menu()

        self.refresh()
        GLib.timeout_add_seconds(30, self.tick)
        GLib.timeout_add_seconds(max(60, int(self.settings["refresh_minutes"] * 60)),
                                 lambda: self.refresh() or True)

    # --- state for the UI
    @property
    def hidden(self):
        return set(self.settings.get("hidden_calendars", []))

    def full_state(self):
        return {
            "settings": {"hour12": self.settings["hour12"],
                         "weekStart": self.settings["week_starts_on"],
                         "view": self.settings["default_view"]},
            "calendars": self.client.calendars,
            "palette": self.client.palette,
            "hidden": sorted(self.hidden),
            "upcoming": self.upcoming,
            "setup": not self.client.has_client_secret(),
            **self._status_payload(),
        }

    def _status_payload(self):
        return {"status": self.status, "state": self.state, "loading": self.busy > 0}

    # --- background work
    def run_bg(self, job, done):
        self.busy += 1
        self.window.push(**self._status_payload())

        def worker():
            try:
                res, err = job(), None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
            GLib.idle_add(finish, res, err)

        def finish(res, err):
            self.busy -= 1
            done(res, err)
            self.window.push(**self._status_payload())
            return False

        threading.Thread(target=worker, daemon=True).start()

    def _fail(self, err):
        print(f"sync error: {err!r}", file=sys.stderr)
        self.state = "error"
        msg = str(err).splitlines()[0] if str(err) else type(err).__name__
        self.status = f"Sync failed — {msg[:60]}"

    def refresh(self, *_):
        if not self.client.has_client_secret():
            self.state, self.status = "setup", "Setup needed"
            self.window.push(setup=True)
            self.update_tray()
            return
        if not self.client.service:
            self.status = "Waiting for Google sign-in in your browser…"
        vr = self.visible_range
        days = self.settings["days_ahead"]

        def job():
            with self.client.lock:
                if not self.client.service:
                    self.client.authenticate()
                self.client.load_meta()
                today = dt.datetime.combine(dt.date.today(), dt.time.min).astimezone()
                up = self.client.fetch(today, now_local() + dt.timedelta(days=days))
                vis = self.client.fetch(*vr) if vr else None
            return up, vis

        def done(res, err):
            if err:
                self._fail(err)
            else:
                up, vis = res
                self.upcoming = up
                self.state, self.status = "ok", f"Synced at {dt.datetime.now():%H:%M}"
                payload = {"calendars": self.client.calendars, "palette": self.client.palette,
                           "upcoming": up, "setup": False}
                if vis is not None and vr == self.visible_range:
                    payload.update(events=vis, range={"start": vr[0], "end": vr[1]})
                self.window.push(**payload)
            self.update_tray()

        self.run_bg(job, done)

    def request_range(self, start, end):
        rng = (parse_iso(start), parse_iso(end))
        self.visible_range = rng
        if not self.client.has_client_secret():
            return
        self.range_gen += 1
        gen = self.range_gen

        def job():
            with self.client.lock:
                self.client.ensure()
                return self.client.fetch(*rng)

        def done(res, err):
            if gen != self.range_gen:
                return  # superseded by a newer navigation
            if err:
                self._fail(err)
                self.window.push(rangeError=True)
            else:
                self.window.push(events=res, range={"start": rng[0], "end": rng[1]},
                                 calendars=self.client.calendars)

        self.run_bg(job, done)

    def handle(self, msg):
        kind = msg.get("type")
        if kind == "range":
            self.request_range(msg["start"], msg["end"])
        elif kind == "open":
            open_url(msg.get("url"))
        elif kind == "refresh":
            self.refresh()
        elif kind == "hidden":
            self.settings["hidden_calendars"] = list(msg.get("ids", []))
            save_settings(self.settings)
            self.update_tray()
        elif kind == "view":
            self.settings["default_view"] = msg.get("view", "week")
            save_settings(self.settings)
        elif kind == "save":
            self.save_event(msg["event"])
        elif kind == "delete":
            self.delete_event(msg["calId"], msg["eid"])
        elif kind == "openConfig":
            subprocess.Popen(["xdg-open", CONFIG_DIR])

    def save_event(self, ev):
        def job():
            with self.client.lock:
                self.client.ensure()
                return self.client.save(ev)

        def done(res, err):
            if err:
                print(f"save error: {err!r}", file=sys.stderr)
                self.window.push(saveResult={"ok": False, "error": api_error(err)})
            else:
                self.window.push(saveResult={"ok": True, "created": not ev.get("eid"),
                                             "id": f'{ev["calId"]}|{(res or {}).get("id", "")}'})
                self.refresh()

        self.run_bg(job, done)

    def delete_event(self, cal_id, eid):
        def job():
            with self.client.lock:
                self.client.ensure()
                self.client.delete(cal_id, eid)

        def done(_res, err):
            if err:
                self.window.push(deleteResult={"ok": False, "error": api_error(err)})
            self.refresh()

        self.run_bg(job, done)

    # --- tray
    def visible_upcoming(self):
        hidden, now = self.hidden, now_local()
        return [e for e in self.upcoming if e["calId"] not in hidden and e["end"] > now]

    def next_timed_event(self):
        return next((e for e in self.visible_upcoming() if not e["allDay"]), None)

    def tick(self):
        now = now_local()
        lead = self.settings["notify_minutes_before"]
        for e in self.visible_upcoming():
            if not lead or e["allDay"] or e["id"] in self.notified:
                continue
            until = e["start"] - now
            if dt.timedelta(0) <= until <= dt.timedelta(minutes=lead):
                self.notified.add(e["id"])
                body = f'{e["start"]:%H:%M}–{e["end"]:%H:%M}'
                if e["location"]:
                    body += f'\n{e["location"]}'
                subprocess.Popen(["notify-send", "-a", "Google Calendar", "-i", "x-office-calendar",
                                  f'{e["title"]} {humanize_delta(until)}', body])
        self.update_label()
        return True

    def update_tray(self):
        self.update_label()
        self.build_menu()

    def update_label(self):
        e = self.next_timed_event()
        if not e:
            self.ind.set_label(" No events" if self.client.service else f" {self.status}"[:40], "")
            return
        now = now_local()
        title, n = e["title"], self.settings["max_label_chars"]
        if len(title) > n:
            title = title[: n - 1] + "…"
        if e["start"] <= now:
            when = f"until {e['end']:%H:%M}"
        elif e["start"].date() == now.date() and e["start"] - now < dt.timedelta(hours=3):
            when = humanize_delta(e["start"] - now)
        elif e["start"].date() == now.date():
            when = f"{e['start']:%H:%M}"
        else:
            when = f"{e['start']:%a %H:%M}"
        self.ind.set_label(f" {title} · {when}", "")

    def _item(self, menu, label, cb=None, sensitive=True):
        it = Gtk.MenuItem(label="")
        it.get_child().set_markup(label)
        it.set_sensitive(sensitive)
        if cb:
            it.connect("activate", cb)
        menu.append(it)
        return it

    def show_window(self, *_):
        self.window.show()
        self.window.present()

    def build_menu(self):
        menu, esc = Gtk.Menu(), GLib.markup_escape_text
        self._item(menu, "<b>Open Calendar</b>", self.show_window)
        menu.append(Gtk.SeparatorMenuItem())
        today, current = dt.date.today(), None
        events = self.visible_upcoming()[:10]
        if not events:
            self._item(menu, f"<i>{esc(self.status if self.state != 'ok' else 'No upcoming events')}</i>",
                       sensitive=False)
        for e in events:
            d = max(e["start"].date(), today)
            if d != current:
                current = d
                hdr = ("Today" if d == today else "Tomorrow" if d == today + dt.timedelta(days=1)
                       else d.strftime("%A, %b %d"))
                self._item(menu, f"<small><b>{hdr.upper()}</b></small>", sensitive=False)
            when = "All day" if e["allDay"] else f'{e["start"]:%H:%M}'
            self._item(menu, f'<tt>{esc(when):<7}</tt> {esc(e["title"])}',
                       lambda _w, u=e["link"]: open_url(u))
        menu.append(Gtk.SeparatorMenuItem())
        self._item(menu, "Refresh", self.refresh)
        self._item(menu, "Sign out", self.sign_out)
        self._item(menu, "Quit", lambda *_: self.gtk_app.quit())
        menu.show_all()
        self.ind.set_menu(menu)
        self.menu = menu

    def sign_out(self, *_):
        try:
            os.remove(TOKEN_FILE)
        except FileNotFoundError:
            pass
        self.client = CalendarClient()
        self.upcoming = []
        self.window.push(events=[], upcoming=[], calendars=[],
                         range={"start": now_local(), "end": now_local()})
        self.refresh()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    GLib.log_set_handler("libayatana-appindicator", GLib.LogLevelFlags.LEVEL_WARNING,
                         lambda *a: None)
    hidden = "--hidden" in sys.argv  # autostart: top bar only

    app = Gtk.Application(application_id="io.github.gcaltray")
    state = {}

    def on_activate(a):
        if "ctrl" not in state:
            a.hold()
            state["ctrl"] = App(a)
            if hidden:
                return
        state["ctrl"].show_window()

    app.connect("activate", on_activate)
    app.run([sys.argv[0]])


if __name__ == "__main__":
    main()
