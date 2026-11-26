# gcal-tray

A fast, animated Google Calendar desktop app for Linux (Ubuntu / GNOME), plus a top-bar indicator
that shows your next event and reminds you before it starts.

---

## Features

### Calendar window
- **Four views:** Day, Week, Month and Agenda (timeline). Switch with the buttons in the title bar or the `D` `W` `M` `A` keys.
- **Google's event colors**, toned so they read well in both light and dark mode.
- **Live "now" line:** a glowing red line marks the current time, and hours that have already passed today are lightly shaded.
- **Overlapping events** cascade like in Google Calendar instead of being squeezed into thin slivers.
- **Status at a glance:** past events fade, the event happening now glows, and events you replied "maybe" to are striped.
- **Event details popup:** click any event to see its time, a countdown, location (click to open Google Maps), guests, calendar and description. It also has **Join call** for Google Meet events, **Open in Google**, **Edit** and **Delete**.
- **Mini month calendar** in the sidebar with colored dots for days that have events. Click a day to jump to it.
- **Up next** list in the sidebar showing your next 4 events with countdowns and a one-click "join call" button.
- **Calendar toggles:** show or hide each of your calendars. Your choice is remembered.
- **Live "sky" card:** the sidebar header shows a big clock and a greeting. Its background follows the time of day: dawn, daytime blue, sunset, or night with a moon and stars. A ring fills up as your next event approaches, or shows progress during an event that's happening now.
- **Animations:** weeks slide in from the side, events appear one after another, buttons and popups have a springy feel, and new events pop in with a glow. All motion turns off automatically if your system's "reduce animations" setting is on.
- **Follows your system theme:** light or dark mode and GNOME's accent color, updating as you change them.

### Creating and editing events
- **New event button** (or the `C` key) opens a full form with:
  - title, start and end date and time (the end-time menu shows the length, e.g. "16:30 (1.5 hrs)")
  - an all-day switch
  - which calendar the event goes in
  - an event color from Google's palette
  - a switch to add a Google Meet video call
  - location and description
- **Click or drag on the grid** in Day or Week view to create an event at that time. A click makes a 1-hour event; drag to choose the length.
- **Click the all-day row** to create an all-day event. In Month view, hover over a day and click **+**.
- **Edit:** click an event, then the pencil (or press `E`).
- **Delete:** click an event, then the trash can, then click again to confirm.
- For repeating events, edits and deletes apply only to the occurrence you clicked.

### Quick add (natural language)
Press `/` or `Ctrl+K`, or click **Quick add…**, and type an event the way you'd say it.
As you type, the recognised parts are highlighted in color and a live preview shows exactly what will be created.

> **Not AI.** Quick add is a set of rules (pattern matching) that runs entirely inside the app.
> There's no AI model, no API key, and nothing you type is sent anywhere except the finished event, which goes to Google Calendar.

| You type | You get |
| --- | --- |
| `Lunch with Sam tomorrow at 1pm @ Blue Bottle` | "Lunch with Sam", tomorrow 13:00–14:00, location Blue Bottle |
| `Dentist Dec 3 at 4:30pm for 45m` | "Dentist", Dec 3, 16:30–17:15 |
| `Team sync friday 10-11am on meet` | "Team sync", this Friday 10:00–11:00, with a Google Meet link |
| `Mom's birthday Jan 12` | "Mom's birthday", an all-day event on Jan 12 (a date with no time means all day) |
| `Gym tonight for 90 min` | "Gym", today 20:00–21:30 |
| `Deep work next monday 9am-12pm /work` | "Deep work", Monday 09:00–12:00, in your "Work" calendar |
| `Call mom in 2 days at 18:30` | "Call mom", the day after tomorrow at 18:30 |

What it understands:
- **Days:** `today`, `tonight`, `tomorrow`, `day after tomorrow`, weekday names (`friday`, `next mon`), `in 3 days`, `in 2 weeks`, `next week`.
- **Dates:** `Dec 3`, `3rd December`, `12/10` (month/day), `2026-12-10`.
- **Times:** `3pm`, `3:30pm`, `15:00`, `noon`, `midnight`, `at 3` (1–7 is assumed to be pm), `morning`, `afternoon`, `evening`.
- **Ranges:** `10-11am`, `9am-12pm`, `from 2pm to 4pm`, `11 to 1pm`.
- **Length:** `for 30m`, `for 45 min`, `for 1.5h`, `for 2 hours`. The default is 1 hour.
- **Location:** `@ anything`, or `at` / `in` followed by a capitalised name (`at Starbucks`, `in Gangnam`).
- **Video call:** `meet`, `on meet`, `video call`.
- **Calendar:** `/name` or `#name` (matches the start of a calendar's name, e.g. `/work`).
- **All day:** `all day`.

Press **Enter** to create the event, **Tab** to open it in the full form, or **Esc** to cancel.

### Top bar and notifications
- The GNOME top bar shows your next event and when it starts, e.g. `Standup · in 12m` or `until 15:00` while it's happening.
- Click the top-bar icon for a quick list of upcoming events, **Open Calendar**, **Refresh**, **Sign out** and **Quit**.
- A desktop notification appears 10 minutes before each event (configurable).
- The app starts automatically when you log in. Closing the window keeps it running in the top bar.

---

## Requirements
- Ubuntu (or another GNOME desktop) with the **AppIndicator** extension enabled. It's on by default in Ubuntu.
- System Python 3 with GTK 3 and **WebKit2GTK 4.1**. Both are preinstalled on Ubuntu.
- `gir1.2-ayatanaappindicator3-0.1`. The installer adds it if it's missing (this needs sudo).

## Setup

### 1. Create your Google API credentials (one time, ~3 minutes)
Google requires every app that reads your calendar to have its own OAuth client. Your credentials stay on your machine.

1. Go to <https://console.cloud.google.com/> and create a project (any name).
2. **APIs & Services → Library**: search for **Google Calendar API** and click **Enable**.
3. **APIs & Services → OAuth consent screen** (may be called **Google Auth Platform**): click **Get started**.
   - App name: anything. Support email: yours. Audience: **External**.
   - Then go to **Audience → Test users → Add users** and add your own Google account.
4. **Clients** (or **Credentials → Create credentials → OAuth client ID**): choose application type **Desktop app**, then click **Download JSON**.
5. Move the file into place:
   ```bash
   mkdir -p ~/.config/gcal-tray
   mv ~/Downloads/client_secret_*.json ~/.config/gcal-tray/credentials.json
   ```

### 2. Install
```bash
cd gcal-tray
./install.sh
```
This creates a local Python environment (`.venv/`), installs the Google API libraries, adds a
**Google Calendar** launcher to your app grid, and sets the app to start on login.

### 3. Run
Press Super, type **Google Calendar** and open it. You can also run it from a terminal:
```bash
setsid .venv/bin/python gcal_tray.py &
```
The first time, your browser opens a Google sign-in page. Because this is your own private app, Google shows
**"Google hasn't verified this app"**. Click **Continue**, then allow access to view and edit your calendar events.

---

## Keyboard shortcuts
| Key | Action |
| --- | --- |
| `/`, `Q` or `Ctrl+K` | Quick add |
| `C` | New event (full form) |
| `D` `W` `M` `A` | Day, Week, Month, Agenda view |
| `T` | Jump to today |
| `←` `→` (or `J` `K`) | Previous / next period |
| `E` | Edit the selected event |
| `R` | Refresh from Google |
| `Esc` | Close a popup or form |
| `Enter` / `Ctrl+Enter` | Save (in the form) |

## Settings
Edit `~/.config/gcal-tray/settings.json`, then restart the app (top-bar icon → **Quit**, then launch it again).

| Setting | Default | Meaning |
| --- | --- | --- |
| `days_ahead` | `7` | How far ahead the top bar, "Up next" and notifications look |
| `refresh_minutes` | `5` | How often to sync with Google |
| `notify_minutes_before` | `10` | Reminder lead time; `0` turns notifications off |
| `max_label_chars` | `28` | Maximum title length shown in the top bar |
| `hour12` | `false` | `true` for 2:30pm, `false` for 14:30 |
| `week_starts_on` | `0` | `0` = Sunday, `1` = Monday |
| `default_view` | `"week"` | `day`, `week`, `month` or `agenda` (remembers your last choice) |
| `hidden_calendars` | `[]` | Managed by the calendar checkboxes in the sidebar |

## Where things live
| Path | What |
| --- | --- |
| `gcal_tray.py` | The app: Google API, top-bar indicator, notifications, and the window that hosts the UI |
| `ui/index.html` | The whole calendar interface (HTML/CSS/JS, rendered by WebKit) |
| `install.sh` | Installer |
| `~/.config/gcal-tray/credentials.json` | Your Google OAuth client. **Private, never commit it.** |
| `~/.config/gcal-tray/token.json` | Your sign-in token. **Private, never commit it.** |
| `~/.config/gcal-tray/settings.json` | Your settings |
| `~/.config/gcal-tray/log.txt` | Log file (when started via the launcher command above) |

## Troubleshooting
- **No icon in the top bar:** make sure the "Ubuntu AppIndicators" extension is enabled (`gnome-extensions list --enabled`).
- **The window shows "Connect Google Calendar":** `~/.config/gcal-tray/credentials.json` is missing. See Setup step 1.
- **"Access blocked" on sign-in:** add your Google account as a test user on the OAuth consent screen.
- **Sync errors or wrong account:** use **Sign out** in the top-bar menu, then sign in again.
- **Debugging the UI:** start with `GCAL_DEBUG=1 .venv/bin/python gcal_tray.py` and right-click → *Inspect Element*.

## Uninstall
```bash
rm -rf ~/.config/gcal-tray ~/.config/autostart/gcal-tray.desktop ~/.local/share/applications/gcal-tray.desktop
```
Then delete the project folder. You can also revoke access at <https://myaccount.google.com/permissions>.
