"""
Kaffee & Code – eigene Discord-Aktivität mit Fenster.

Start: Doppelklick auf start.bat (die Discord-App muss laufen).
Alles wird im Fenster eingestellt und in config.json gespeichert.

Priorität, welcher Status gezeigt wird:
  Angeheftet > AFK > Programm-Erkennung > Zeitplan > ausgewähltes Profil
"""

import asyncio
import base64
import copy
import ctypes
import json
import math
import os
import queue
import random
import sys
import threading
import time
import traceback
import urllib.request
import uuid
import webbrowser
import tkinter as tk
from datetime import datetime
from pathlib import Path
import tkinter.font as tkfont
from tkinter import filedialog, ttk
from tkinter import messagebox as native_messagebox

_psutil = False   # wird erst beim ersten Gebrauch geladen (schnellerer Start)


def get_psutil():
    global _psutil
    if _psutil is False:
        try:
            import psutil as module
        except ImportError:
            module = None
        _psutil = module
    return _psutil


def psutil_installed() -> bool:
    from importlib.util import find_spec
    return find_spec("psutil") is not None

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
ERROR_LOG = APP_DIR / "fehler.log"
IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:
    STARTUP_FILE = (Path(os.environ.get("APPDATA", str(APP_DIR)))
                    / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "KaffeeCode-Presence.cmd")
else:   # Linux: Autostart-Eintrag nach freedesktop-Standard (GNOME, KDE, XFCE, …)
    STARTUP_FILE = (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
                    / "autostart" / "kaffee-code.desktop")
START_SCRIPT = "start.bat" if IS_WINDOWS else "start.sh"
MIN_INTERVAL = 15          # Discord erlaubt höchstens ein Update alle 15 Sekunden
MAX_INTERVAL = 24 * 3600
CONTEXT_CHECK = 5          # alle 5 s prüfen: AFK, Programme, Zeitplan
USER_AGENT = "KaffeeCodePresence/1.0"

TYPE_OPTIONS = {0: "Spielt", 2: "Hört", 3: "Schaut", 5: "Tritt an in"}
TIMER_OPTIONS = {"off": "Kein Timer", "start": "Seit Programmstart",
                 "status": "Seit Statuswechsel", "countdown": "Countdown bis zum Wechsel"}
ORDER_OPTIONS = {"sequential": "Der Reihe nach", "random": "Zufällig"}
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
DAY_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
AFK_HIDE_KEY = "__hide__"
AFK_HIDE_LABEL = "Aktivität ausblenden"
FOCUS_KEY = "__fokus__"                 # interner „Profilname“ für den Fokus-Timer
FOCUS_MINUTES = (25, 50)
PAUSE_MINUTES = (15, 30, 60)

TEXT_FIELDS = [
    # (Schlüssel, Beschriftung, Hinweis)
    ("details", "Obere Zeile", "z. B. Am Entwickeln"),
    ("state", "Untere Zeile", "z. B. Gleich zurück"),
    ("large_image", "Großes Bild", "URL oder Asset-Name"),
    ("large_text", "Text großes Bild", "beim Drüberfahren"),
    ("small_image", "Kleines Bild", "rund, unten rechts"),
    ("small_text", "Text kleines Bild", "beim Drüberfahren"),
]

TEMPLATES = [
    ("💻 Am Coden", {"details": "Am Coden", "state": "seit {uhrzeit}"}),
    ("☕ Kaffee-Pause", {"details": "Kaffee-Pause", "state": "Gleich zurück ☕"}),
    ("📚 Am Lernen", {"details": "Am Lernen", "state": "Bitte nicht stören"}),
    ("🎮 Zocken", {"details": "Am Zocken", "state": "Lust mitzuspielen?"}),
    ("🎧 Musik", {"details": "Musik hören", "state": "Kopfhörer auf 🎧"}),
    ("🗓 Meeting", {"details": "Im Meeting", "state": "Antworte später"}),
    ("🍕 Essen", {"details": "Beim Essen", "state": "Bin gleich wieder da"}),
    ("💤 Schlafen", {"details": "Schläft", "state": "Bis morgen 💤"}),
    ("📅 Wochentag", {"details": "{wochentag}, {datum}", "state": "Schönen Tag!"}),
    ("🧑‍💻 Erkanntes Programm", {"details": "Arbeitet in {programm}", "state": "Profil: {profil}"}),
]

DEFAULT_STATUS = {
    "details": "", "state": "", "large_image": "", "large_text": "",
    "small_image": "", "small_text": "", "buttons": [],
}
DEFAULT_CONFIG = {
    "client_id": "", "interval_seconds": 60, "activity_type": 0,
    "timer_mode": "start", "order": "sequential",
    "active_profile": "Standard",
    "profiles": {"Standard": [dict(DEFAULT_STATUS, details="Am Entwickeln")]},
    "afk": {"enabled": False, "minutes": 10, "action": AFK_HIDE_KEY},
    "app_rules": [],
    "schedule": [],
    "minimize_to_tray": True,
    "autosave": True,
    "auto_connect": True,
    "notifications": True,
    "focus_details": "Im Fokus 🎯",
    "focus_state": "Bitte nicht stören",
}


# ---------------------------------------------------------------- kleine Helfer

def key_for(options: dict, label: str):
    return next((k for k, v in options.items() if v == label), next(iter(options)))


def fill(text: str, extra: dict | None = None) -> str:
    """Platzhalter ersetzen: {uhrzeit} {datum} {wochentag} sowie {programm} {profil} aus extra."""
    now = datetime.now()
    text = (text.replace("{uhrzeit}", now.strftime("%H:%M"))
                .replace("{datum}", now.strftime("%d.%m.%Y"))
                .replace("{wochentag}", WOCHENTAGE[now.weekday()]))
    for key, value in (extra or {}).items():
        text = text.replace("{" + key + "}", value)
    return text


def program_label(process: str) -> str:
    """'Code.exe' -> 'Code' – lesbarer Name für {programm}."""
    return Path(process).stem if process.lower().endswith(".exe") else process


def fmt_duration(seconds: int) -> str:
    h, rest = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_hhmm(text: str) -> int:
    """'08:30' -> Minuten seit Mitternacht. Wirft ValueError bei falschem Format."""
    h, m = text.strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(text)
    return h * 60 + m


def schedule_matches(rule: dict, now: datetime) -> bool:
    start, end = parse_hhmm(rule["from"]), parse_hhmm(rule["to"])
    t, day = now.hour * 60 + now.minute, now.weekday()
    if start == end:                       # ganzer Tag
        return day in rule["days"]
    if start < end:
        return day in rule["days"] and start <= t < end
    # über Mitternacht, z. B. 22:00–02:00
    return (day in rule["days"] and t >= start) or ((day - 1) % 7 in rule["days"] and t < end)


def http_get(url: str, timeout: float = 8) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_app_info(client_id: str) -> tuple[str, dict]:
    """Name der Discord-App und ihre hochgeladenen Bilder (öffentliche Daten)."""
    info = json.loads(http_get(f"https://discord.com/api/v10/applications/{client_id}/rpc"))
    try:
        assets = json.loads(http_get(f"https://discord.com/api/v10/oauth2/applications/{client_id}/assets"))
    except Exception:
        assets = []
    urls = {a["name"]: f"https://cdn.discordapp.com/app-assets/{client_id}/{a['id']}.png" for a in assets}
    return info.get("name", ""), urls


ICON_PNG = APP_DIR / "icon.png"
ICON_ICO = APP_DIR / "icon.ico"


def draw_icon(size: int = 256):
    """Zeichnet das App-Icon (Kaffeetasse mit </>) – dasselbe Motiv wie icon.svg. Braucht Pillow."""
    from PIL import Image, ImageDraw

    s = 1024                                    # groß zeichnen, dann verkleinern = glatte Kanten
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Hintergrund: abgerundetes Quadrat mit Verlauf (Discord-Blau)
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    top, bottom = (88, 101, 242), (60, 69, 165)
    for y in range(s):
        t = y / (s - 1)
        gd.line([(0, y), (s, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=220, fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    white, blue = (255, 255, 255, 255), (88, 101, 242, 255)

    def stroke(points, color, width):           # Linie mit runden Enden
        d.line(points, fill=color, width=width, joint="curve")
        r = width // 2
        for x, y in (points[0], points[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    for x in (340, 465, 590):                    # Dampf
        d.arc((x - 40, 170, x + 40, 290), start=90, end=270, fill=white, width=36)
        d.arc((x - 40, 270, x + 40, 370), start=270, end=90, fill=white, width=36)
    d.ellipse((620, 480, 860, 720), outline=white, width=60)          # Henkel
    d.rounded_rectangle((230, 400, 700, 820), radius=90, fill=white)   # Tasse
    d.rectangle((230, 400, 700, 520), fill=white)                       # gerader Rand oben
    d.rounded_rectangle((170, 840, 760, 900), radius=30, fill=white)   # Untertasse
    stroke([(380, 540), (320, 610), (380, 680)], blue, 44)              # <
    stroke([(500, 520), (430, 700)], blue, 44)                          # /
    stroke([(550, 540), (610, 610), (550, 680)], blue, 44)              # >

    return img.resize((size, size), Image.LANCZOS)


def ensure_icon_files() -> bool:
    """Legt icon.png und icon.ico beim ersten Start an. False, wenn Pillow fehlt."""
    if ICON_PNG.exists() and ICON_ICO.exists():
        return True
    try:
        img = draw_icon(256)
        img.save(ICON_PNG)
        img.save(ICON_ICO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return True
    except Exception:
        log_exception(*sys.exc_info(), "Icon erzeugen")    # nicht mehr still verschlucken
        return False


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    """Sekunden seit der letzten Maus- oder Tastatureingabe.
    Windows: eingebaut. Linux: braucht das kleine Programm „xprintidle“ (nur X11, nicht Wayland)."""
    if not IS_WINDOWS:
        import shutil
        import subprocess
        if not shutil.which("xprintidle"):
            return 0.0
        try:
            out = subprocess.run(["xprintidle"], capture_output=True, text=True, timeout=2).stdout
            return int(out.strip()) / 1000
        except (OSError, ValueError, subprocess.SubprocessError):
            return 0.0
    try:
        info = _LastInput()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000
    except Exception:
        return 0.0


def running_process_names() -> set[str] | None:
    psutil = get_psutil()
    if psutil is None:
        return None
    names = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = proc.info.get("name")
        except Exception:
            continue
        if name:
            names.add(name.lower())
    return names


def resolve_context(cfg: dict, idle: float, procs: set[str] | None) -> tuple[str | None, str]:
    """Welches Profil gerade dran ist. None = Aktivität ausblenden."""
    profiles = cfg["profiles"]
    afk = cfg["afk"]
    if afk["enabled"] and idle >= afk["minutes"] * 60:
        if afk["action"] == AFK_HIDE_KEY:
            return None, "AFK"
        if afk["action"] in profiles:
            return afk["action"], "AFK"
    if procs:
        for rule in cfg["app_rules"]:
            if rule["process"].lower() in procs and rule["profile"] in profiles:
                return rule["profile"], f"{rule['process']} läuft"
    now = datetime.now()
    for rule in cfg["schedule"]:
        try:
            if rule["profile"] in profiles and schedule_matches(rule, now):
                return rule["profile"], "Zeitplan"
        except ValueError:
            continue
    active = cfg["active_profile"] if cfg["active_profile"] in profiles else next(iter(profiles))
    return active, "manuell"


# ---------------------------------------------------------------- Konfiguration

def normalize_status(raw: dict) -> dict:
    status = {**DEFAULT_STATUS}
    for key in DEFAULT_STATUS:
        if key != "buttons" and raw.get(key) is not None:
            status[key] = str(raw[key])
    status["buttons"] = [{"label": str(b.get("label", "")), "url": str(b.get("url", ""))}
                         for b in raw.get("buttons") or [] if isinstance(b, dict)][:2]
    return status


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return copy.deepcopy(DEFAULT_CONFIG)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"config.json ist fehlerhaft (Zeile {e.lineno}): {e.msg}") from e

    # ältere config.json übernehmen
    if "timer_mode" not in raw:
        raw["timer_mode"] = "start" if raw.get("show_timer", True) else "off"
    raw.pop("show_timer", None)
    raw.pop("dark_mode", None)          # es gibt nur noch den dunklen Modus
    if "profiles" not in raw:
        raw["profiles"] = {"Standard": raw.pop("statuses", None) or []}
        raw.setdefault("active_profile", "Standard")
    raw.pop("statuses", None)

    cfg = {**copy.deepcopy(DEFAULT_CONFIG), **raw}
    cfg["client_id"] = str(cfg["client_id"]).strip()
    cfg["afk"] = {**DEFAULT_CONFIG["afk"], **(raw.get("afk") or {})}

    profiles = {}
    for name, statuses in (cfg["profiles"] or {}).items():
        if isinstance(statuses, list):
            profiles[str(name)] = [normalize_status(s) for s in statuses if isinstance(s, dict)] \
                or [dict(DEFAULT_STATUS, details="Neuer Status")]
    cfg["profiles"] = profiles or copy.deepcopy(DEFAULT_CONFIG["profiles"])
    if cfg["active_profile"] not in cfg["profiles"]:
        cfg["active_profile"] = next(iter(cfg["profiles"]))

    cfg["app_rules"] = [{"process": str(r["process"]), "profile": str(r["profile"])}
                        for r in cfg["app_rules"] or [] if isinstance(r, dict) and "process" in r and "profile" in r]
    cfg["schedule"] = [{"days": [int(d) for d in r.get("days", []) if 0 <= int(d) <= 6],
                        "from": str(r.get("from", "00:00")), "to": str(r.get("to", "00:00")),
                        "profile": str(r["profile"])}
                       for r in cfg["schedule"] or [] if isinstance(r, dict) and "profile" in r]
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def validate(cfg: dict) -> list[str]:
    errors = []
    if not cfg["client_id"].isdigit():
        errors.append("Application ID fehlt oder ist falsch (nur Ziffern, aus dem Discord Developer Portal).")
    iv = cfg["interval_seconds"]
    if not isinstance(iv, int) or not MIN_INTERVAL <= iv <= MAX_INTERVAL:
        errors.append(f"Wechselzeit muss zwischen {MIN_INTERVAL} und {MAX_INTERVAL} Sekunden liegen "
                      "(300 = 5 Minuten).")
    for pname, statuses in cfg["profiles"].items():
        if not statuses:
            errors.append(f"Profil „{pname}“ hat keinen Status.")
        for n, s in enumerate(statuses, 1):
            where = f"„{pname}“ Status {n}"
            if not s["details"] and not s["state"]:
                errors.append(f"{where}: Fülle mindestens eine Zeile aus.")
            for key, name in (("details", "Obere Zeile"), ("state", "Untere Zeile"),
                              ("large_text", "Text großes Bild"), ("small_text", "Text kleines Bild")):
                value = s.get(key, "")
                if len(value) == 1:
                    errors.append(f"{where}: {name} braucht mindestens 2 Zeichen.")
                if len(value) > 128:
                    errors.append(f"{where}: {name} darf höchstens 128 Zeichen haben.")
            for b in s["buttons"]:
                if not b["label"] or not b["url"]:
                    errors.append(f"{where}: Ein Button braucht Text und Link.")
                elif not b["url"].startswith(("https://", "http://")):
                    errors.append(f"{where}: Button-Link muss mit https:// beginnen.")
                elif len(b["label"]) > 32:
                    errors.append(f"{where}: Button-Text darf höchstens 32 Zeichen haben.")
    afk = cfg["afk"]
    if afk["enabled"] and (not isinstance(afk["minutes"], int) or not 1 <= afk["minutes"] <= 1440):
        errors.append("AFK-Zeit muss zwischen 1 und 1440 Minuten liegen.")
    for rule in cfg["schedule"]:
        for key in ("from", "to"):
            try:
                parse_hhmm(rule[key])
            except ValueError:
                errors.append(f"Zeitplan: Uhrzeit „{rule[key]}“ ist ungültig (Format 08:30).")
    for key, name in (("focus_details", "Obere Zeile"), ("focus_state", "Untere Zeile")):
        if not 2 <= len(cfg.get(key, "")) <= 128:
            errors.append(f"Fokus-Timer: {name} braucht 2 bis 128 Zeichen.")
    return errors


def build_activity(status: dict, cfg: dict, timestamps: dict | None, extra: dict | None = None) -> dict:
    activity: dict = {"type": cfg["activity_type"]}
    for key in ("details", "state"):
        text = fill(status.get(key, ""), extra).strip()
        if len(text) >= 2:               # Discord lehnt 1 Zeichen ab (z. B. leeres {programm})
            activity[key] = text[:128]
    assets = {}
    for key in ("large_image", "large_text", "small_image", "small_text"):
        if status.get(key):
            assets[key] = fill(status[key], extra)[:128] if key.endswith("_text") else status[key]
    if assets:
        activity["assets"] = assets
    if timestamps:
        activity["timestamps"] = timestamps
    if status["buttons"]:
        activity["buttons"] = status["buttons"][:2]
    return activity


# ---------------------------------------------------------------- Autostart

def gui_python() -> Path:
    """Python ohne Konsolenfenster (Windows: pythonw.exe), sonst das laufende Python."""
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if IS_WINDOWS and pyw.exists() else exe


def desktop_entry(extra_args: str = "") -> str:
    """Linux-Starter (.desktop-Datei) für Autostart und Anwendungsmenü."""
    return ("[Desktop Entry]\nType=Application\nName=Kaffee & Code\nComment=Discord-Aktivität\n"
            f'Exec="{gui_python()}" "{Path(__file__).resolve()}"{extra_args}\n'
            f"Path={APP_DIR}\nIcon={ICON_PNG if ICON_PNG.exists() else 'applications-games'}\n"
            "Terminal=false\nCategories=Utility;\n")


def set_autostart(enabled: bool) -> None:
    if not enabled:
        STARTUP_FILE.unlink(missing_ok=True)
        return
    STARTUP_FILE.parent.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:
        STARTUP_FILE.write_text(
            f'@echo off\r\nstart "" "{gui_python()}" "{Path(__file__).resolve()}" --autostart\r\n',
            encoding="utf-8")
    else:
        STARTUP_FILE.write_text(desktop_entry(" --autostart"), encoding="utf-8")


# ---------------------------------------------------------------- Discord-Verbindung

class PresenceWorker(threading.Thread):
    """Hält die Verbindung zu Discord im Hintergrund und wechselt die Status."""

    def __init__(self, get_config, messages: queue.Queue, pinned: tuple | None):
        super().__init__(daemon=True)
        self.get_config = get_config
        self.messages = messages
        self.pinned = pinned                       # (Profil, Index) – vom Fenster aus änderbar
        self.session: dict | None = None           # {"kind": "focus"|"pause", "until": Zeitstempel}
        self.stop_event = threading.Event()
        self.refresh_event = threading.Event()     # aktuellen Status neu senden
        self.skip_event = threading.Event()        # sofort zum nächsten Status

    def log(self, text: str) -> None:
        self.messages.put(("log", text))

    def notify(self, text: str) -> None:
        self.messages.put(("notify", text))

    def run(self) -> None:
        try:
            self._presence_loop()
        except Exception:
            log_exception(*sys.exc_info(), "Discord-Verbindung")
            self.log("❌ Unerwarteter Fehler – Details in fehler.log")
        finally:
            self.messages.put(("stopped", None))

    @staticmethod
    def _next(shown: int | None, n: int, order: str) -> int:
        if order == "random":
            choices = [i for i in range(n) if i != shown] or [0]
            return random.choice(choices)
        return 0 if shown is None else (shown + 1) % n

    @staticmethod
    def _current_profile(cfg: dict) -> tuple[str | None, str]:
        # Achtung: nicht „_context“ nennen – das benutzt threading.Thread ab Python 3.14 selbst
        procs = running_process_names() if cfg["app_rules"] else None
        return resolve_context(cfg, idle_seconds(), procs)

    def _send(self, rpc, activity: dict) -> None:
        payload = {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": activity},
                   "nonce": str(uuid.uuid4())}
        rpc.send_data(1, payload)
        rpc.loop.run_until_complete(rpc.read_output())

    def _presence_loop(self) -> None:
        from pypresence import Presence
        import pypresence.exceptions as px

        not_found = tuple(getattr(px, n) for n in ("DiscordNotFound", "InvalidPipe") if hasattr(px, n)) \
            + (ConnectionError, FileNotFoundError)
        invalid_id = getattr(px, "InvalidID", ValueError)
        lost = (getattr(px, "PipeClosed", ConnectionError), ConnectionError, BrokenPipeError, OSError)

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        rpc = None
        program_start = int(time.time())
        shown: tuple | None = None        # (Profil, Index)
        shown_since = program_start
        hidden = False
        advance = True
        connection_lost = False

        while not self.stop_event.is_set():
            cfg = self.get_config()
            profiles = cfg["profiles"]

            if rpc is None:
                try:
                    rpc = Presence(cfg["client_id"], loop=loop)
                    rpc.connect()
                    hidden = False
                    self.log("✅ Mit Discord verbunden")
                    if connection_lost:
                        connection_lost = False
                        self.notify("Wieder mit Discord verbunden ✅")
                except not_found:
                    rpc = None
                    self.log("⏳ Discord-App nicht gefunden – neuer Versuch in 15 s")
                    self.stop_event.wait(15)
                    continue
                except invalid_id:
                    self.log("❌ Die Application ID ist ungültig")
                    return

            ctx_profile, reason = self._current_profile(cfg)
            program = program_label(reason[:-len(" läuft")]) if reason.endswith(" läuft") else ""

            session = self.session
            if session and time.time() >= session["until"]:
                if self.session is session:
                    self.session = None
                self.messages.put(("session_end", session["kind"]))
                session = None

            pin = self.pinned
            if session and session["kind"] == "pause":
                profile, idx, reason = None, None, "Pause"
            elif session:
                profile, idx, reason = FOCUS_KEY, 0, "Fokus"
            elif pin and pin[0] in profiles and pin[1] < len(profiles[pin[0]]):
                profile, idx, reason = pin[0], pin[1], "angeheftet"
            elif ctx_profile is None:
                profile, idx = None, None
            else:
                profile, n = ctx_profile, len(profiles[ctx_profile])
                if shown is None or shown[0] != profile or shown[1] >= n:
                    idx = self._next(None, n, cfg["order"])
                elif advance:
                    idx = self._next(shown[1], n, cfg["order"])
                else:
                    idx = shown[1]

            try:
                if profile is None:
                    if not hidden:
                        rpc.clear()
                        hidden, shown = True, None
                        self.messages.put(("showing", None))
                        if reason == "Pause":
                            until = datetime.fromtimestamp(session["until"]).strftime("%H:%M")
                            self.log(f"⏸ Pause – unsichtbar bis {until}")
                        else:
                            self.log("💤 AFK – Aktivität ausgeblendet")
                else:
                    hidden = False
                    key = (profile, idx)
                    if key != shown:
                        shown_since = int(time.time())
                    if profile == FOCUS_KEY:
                        # Fokus: eigener Text, Logo vom aktuellen Profil, Countdown bis zum Ende
                        base = profiles.get(ctx_profile) or next(iter(profiles.values()))
                        status = dict(DEFAULT_STATUS, details=cfg["focus_details"], state=cfg["focus_state"],
                                      large_image=base[0]["large_image"], large_text=base[0]["large_text"])
                        timestamps = {"end": int(session["until"])}
                        label = f"Fokus bis {datetime.fromtimestamp(session['until']).strftime('%H:%M')}"
                    else:
                        statuses = profiles[profile]
                        rotating = pin is None and len(statuses) > 1
                        mode = cfg["timer_mode"]
                        if mode == "start":
                            timestamps = {"start": program_start}
                        elif mode == "status" or (mode == "countdown" and not rotating):
                            timestamps = {"start": shown_since}
                        elif mode == "countdown":
                            timestamps = {"end": int(time.time()) + cfg["interval_seconds"]}
                        else:
                            timestamps = None
                        status = statuses[idx]
                        label = f"Profil „{profile}“ ({reason})"
                    extra = {"programm": program, "profil": ctx_profile or ""}
                    try:
                        self._send(rpc, build_activity(status, cfg, timestamps, extra))
                        icon = "🎯" if profile == FOCUS_KEY else "🟢"
                        self.log(f"{icon} {fill(status['details'] or status['state'], extra)}  ·  {label}")
                    except lost:
                        raise
                    except Exception as e:  # z. B. Discord lehnt ein Feld ab
                        self.log(f"⚠️ Discord hat „{profile}“ Status {idx + 1} abgelehnt: {e}")
                    shown = key
                    self.messages.put(("showing", key))
            except lost:
                self.log("⚠️ Verbindung verloren – verbinde neu …")
                if not connection_lost:
                    connection_lost = True
                    self.notify("Verbindung zu Discord verloren – ich verbinde automatisch neu.")
                rpc, hidden = None, False
                self.stop_event.wait(5)
                continue

            # warten: bis zum nächsten Wechsel, oder bis sich etwas ändert
            last_update = time.time()
            self.refresh_event.clear()
            self.skip_event.clear()
            advance = True
            # Während Fokus/Pause nicht rotieren, sondern bis zu deren Ende warten
            deadline = session["until"] if session else last_update + cfg["interval_seconds"]
            next_check = last_update + CONTEXT_CHECK
            ctx_changed = False
            while not self.stop_event.is_set():
                now = time.time()
                if (session or not hidden) and now >= deadline:
                    break
                if now >= next_check:
                    next_check = now + CONTEXT_CHECK
                    if self._current_profile(cfg)[0] != ctx_profile:
                        ctx_changed = True
                wants = self.refresh_event.is_set() or self.skip_event.is_set() or ctx_changed
                if wants and now - last_update >= MIN_INTERVAL:
                    advance = self.skip_event.is_set()
                    break
                self.stop_event.wait(0.5)

        if rpc is not None:
            try:
                rpc.clear()
                rpc.close()
            except Exception:
                pass


# ---------------------------------------------------------------- Fenster

C = {  # Farbpalette (immer dunkel)
    "bg": "#1a1b1e", "surface": "#232428", "field": "#2b2d31", "border": "#35373c",
    "btn": "#3a3c42", "btn_hover": "#45474e", "btn_press": "#2f3136",
    "text": "#f2f3f5", "muted": "#949ba4",
    "accent": "#5865f2", "accent_hover": "#4752c4", "accent_press": "#3c45a5",
    "danger": "#da373c", "danger_hover": "#b32e33", "danger_press": "#8f2529",
    "success": "#23a55a",
}
DARK, CARD, WHITE, GREY, BTN = C["surface"], C["field"], C["text"], "#b5bac1", "#4e5058"
FONT = "Segoe UI"   # wird beim Start auf „Segoe UI Variable“ gesetzt, falls vorhanden


def dark_title_bar(win) -> None:
    """Dunkle Windows-Titelleiste (Windows 10 20H1+ / 11)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.c_int(1)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (neu / alt)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                break
    except Exception:
        pass


class DarkDialog(tk.Toplevel):
    """Dunkler Ersatz für die hellen Windows-Meldungsfenster."""

    def __init__(self, title: str, text: str, buttons: list, icon: str = "",
                 escape=None, entry: str | None = None):
        parent = tk._default_root
        super().__init__(parent)
        self.withdraw()
        self.title(title)
        self.configure(bg=C["bg"])
        self.resizable(False, False)
        self.result = escape
        self.var = None

        body = tk.Frame(self, bg=C["bg"], padx=24, pady=20)
        body.pack(fill="both")
        head = tk.Frame(body, bg=C["bg"])
        head.pack(fill="x")
        if icon:
            tk.Label(head, text=icon, font=(FONT, 20), bg=C["bg"], fg=C["text"]).pack(
                side="left", anchor="n", padx=(0, 14))
        tk.Label(head, text=text, justify="left", wraplength=440, bg=C["bg"], fg=C["text"],
                 font=(FONT, 10)).pack(side="left", anchor="w")
        if entry is not None:
            self.var = tk.StringVar(value=entry)
            field = ttk.Entry(body, textvariable=self.var, width=42)
            field.pack(fill="x", pady=(14, 0))
            field.focus_set()
            field.select_range(0, "end")
        row = tk.Frame(body, bg=C["bg"])
        row.pack(fill="x", pady=(20, 0))
        for label, value, style in buttons:         # erster Button = Hauptaktion, ganz rechts
            ttk.Button(row, text=label, style=style, command=lambda v=value: self._close(v)).pack(
                side="right", padx=(8, 0))

        self.bind("<Return>", lambda _e: self._close(buttons[0][1]))
        self.bind("<Escape>", lambda _e: self._close(escape))
        self.protocol("WM_DELETE_WINDOW", lambda: self._close(escape))

        self.update_idletasks()
        if parent.winfo_viewable():
            self.transient(parent)
            x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        else:
            x = (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2
            y = (self.winfo_screenheight() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        dark_title_bar(self)
        self.deiconify()
        self.lift()
        self.grab_set()
        self.wait_window()

    def _close(self, value) -> None:
        if self.var is not None:
            value = self.var.get().strip() if value is True else None
        self.result = value
        self.destroy()


class messagebox:  # noqa: N801 – gleiche Schnittstelle wie tkinter.messagebox, nur dunkel
    OK = [("OK", True, "Accent.TButton")]

    @staticmethod
    def _ready() -> bool:
        return tk._default_root is not None and tk._default_root.winfo_exists()

    @classmethod
    def showinfo(cls, title, text):
        return DarkDialog(title, text, cls.OK, "ℹ️", True).result if cls._ready() \
            else native_messagebox.showinfo(title, text)

    @classmethod
    def showwarning(cls, title, text):
        return DarkDialog(title, text, cls.OK, "⚠️", True).result if cls._ready() \
            else native_messagebox.showwarning(title, text)

    @classmethod
    def showerror(cls, title, text):
        return DarkDialog(title, text, cls.OK, "⛔", True).result if cls._ready() \
            else native_messagebox.showerror(title, text)

    @classmethod
    def askyesno(cls, title, text):
        return DarkDialog(title, text, [("Ja", True, "Accent.TButton"), ("Nein", False, "TButton")],
                          "❓", False).result

    @classmethod
    def askyesnocancel(cls, title, text):
        return DarkDialog(title, text, [("Ja", True, "Accent.TButton"), ("Nein", False, "TButton"),
                                        ("Abbrechen", None, "TButton")], "❓", None).result


class AutoScrollbar(ttk.Scrollbar):
    """Scrollbalken, der sich versteckt, wenn alles hineinpasst (muss per grid platziert sein)."""

    def set(self, first, last):
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        super().set(first, last)


def attach_scrollbar(widget) -> None:
    """Hängt einen Scrollbalken rechts an ein Listbox/Treeview; der Elternrahmen gehört nur den beiden."""
    holder = widget.master
    bar = AutoScrollbar(holder, orient="vertical", command=widget.yview)
    widget.configure(yscrollcommand=bar.set)
    widget.grid(row=0, column=0, sticky="nsew")
    bar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
    holder.columnconfigure(0, weight=1)
    holder.rowconfigure(0, weight=1)


class ScrollFrame(ttk.Frame):
    """Bereich, der mit Mausrad und Scrollbalken scrollt. Inhalt gehört in .inner"""

    def __init__(self, parent, padding=16):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, bg=C["bg"], highlightthickness=0, borderwidth=0, yscrollincrement=20)
        # Bewusst KEIN AutoScrollbar: Ein-/Ausblenden ändert die Breite, der Inhalt bricht neu um,
        # das blendet wieder um … – diese Endlosschleife friert Tk ein.
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.inner = ttk.Frame(self.canvas, padding=padding)
        window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))

    def can_scroll(self) -> bool:
        first, last = self.canvas.yview()
        return not (first <= 0.0 and last >= 1.0)

    def scroll(self, steps: int) -> None:
        self.canvas.yview_scroll(steps, "units")


class Tooltip:
    """Kleiner dunkler Hilfetext, der erscheint, wenn die Maus kurz über einem Element ruht."""

    def __init__(self, widget, text: str, delay: int = 500):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self.job = self.widget.after(self.delay, self._show)

    def _cancel(self) -> None:
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def _show(self) -> None:
        if self.tip or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(tw, text=self.text, bg="#111214", fg=C["text"], font=(FONT, 9), justify="left",
                 wraplength=320, padx=10, pady=6, highlightthickness=1,
                 highlightbackground=C["border"]).pack()

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self.tip:
            self.tip.destroy()
            self.tip = None


def ask_text(title: str, prompt: str, initial: str = "") -> str | None:
    return DarkDialog(title, prompt, [("OK", True, "Accent.TButton"), ("Abbrechen", None, "TButton")],
                      "", None, entry=initial).result


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.base_title = "Kaffee & Code – Discord-Aktivität"
        self.title(self.base_title)
        self.minsize(1100, 640)       # Tabs scrollen, daher darf das Fenster kleiner sein
        self.geometry("1280x820")
        self.configure(bg=C["bg"])
        global FONT
        # Nur die eine Schrift prüfen statt alle installierten Schriften aufzulisten (schneller)
        wanted = "Segoe UI Variable Text"
        FONT = wanted if tkfont.Font(self, family=wanted).actual("family") == wanted else "Segoe UI"
        self._set_tk_defaults()
        self.messages: queue.Queue = queue.Queue()
        self.worker: PresenceWorker | None = None
        self.lock = threading.Lock()
        self.loading = False
        self.current = 0
        self.pinned: tuple | None = None
        self.session: dict | None = None      # laufender Fokus-Timer oder Pause
        self.image_boxes: list = []           # Bild-Felder mit Auswahl der hochgeladenen Bilder
        self.active: tuple | None = None
        self.app_name = ""
        self.assets: dict = {}
        self.fetched_cid = None
        self.image_cache: dict = {}
        self.preview_url = None
        self.preview_photo = None
        self.tray = None
        self._tray_hint_shown = False
        self._after_ids: dict = {}

        config_error = None
        try:
            self.cfg = load_config()
        except ValueError as e:
            config_error = str(e)
            self.cfg = copy.deepcopy(DEFAULT_CONFIG)
        self.saved_cfg = copy.deepcopy(self.cfg)
        self.profile = self.cfg["active_profile"]

        self.style = ttk.Style(self)
        self._apply_theme()
        self._build_ui()
        self._set_window_icon()
        dark_title_bar(self)
        self.loading = True
        self._load_general()
        self.loading = False
        self._update_onboarding()
        self._refresh_profiles()
        self._refresh_rules()
        self._refresh_list()
        self._select(0)
        self.after(50, self._setup_tray)      # Tray-Icon erst nach dem Anzeigen des Fensters laden

        self.bind_all("<MouseWheel>", self._on_mousewheel)
        if not IS_WINDOWS:   # Linux/X11 meldet das Mausrad als Taste 4 (hoch) und 5 (runter)
            def wheel(event, delta):
                event.delta = delta
                self._on_mousewheel(event)
            self.bind_all("<Button-4>", lambda e: wheel(e, 120))
            self.bind_all("<Button-5>", lambda e: wheel(e, -120))
        self.bind_all("<Control-s>", lambda _e: self.save())
        self.bind_all("<Control-n>", lambda _e: self.add_status())
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(200, self._poll_messages)
        self._debounce("appinfo", 300, self._fetch_app_info)

        if config_error:
            self.after(300, lambda: messagebox.showerror(
                "config.json", f"{config_error}\n\nEs werden Standardwerte geladen."))

        if "--autostart" in sys.argv:
            if self._tray_available() and self.var_tray.get():
                self.withdraw()
            else:
                self.iconify()
            self.after(800, self.toggle)
        elif self.cfg.get("auto_connect", True) and not validate(self.cfg):
            # Alles eingerichtet? Dann direkt verbinden – kein Klick auf „Starten“ nötig
            self.after(800, self.toggle)

    def _set_window_icon(self) -> None:
        """Icon für Fenster, Taskleiste und Dialoge. Wird beim ersten Start gezeichnet."""
        if not (ICON_PNG.exists() and ICON_ICO.exists()):
            ensure_icon_files()
        try:
            if IS_WINDOWS and ICON_ICO.exists():
                self.iconbitmap(default=str(ICON_ICO))      # „default“ = gilt auch für alle Dialoge
            elif ICON_PNG.exists():
                self._icon_photo = tk.PhotoImage(file=str(ICON_PNG))
                self.iconphoto(True, self._icon_photo)
        except tk.TclError:
            pass

    # ---------- Helfer
    @property
    def statuses(self) -> list:
        return self.cfg["profiles"][self.profile]

    def _debounce(self, key: str, ms: int, fn) -> None:
        if key in self._after_ids:
            self.after_cancel(self._after_ids[key])
        self._after_ids[key] = self.after(ms, fn)

    def _set_status(self, text: str) -> None:
        self.var_status.set(text)
        if text.startswith("❌"):
            color = C["danger"]
        elif not self.worker or text.startswith("💤"):
            color = C["muted"]
        elif text.startswith(("⏳", "⚠", "🔄", "⏹")):
            color = "#f0b232"
        else:
            color = C["success"]
        self.status_dot.config(fg=color)
        if self.tray:
            try:
                self.tray.title = f"Kaffee & Code – {text}"[:120]
            except Exception:
                pass

    def _show_window(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    # ================================================================ Aufbau
    def _build_ui(self) -> None:
        # Variablen, die mehrere Bereiche benutzen
        self.var_tray = tk.BooleanVar()
        self.var_autosave = tk.BooleanVar()
        self.var_autoconnect = tk.BooleanVar()
        self.var_notify = tk.BooleanVar()
        self.var_focus_details = tk.StringVar()
        self.var_focus_state = tk.StringVar()
        for v in (self.var_focus_details, self.var_focus_state):
            v.trace_add("write", lambda *_: None if self.loading else self._update_dirty())
        self.var_autostart = tk.BooleanVar(value=STARTUP_FILE.exists())

        header = ttk.Frame(self, padding=(20, 16, 20, 4))
        header.pack(fill="x")
        ttk.Label(header, text="☕  Kaffee & Code", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="Discord-Aktivität für dein Profil", style="Hint.TLabel").pack(
            side="left", padx=(12, 0), pady=(8, 0))
        help_btn = ttk.Button(header, text="?  Hilfe", style="Small.TButton", command=self.open_help)
        help_btn.pack(side="right")
        Tooltip(help_btn, "Öffnet die Anleitung (README)")

        root = ttk.Frame(self, padding=(20, 8, 20, 16))
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        self._build_onboarding(root)          # Zeile 0: nur sichtbar, solange die App-ID fehlt
        self._build_left(root)
        self.notebook = nb = ttk.Notebook(root)
        nb.grid(row=1, column=1, sticky="nsew")
        # Reihenfolge nach Häufigkeit: Was man oft braucht, steht vorne
        self._build_form(self._tab(nb, "✎  Status"))
        self._build_general(self._tab(nb, "Anzeige"))
        self._build_automation(self._tab(nb, "Automatik"))
        self.settings_tab = self._tab(nb, "Einstellungen")
        self._build_settings(self.settings_tab)
        self._build_preview(root)
        self._build_bar(root)

    def _build_onboarding(self, root) -> None:
        """Einrichtungs-Hinweis für den ersten Start: Application ID direkt hier eintragen."""
        self.onboarding = box = tk.Frame(root, bg=C["surface"], padx=16, pady=12, highlightthickness=1,
                                         highlightbackground=C["accent"])
        box.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 12))
        box.columnconfigure(1, weight=1)
        tk.Label(box, text="👋", bg=C["surface"], fg=C["text"], font=(FONT, 20)).grid(
            row=0, column=0, rowspan=2, padx=(0, 14))
        tk.Label(box, text="Einrichtung: Trag deine Application ID ein", bg=C["surface"], fg=C["text"],
                 font=(FONT, 11, "bold"), anchor="w").grid(row=0, column=1, sticky="w")
        tk.Label(box, bg=C["surface"], fg=C["muted"], font=(FONT, 9), anchor="w", justify="left",
                 text="1. Developer Portal öffnen  ›  2. „New Application“ (der Name erscheint auf deinem "
                      "Profil)  ›  3. Application ID kopieren und hier einfügen").grid(row=1, column=1, sticky="w")
        row = tk.Frame(box, bg=C["surface"])
        row.grid(row=0, column=2, rowspan=2, padx=(14, 0))
        self.var_client = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_client, width=24).pack(side="left")
        ttk.Button(row, text="Portal öffnen", style="Accent.TButton",
                   command=lambda: webbrowser.open("https://discord.com/developers/applications")).pack(
            side="left", padx=(8, 0))

    def _update_onboarding(self) -> None:
        if self.var_client.get().strip().isdigit():
            self.onboarding.grid_remove()
        else:
            self.onboarding.grid()

    def open_help(self) -> None:
        readme = APP_DIR / "README.md"
        for target in (readme, APP_DIR):        # notfalls den Ordner zeigen
            try:
                if IS_WINDOWS:
                    os.startfile(target)        # Standardprogramm für .md
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", str(target)])
                return
            except Exception:
                continue
        messagebox.showinfo("Hilfe", f"Die Anleitung liegt hier:\n{readme}")

    @staticmethod
    def _tab(nb, title: str) -> ttk.Frame:
        area = ScrollFrame(nb, padding=16)
        nb.add(area, text=title)
        return area.inner

    def _on_mousewheel(self, event) -> None:
        """Mausrad scrollt den Bereich unter dem Mauszeiger."""
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):      # z. B. über einer Aufklappliste
            return
        while widget is not None:
            # Diese Elemente scrollen selbst (bzw. ändern ihren Wert) – nicht doppelt scrollen
            if isinstance(widget, (tk.Listbox, ttk.Treeview, ttk.Spinbox)):
                return
            if isinstance(widget, ScrollFrame):
                if widget.can_scroll():
                    steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
                    widget.scroll(steps * 3)
                return
            widget = widget.master

    def _build_general(self, root) -> None:
        root.columnconfigure(0, weight=1)
        g = ttk.LabelFrame(root, text=" DISCORD & ANZEIGE ", padding=(14, 6, 14, 12))
        g.grid(row=0, column=0, sticky="ew")
        g.columnconfigure((1, 4), weight=1, uniform="field")
        g.columnconfigure(2, minsize=28)     # Abstand zwischen linker und rechter Hälfte

        # self.var_client entsteht schon im Einrichtungs-Hinweis (beide Felder teilen sich den Wert)
        self.var_interval = tk.StringVar()
        self.var_type = tk.StringVar()
        self.var_timer_mode = tk.StringVar()
        self.var_order = tk.StringVar()
        for var in (self.var_client, self.var_interval, self.var_type, self.var_timer_mode, self.var_order):
            var.trace_add("write", lambda *_: self._on_general_change())

        def label(text, r, c):
            ttk.Label(g, text=text).grid(row=r, column=c, sticky="w", padx=(0, 10), pady=4)

        # Zeile 1: Application ID | gefundener App-Name
        label("Application ID", 0, 0)
        ttk.Entry(g, textvariable=self.var_client).grid(row=0, column=1, sticky="ew", pady=4)
        self.lbl_appname = ttk.Label(g, text="", style="Hint.TLabel")
        self.lbl_appname.grid(row=0, column=3, columnspan=2, sticky="w", pady=4)

        # Zeile 2: Aktivität | Wechsel alle … Sek.
        label("Aktivität", 1, 0)
        ttk.Combobox(g, textvariable=self.var_type, values=list(TYPE_OPTIONS.values()),
                     state="readonly").grid(row=1, column=1, sticky="ew", pady=4)
        label("Wechsel alle", 1, 3)
        iv = ttk.Frame(g)
        iv.grid(row=1, column=4, sticky="ew", pady=4)
        iv.columnconfigure(0, weight=1)
        ttk.Spinbox(iv, from_=MIN_INTERVAL, to=MAX_INTERVAL, increment=15,
                    textvariable=self.var_interval).grid(row=0, column=0, sticky="ew")
        ttk.Label(iv, text="Sekunden", style="Hint.TLabel").grid(row=0, column=1, padx=(8, 0))

        # Zeile 3: Reihenfolge | Timer
        label("Reihenfolge", 2, 0)
        ttk.Combobox(g, textvariable=self.var_order, values=list(ORDER_OPTIONS.values()),
                     state="readonly").grid(row=2, column=1, sticky="ew", pady=4)
        label("Timer", 2, 3)
        ttk.Combobox(g, textvariable=self.var_timer_mode, values=list(TIMER_OPTIONS.values()),
                     state="readonly").grid(row=2, column=4, sticky="ew", pady=4)

        help_box = ttk.LabelFrame(root, text=" WAS BEDEUTET DAS? ", padding=(14, 6, 14, 12))
        help_box.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        for name, text in (
            ("Application ID", "Verbindet das Programm mit deiner App im Developer Portal. "
                               "Deren Name steht auf deinem Profil."),
            ("Aktivität", "Das Wort vor dem App-Namen: „Spielt“, „Hört“, „Schaut“ oder „Tritt an in“."),
            ("Wechsel alle", "Wie oft zum nächsten Status gewechselt wird (mindestens 15 Sekunden)."),
            ("Reihenfolge", "Status der Reihe nach oder zufällig durchwechseln."),
            ("Timer", "Welche Zeit unter deinem Status mitläuft – oder gar keine."),
        ):
            row = ttk.Frame(help_box)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=name, width=16, font=(FONT, 9, "bold")).pack(side="left", anchor="n")
            ttk.Label(row, text=text, style="Hint.TLabel", wraplength=460, justify="left").pack(
                side="left", fill="x")

    def _build_left(self, root) -> None:
        left = ttk.Frame(root)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        left.rowconfigure(1, weight=1)

        left.columnconfigure(0, weight=1)

        pf = ttk.LabelFrame(left, text=" PROFIL ", padding=(12, 6, 12, 12))
        pf.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        pf.columnconfigure((0, 1, 2), weight=1, uniform="pbtn")
        self.var_profile = tk.StringVar()
        self.cb_profile = ttk.Combobox(pf, textvariable=self.var_profile, state="readonly", width=28)
        self.cb_profile.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.cb_profile.bind("<<ComboboxSelected>>", self._on_profile_select)
        Tooltip(self.cb_profile, "Ein Profil ist eine Sammlung von Status, z. B. „Arbeit“ oder „Zocken“. "
                                 "Das hier gewählte Profil wird angezeigt, solange keine Automatik greift.")
        for i, (text, cmd, tip) in enumerate((
                ("Neu", self.add_profile, "Neues, leeres Profil anlegen"),
                ("Umbenennen", self.rename_profile, "Dieses Profil umbenennen"),
                ("Löschen", self.delete_profile, "Dieses Profil samt seinen Status löschen"))):
            btn = ttk.Button(pf, text=text, style="Small.TButton", command=cmd)
            btn.grid(row=1, column=i, sticky="ew", pady=(8, 0), padx=(0 if i == 0 else 3, 0))
            Tooltip(btn, tip)

        lf = ttk.LabelFrame(left, text=" STATUS IN DIESEM PROFIL ", padding=(12, 6, 12, 12))
        lf.grid(row=1, column=0, sticky="nsew")
        lf.rowconfigure(0, weight=1)
        lf.columnconfigure((0, 1, 2), weight=1, uniform="sbtn")
        holder = ttk.Frame(lf)
        holder.grid(row=0, column=0, columnspan=3, sticky="nsew")
        self.listbox = tk.Listbox(holder, width=30, activestyle="none", exportselection=False,
                                  font=(FONT, 11), borderwidth=0, highlightthickness=1,
                                  highlightbackground=C["border"], highlightcolor=C["accent"],
                                  bg=C["field"], fg=C["text"], selectbackground=C["accent"],
                                  selectforeground="white", relief="flat")
        attach_scrollbar(self.listbox)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        self.listbox.bind("<Double-Button-1>", self.show_now)
        Tooltip(self.listbox, "Klick = bearbeiten · Doppelklick = sofort auf Discord anzeigen")
        buttons = [("Neu", self.add_status, "Neuen Status anlegen (Strg+N)"),
                   ("Kopie", self.duplicate_status, "Markierten Status verdoppeln"),
                   ("Löschen", self.delete_status, "Markierten Status löschen"),
                   ("▲  Hoch", lambda: self.move_status(-1), "Status in der Reihenfolge nach oben"),
                   ("▼  Runter", lambda: self.move_status(1), "Status in der Reihenfolge nach unten")]
        for i, (text, cmd, tip) in enumerate(buttons):
            btn = ttk.Button(lf, text=text, style="Small.TButton", command=cmd)
            btn.grid(row=1 + i // 3, column=i % 3, sticky="nsew", pady=(8 if i < 3 else 4, 0),
                     padx=(0 if i % 3 == 0 else 3, 0))
            Tooltip(btn, tip)
        tpl = ttk.Menubutton(lf, text="Vorlage", style="Small.TMenubutton")
        tpl.grid(row=2, column=2, sticky="nsew", pady=(4, 0), padx=(3, 0))
        Tooltip(tpl, "Fertigen Status zum Anpassen einfügen")
        ttk.Label(lf, text="Doppelklick = sofort anzeigen\n▶ = wird angezeigt   📌 = angeheftet",
                  style="Hint.TLabel", justify="left").grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        menu = tk.Menu(tpl, tearoff=0)
        for label, data in TEMPLATES:
            menu.add_command(label=label, command=lambda d=data: self.add_template(d))
        tpl["menu"] = menu

    def _build_form(self, tab) -> None:
        tab.columnconfigure(0, weight=1)
        self.vars: dict[str, tk.StringVar] = {}
        fields = {key: (label, hint) for key, label, hint in TEXT_FIELDS}

        def section(row: int, title: str, keys: list, note: str = "") -> None:
            box = ttk.LabelFrame(tab, text=f" {title} ", padding=(14, 6, 14, 10))
            box.grid(row=row, column=0, sticky="ew", pady=(0 if row == 0 else 12, 0))
            box.columnconfigure(1, weight=1)
            for r, key in enumerate(keys):
                label, hint = fields.get(key) or self._button_field(key)
                self._form_row(box, r, key, label, hint)
            if note:
                ttk.Label(box, text=note, style="Hint.TLabel", wraplength=500, justify="left").grid(
                    row=len(keys), column=0, columnspan=3, sticky="w", pady=(6, 0))

        section(0, "TEXT", ["details", "state"],
                "Platzhalter: {uhrzeit}  {datum}  {wochentag}  {profil}  {programm}\n"
                "({programm} = von der Programm-Erkennung gefundenes Programm; Stand beim letzten Wechsel)")
        section(1, "BILDER", ["large_image", "large_text", "small_image", "small_text"],
                "Bild-URL (https://…) oder Name eines Bildes aus dem Developer Portal. Alles optional.")
        section(2, "BUTTONS  (optional, max. 2)", ["b1_label", "b1_url", "b2_label", "b2_url"],
                "Deine eigenen Buttons siehst du selbst nicht, andere schon.")

    @staticmethod
    def _button_field(key: str) -> tuple[str, str]:
        n, part = key[1], key.split("_")[1]
        return (f"Button {n} Text", "max. 32 Zeichen") if part == "label" else (f"Button {n} Link", "https://…")

    def _form_row(self, parent, r: int, key: str, label: str, hint: str) -> None:
        var = tk.StringVar()
        var.trace_add("write", lambda *_: self._on_form_change())
        self.vars[key] = var
        ttk.Label(parent, text=label, width=16).grid(row=r, column=0, sticky="w", pady=4)
        if key in ("large_image", "small_image"):
            # Aufklappliste mit den im Developer Portal hochgeladenen Bildern – Tippen geht weiterhin
            field = ttk.Combobox(parent, textvariable=var, values=sorted(self.assets))
            self.image_boxes.append(field)
            Tooltip(field, "Pfeil = deine hochgeladenen Bilder aus dem Developer Portal.\n"
                           "Oder eine Bild-URL (https://…) eintippen.")
        else:
            field = ttk.Entry(parent, textvariable=var)
        field.grid(row=r, column=1, sticky="ew", padx=12, pady=4)
        ttk.Label(parent, text=hint, style="Hint.TLabel", width=20).grid(row=r, column=2, sticky="w")

    def _build_automation(self, tab) -> None:
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, style="Hint.TLabel", wraplength=540, justify="left",
                  text="Vorrang: Angeheftet  ›  AFK  ›  Programm-Erkennung  ›  Zeitplan  ›  "
                       "ausgewähltes Profil").grid(row=0, column=0, sticky="w", pady=(0, 10))

        # AFK
        afk = ttk.LabelFrame(tab, text=" ABWESENHEIT (AFK) ", padding=(12, 6, 12, 12))
        afk.grid(row=1, column=0, sticky="ew")
        afk.columnconfigure(4, weight=1)
        self.var_afk_on = tk.BooleanVar()
        self.var_afk_min = tk.StringVar()
        self.var_afk_action = tk.StringVar()
        for var in (self.var_afk_on, self.var_afk_min, self.var_afk_action):
            var.trace_add("write", lambda *_: self._on_general_change())
        ttk.Checkbutton(afk, text="Nach", variable=self.var_afk_on).grid(row=0, column=0)
        ttk.Spinbox(afk, from_=1, to=1440, width=5, textvariable=self.var_afk_min).grid(row=0, column=1, padx=6)
        ttk.Label(afk, text="Min. ohne Eingabe").grid(row=0, column=2, padx=(0, 10))
        ttk.Label(afk, text="→").grid(row=0, column=3, padx=(0, 10))
        self.cb_afk_action = ttk.Combobox(afk, textvariable=self.var_afk_action, state="readonly")
        self.cb_afk_action.grid(row=0, column=4, sticky="ew")

        # Programm-Erkennung
        apps = ttk.LabelFrame(tab, text=" PROGRAMM-ERKENNUNG ", padding=(12, 6, 12, 12))
        apps.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        apps.columnconfigure(0, weight=1)
        holder = ttk.Frame(apps)
        holder.grid(row=0, column=0, sticky="ew")
        self.tree_apps = ttk.Treeview(holder, columns=("process", "profile"), show="headings", height=4)
        self.tree_apps.heading("process", text="Wenn dieses Programm läuft …", anchor="w")
        self.tree_apps.heading("profile", text="… zeige dieses Profil", anchor="w")
        for col in ("process", "profile"):
            self.tree_apps.column(col, width=220, stretch=True)
        attach_scrollbar(self.tree_apps)
        add = ttk.Frame(apps)
        add.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        add.columnconfigure((0, 2), weight=1)
        self.var_rule_proc = tk.StringVar()
        self.var_rule_profile = tk.StringVar()
        cb_proc = ttk.Combobox(add, textvariable=self.var_rule_proc)
        cb_proc.configure(postcommand=lambda: cb_proc.configure(values=self._running_programs()))
        cb_proc.grid(row=0, column=0, sticky="ew")
        ttk.Label(add, text="→").grid(row=0, column=1, padx=8)
        self.cb_rule_profile = ttk.Combobox(add, textvariable=self.var_rule_profile, state="readonly")
        self.cb_rule_profile.grid(row=0, column=2, sticky="ew")
        ttk.Button(add, text="Hinzufügen", style="Accent.TButton", command=self.add_app_rule).grid(
            row=0, column=3, padx=(8, 0), sticky="ns")
        foot = ttk.Frame(apps)
        foot.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        foot.columnconfigure(0, weight=1)
        hint = (f"Pfeil anklicken = laufende Programme, z. B. {'Code.exe' if IS_WINDOWS else 'code'}"
                if psutil_installed() else f"⚠ psutil fehlt – über {START_SCRIPT} starten, dann wird es installiert.")
        ttk.Label(foot, text=hint, style="Hint.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(foot, text="Markierte entfernen", style="Small.TButton",
                   command=self.remove_app_rule).grid(row=0, column=1)

        # Zeitplan
        sched = ttk.LabelFrame(tab, text=" ZEITPLAN ", padding=(12, 6, 12, 12))
        sched.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        sched.columnconfigure(0, weight=1)
        holder = ttk.Frame(sched)
        holder.grid(row=0, column=0, sticky="ew")
        self.tree_sched = ttk.Treeview(holder, columns=("days", "time", "profile"), show="headings", height=4)
        for col, text, width in (("days", "Tage", 180), ("time", "Uhrzeit", 120), ("profile", "Profil", 150)):
            self.tree_sched.heading(col, text=text, anchor="w")
            self.tree_sched.column(col, width=width, stretch=True)
        attach_scrollbar(self.tree_sched)

        days = ttk.Frame(sched)                       # Zeile 1: Wochentage
        days.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.day_vars = [tk.BooleanVar(value=d < 5) for d in range(7)]
        for d, var in enumerate(self.day_vars):
            ttk.Checkbutton(days, text=DAY_SHORT[d], variable=var).pack(side="left", padx=(0, 8))

        add = ttk.Frame(sched)                        # Zeile 2: Uhrzeit → Profil
        add.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        add.columnconfigure(5, weight=1)
        self.var_from = tk.StringVar(value="08:00")
        self.var_to = tk.StringVar(value="17:00")
        ttk.Label(add, text="Von").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(add, textvariable=self.var_from, width=6).grid(row=0, column=1)
        ttk.Label(add, text="bis").grid(row=0, column=2, padx=6)
        ttk.Entry(add, textvariable=self.var_to, width=6).grid(row=0, column=3)
        ttk.Label(add, text="→").grid(row=0, column=4, padx=8)
        self.var_sched_profile = tk.StringVar()
        self.cb_sched_profile = ttk.Combobox(add, textvariable=self.var_sched_profile, state="readonly")
        self.cb_sched_profile.grid(row=0, column=5, sticky="ew")
        ttk.Button(add, text="Hinzufügen", style="Accent.TButton", command=self.add_schedule).grid(
            row=0, column=6, padx=(8, 0), sticky="ns")

        foot = ttk.Frame(sched)
        foot.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        foot.columnconfigure(0, weight=1)
        ttk.Label(foot, text="22:00 bis 02:00 geht auch. Gleiche Zeiten = ganzer Tag.",
                  style="Hint.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(foot, text="Markierte entfernen", style="Small.TButton",
                   command=self.remove_schedule).grid(row=0, column=1)

    def _build_settings(self, tab) -> None:
        def box(title: str, first: bool = False) -> ttk.LabelFrame:
            frame = ttk.LabelFrame(tab, text=f" {title} ", padding=(14, 6, 14, 12))
            frame.pack(fill="x", pady=(0 if first else 12, 0))
            return frame

        b = box("BEDIENUNG", first=True)
        ttk.Checkbutton(b, text="Änderungen automatisch speichern", variable=self.var_autosave,
                        command=self._update_dirty).pack(anchor="w")
        ttk.Label(b, text="Gespeichert wird kurz nach dem Tippen; Discord übernimmt es dann von selbst.",
                  style="Hint.TLabel").pack(anchor="w", padx=(26, 0))

        ttk.Checkbutton(b, text="Beim Öffnen sofort mit Discord verbinden", variable=self.var_autoconnect,
                        command=self._update_dirty).pack(anchor="w", pady=(6, 0))
        ttk.Label(b, text="Dann musst du nicht jedes Mal auf „Starten“ klicken.",
                  style="Hint.TLabel").pack(anchor="w", padx=(26, 0))

        b = box("FOKUS-TIMER")
        b.columnconfigure(1, weight=1)
        for r, (text, var) in enumerate((("Obere Zeile", self.var_focus_details),
                                         ("Untere Zeile", self.var_focus_state))):
            ttk.Label(b, text=text, width=16).grid(row=r, column=0, sticky="w", pady=3)
            ttk.Entry(b, textvariable=var).grid(row=r, column=1, sticky="ew", padx=(12, 0), pady=3)
        ttk.Label(b, style="Hint.TLabel", wraplength=500, justify="left",
                  text="Wird während des Fokus-Timers gezeigt, mit Countdown. Starten: unten „Fokus & Pause“ "
                       "oder Rechtsklick aufs Tray-Symbol.").grid(row=2, column=0, columnspan=2, sticky="w",
                                                                  pady=(6, 0))

        b = box("BENACHRICHTIGUNGEN")
        ttk.Checkbutton(b, text="Windows-Benachrichtigungen anzeigen" if IS_WINDOWS
                        else "Desktop-Benachrichtigungen anzeigen",
                        variable=self.var_notify, command=self._update_dirty).pack(anchor="w")
        ttk.Label(b, text="Wenn Fokus oder Pause vorbei sind und wenn die Verbindung zu Discord abreißt.",
                  style="Hint.TLabel").pack(anchor="w", padx=(26, 0))

        b = box("VERKNÜPFUNG")
        ttk.Button(b, text="Verknüpfung auf dem Desktop erstellen", style="Accent.TButton",
                   command=self.create_desktop_shortcut).pack(anchor="w")
        ttk.Label(b, text="Danach startest du das Programm per Doppelklick vom Desktop, ohne schwarzes Fenster.",
                  style="Hint.TLabel", wraplength=500, justify="left").pack(anchor="w", pady=(6, 0))

        b = box("HINTERGRUND")
        cb = ttk.Checkbutton(b, text="Beim Schließen unten rechts im Infobereich weiterlaufen",
                             variable=self.var_tray, command=self._update_dirty)
        cb.pack(anchor="w")
        if not self._tray_available():
            cb.state(["disabled"])
            ttk.Label(b, text=f"⚠ pystray/Pillow fehlen – über {START_SCRIPT} starten, dann werden sie installiert.",
                      style="Hint.TLabel").pack(anchor="w", padx=(26, 0))
        ttk.Checkbutton(b, text="Mit Windows starten", variable=self.var_autostart,
                        command=self._toggle_autostart).pack(anchor="w", pady=(6, 0))
        ttk.Label(b, text="Startet minimiert und verbindet sich automatisch mit Discord.",
                  style="Hint.TLabel").pack(anchor="w", padx=(26, 0))

        b = box("PROFILE TEILEN ODER SICHERN")
        row = ttk.Frame(b)
        row.pack(anchor="w")
        ttk.Button(row, text="Aktuelles Profil exportieren", command=self.export_profile).pack(side="left")
        ttk.Button(row, text="Profil importieren", command=self.import_profile).pack(side="left", padx=8)
        ttk.Label(b, style="Hint.TLabel", justify="left", wraplength=500,
                  text="Profile werden als .json-Datei gespeichert. Beim Import werden sie als neue Profile "
                       "angehängt – auch aus einer kompletten config.json.").pack(anchor="w", pady=(8, 0))

    def _build_preview(self, root) -> None:
        outer = tk.Frame(root, bg=DARK, padx=16, pady=14, highlightthickness=1,
                         highlightbackground=C["border"])
        outer.grid(row=1, column=2, sticky="ns", padx=(12, 0))
        tk.Label(outer, text="LIVE-VORSCHAU", fg=GREY, bg=DARK, font=(FONT, 8, "bold")).pack(anchor="w")
        card = tk.Frame(outer, bg=CARD, padx=14, pady=12, width=300)
        card.pack(fill="x", pady=(8, 0))
        self.pv_kind = tk.Label(card, fg=GREY, bg=CARD, font=(FONT, 8, "bold"))
        self.pv_kind.pack(anchor="w")
        body = tk.Frame(card, bg=CARD)
        body.pack(fill="x", pady=(8, 0))
        box = tk.Frame(body, bg="#383a40", width=80, height=80)
        box.pack(side="left")
        box.pack_propagate(False)
        self.pv_image = tk.Label(box, bg="#383a40", fg=GREY, font=(FONT, 8))
        self.pv_image.pack(expand=True)
        text = tk.Frame(body, bg=CARD)
        text.pack(side="left", fill="both", padx=(12, 0))
        self.pv_name = tk.Label(text, fg=WHITE, bg=CARD, font=(FONT, 11, "bold"), anchor="w")
        self.pv_details = tk.Label(text, fg=WHITE, bg=CARD, font=(FONT, 9), anchor="w")
        self.pv_state = tk.Label(text, fg=WHITE, bg=CARD, font=(FONT, 9), anchor="w")
        self.pv_timer = tk.Label(text, fg=C["success"], bg=CARD, font=(FONT, 9), anchor="w")
        for w in (self.pv_name, self.pv_details, self.pv_state, self.pv_timer):
            w.pack(anchor="w")
        self.pv_buttons = [tk.Label(card, bg=BTN, fg=WHITE, font=(FONT, 9), pady=6) for _ in range(2)]
        tk.Label(outer, text="So sehen andere dein Profil (ungefähr).", fg=GREY, bg=DARK,
                 font=(FONT, 8)).pack(anchor="w", pady=(10, 0))

    def _build_bar(self, root) -> None:
        bar = tk.Frame(root, bg=C["surface"], padx=14, pady=10, highlightthickness=1,
                       highlightbackground=C["border"])
        bar.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        bar.columnconfigure(1, weight=1)
        self.status_dot = tk.Label(bar, text="●", fg=C["muted"], bg=C["surface"], font=(FONT, 14))
        self.status_dot.grid(row=0, column=0, padx=(0, 8))
        self.var_status = tk.StringVar(value="Gestoppt")
        tk.Label(bar, textvariable=self.var_status, fg=C["text"], bg=C["surface"], font=(FONT, 10),
                 anchor="w").grid(row=0, column=1, sticky="ew")
        # Keine bunten Emojis in Buttons: die sind unterschiedlich hoch und verschieben die Zeile
        self.btn_session = ttk.Menubutton(bar, text="Fokus & Pause", width=14)
        session_menu = tk.Menu(self.btn_session, tearoff=False)
        for m in FOCUS_MINUTES:
            session_menu.add_command(label=f"Fokus {m} Minuten", command=lambda m=m: self.start_session("focus", m))
        session_menu.add_separator()
        for m in PAUSE_MINUTES:
            session_menu.add_command(label=f"Unsichtbar für {m} Minuten",
                                     command=lambda m=m: self.start_session("pause", m))
        session_menu.add_separator()
        session_menu.add_command(label="Beenden", command=self.end_session)
        self.btn_session["menu"] = session_menu
        self.btn_session.grid(row=0, column=2, padx=4, sticky="ns")
        Tooltip(self.btn_session, "Fokus: zeigt „Im Fokus“ mit Countdown.\n"
                                  "Unsichtbar: blendet die Aktivität für eine Weile aus.")
        self.btn_pin = ttk.Button(bar, text="Anheften", width=10, command=self.toggle_pin)
        self.btn_pin.grid(row=0, column=3, padx=4, sticky="ns")
        Tooltip(self.btn_pin, "Nur den markierten Status zeigen – kein automatischer Wechsel mehr")
        nxt = ttk.Button(bar, text="Nächster  ›", width=10, command=self.next_status)
        nxt.grid(row=0, column=4, padx=4, sticky="ns")
        Tooltip(nxt, "Sofort zum nächsten Status wechseln (Discord erlaubt das alle 15 Sekunden)")
        sv = ttk.Button(bar, text="Speichern", width=10, command=self.save)
        sv.grid(row=0, column=5, padx=4, sticky="ns")
        Tooltip(sv, "Einstellungen speichern (Strg+S). Mit „automatisch speichern“ unnötig.")
        self.btn_start = ttk.Button(bar, text="▶  Starten", width=11, style="Accent.TButton", command=self.toggle)
        self.btn_start.grid(row=0, column=6, padx=(4, 0), sticky="ns")
        Tooltip(self.btn_start, "Aktivität auf deinem Discord-Profil anzeigen bzw. wieder ausblenden")

    # ================================================================ Darstellung
    def _set_tk_defaults(self) -> None:
        """Farben für klassische Tk-Teile: Aufklapplisten, Menüs, Eingabefelder in Dialogen."""
        for pattern, value in (
            ("*TCombobox*Listbox.background", C["field"]), ("*TCombobox*Listbox.foreground", C["text"]),
            ("*TCombobox*Listbox.selectBackground", C["accent"]),
            ("*TCombobox*Listbox.selectForeground", "white"),
            ("*TCombobox*Listbox.font", (FONT, 10)), ("*TCombobox*Listbox.borderWidth", 0),
            ("*Menu.background", C["surface"]), ("*Menu.foreground", C["text"]),
            ("*Menu.activeBackground", C["accent"]), ("*Menu.activeForeground", "white"),
            ("*Menu.relief", "flat"), ("*Menu.borderWidth", 0), ("*Menu.font", (FONT, 10)),
        ):
            self.option_add(pattern, value)

    def _flat_button(self, name: str, base: str, hover: str, press: str) -> None:
        s = self.style
        s.configure(name, background=base, foreground=C["text"], bordercolor=base, lightcolor=base,
                    darkcolor=base, focuscolor=base, focusthickness=0, padding=(14, 7), relief="flat",
                    font=(FONT, 10))
        states = [("disabled", C["field"]), ("pressed", press), ("active", hover)]
        s.map(name, background=states, bordercolor=states, lightcolor=states, darkcolor=states,
              foreground=[("disabled", C["muted"])])

    def _apply_theme(self) -> None:
        s = self.style
        bg, field, border = C["bg"], C["field"], C["border"]
        text, muted, accent = C["text"], C["muted"], C["accent"]
        s.theme_use("clam")
        s.configure(".", background=bg, foreground=text, fieldbackground=field, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, troughcolor=field, insertcolor=text,
                    selectbackground=accent, selectforeground="white", font=(FONT, 10), focuscolor=bg)
        s.configure("TFrame", background=bg)
        s.configure("TLabel", background=bg, foreground=text)
        s.configure("Hint.TLabel", foreground=muted, font=(FONT, 9))
        s.configure("Title.TLabel", font=(FONT, 18, "bold"))
        s.configure("Status.TLabel", font=(FONT, 10))
        s.configure("TSeparator", background=border)

        # Karten-Rahmen: flach, 1px Rand, Überschrift klein und grau
        s.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=border, darkcolor=border,
                    relief="solid", borderwidth=1, labelmargins=(10, 0, 10, 4))
        s.configure("TLabelframe.Label", background=bg, foreground=muted, font=(FONT, 8, "bold"),
                    padding=(4, 0))

        # Eingabefelder mit blauem Rand beim Reinklicken
        for name in ("TEntry", "TSpinbox", "TCombobox"):
            s.configure(name, fieldbackground=field, background=field, foreground=text, insertcolor=text,
                        arrowcolor=muted, bordercolor=border, lightcolor=field, darkcolor=field, padding=(8, 5))
            s.map(name, bordercolor=[("focus", accent)], lightcolor=[("focus", field)],
                  arrowcolor=[("hover", text)])
        s.map("TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", text)],
              selectbackground=[("readonly", field)], selectforeground=[("readonly", text)],
              bordercolor=[("focus", accent), ("hover", C["btn_hover"])], background=[("active", field)])

        # Buttons: flach, ohne 3D-Kanten
        self._flat_button("TButton", C["btn"], C["btn_hover"], C["btn_press"])
        self._flat_button("Accent.TButton", accent, C["accent_hover"], C["accent_press"])
        self._flat_button("Danger.TButton", C["danger"], C["danger_hover"], C["danger_press"])
        self._flat_button("TMenubutton", C["btn"], C["btn_hover"], C["btn_press"])
        s.configure("TMenubutton", arrowcolor=muted)
        # kleinere Variante für Listen-Buttons (gleiche Höhe, weniger Innenabstand)
        self._flat_button("Small.TButton", C["btn"], C["btn_hover"], C["btn_press"])
        s.configure("Small.TButton", padding=(6, 5), font=(FONT, 9))
        self._flat_button("Small.TMenubutton", C["btn"], C["btn_hover"], C["btn_press"])
        s.configure("Small.TMenubutton", padding=(6, 5), font=(FONT, 9), arrowcolor=muted)

        s.configure("TCheckbutton", background=bg, foreground=text, indicatorbackground=field,
                    indicatorforeground="white", upperbordercolor=border, lowerbordercolor=border,
                    focuscolor=bg, padding=(2, 3))
        s.map("TCheckbutton", background=[("active", bg)],
              indicatorbackground=[("selected", accent), ("active", C["btn"])],
              upperbordercolor=[("selected", accent)], lowerbordercolor=[("selected", accent)])

        # Tabs: aktiver Tab hell mit blauer Linie oben
        s.configure("TNotebook", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                    tabmargins=(0, 0, 0, 0))
        s.configure("TNotebook.Tab", background=bg, foreground=muted, padding=(18, 9), bordercolor=border,
                    lightcolor=bg, darkcolor=bg, font=(FONT, 10))
        s.map("TNotebook.Tab", background=[("selected", bg), ("active", C["surface"])],
              foreground=[("selected", text), ("active", text)],
              lightcolor=[("selected", accent)], expand=[("selected", (0, 0, 0, 0))])

        # Schmale dunkle Scrollbalken ohne 3D-Rand
        for orient in ("Vertical", "Horizontal"):
            name = f"{orient}.TScrollbar"
            s.configure(name, background=C["btn"], troughcolor=bg, bordercolor=bg, lightcolor=C["btn"],
                        darkcolor=C["btn"], arrowcolor=muted, gripcount=0, arrowsize=11, relief="flat")
            s.map(name, background=[("pressed", accent), ("active", C["btn_hover"])],
                  lightcolor=[("pressed", accent), ("active", C["btn_hover"])],
                  darkcolor=[("pressed", accent), ("active", C["btn_hover"])],
                  arrowcolor=[("active", text)])

        s.configure("Treeview", background=field, fieldbackground=field, foreground=text, bordercolor=border,
                    lightcolor=field, darkcolor=field, rowheight=28, font=(FONT, 10))
        s.map("Treeview", background=[("selected", accent)], foreground=[("selected", "white")])
        s.configure("Treeview.Heading", background=C["surface"], foreground=muted, relief="flat",
                    bordercolor=border, lightcolor=C["surface"], darkcolor=C["surface"],
                    font=(FONT, 9, "bold"), padding=(8, 6))
        s.map("Treeview.Heading", background=[("active", C["surface"])])

    # ================================================================ Formular <-> Daten
    def _load_general(self) -> None:
        c = self.cfg
        self.var_client.set(c["client_id"])
        self.var_interval.set(str(c["interval_seconds"]))
        self.var_type.set(TYPE_OPTIONS.get(c["activity_type"], "Spielt"))
        self.var_timer_mode.set(TIMER_OPTIONS.get(c["timer_mode"], TIMER_OPTIONS["start"]))
        self.var_order.set(ORDER_OPTIONS.get(c["order"], ORDER_OPTIONS["sequential"]))
        self.var_afk_on.set(bool(c["afk"]["enabled"]))
        self.var_afk_min.set(str(c["afk"]["minutes"]))
        action = c["afk"]["action"]
        self.var_afk_action.set(action if action in c["profiles"] else AFK_HIDE_LABEL)
        self.var_tray.set(bool(c["minimize_to_tray"]) and self._tray_available())
        self.var_autosave.set(bool(c.get("autosave", True)))
        self.var_autoconnect.set(bool(c.get("auto_connect", True)))
        self.var_notify.set(bool(c.get("notifications", True)))
        self.var_focus_details.set(c.get("focus_details", DEFAULT_CONFIG["focus_details"]))
        self.var_focus_state.set(c.get("focus_state", DEFAULT_CONFIG["focus_state"]))

    def _read_form(self) -> dict:
        old = self.statuses[self.current]
        status = {**old, **{k: self.vars[k].get().strip() for k, _, _ in TEXT_FIELDS}}
        buttons = []
        for i in (1, 2):
            label = self.vars[f"b{i}_label"].get().strip()
            url = self.vars[f"b{i}_url"].get().strip()
            if label or url:
                buttons.append({"label": label, "url": url})
        status["buttons"] = buttons
        return status

    def _write_form(self, status: dict) -> None:
        self.loading = True
        for key, _, _ in TEXT_FIELDS:
            self.vars[key].set(status.get(key, ""))
        buttons = status.get("buttons", []) + [{"label": "", "url": ""}] * 2
        for i in (1, 2):
            self.vars[f"b{i}_label"].set(buttons[i - 1]["label"])
            self.vars[f"b{i}_url"].set(buttons[i - 1]["url"])
        self.loading = False

    def _store_form(self) -> None:
        if 0 <= self.current < len(self.statuses):
            self.statuses[self.current] = self._read_form()

    def _collect(self) -> dict:
        self._store_form()
        c = self.cfg
        c["client_id"] = self.var_client.get().strip()
        try:
            c["interval_seconds"] = int(self.var_interval.get())
        except ValueError:
            c["interval_seconds"] = -1
        c["activity_type"] = key_for(TYPE_OPTIONS, self.var_type.get())
        c["timer_mode"] = key_for(TIMER_OPTIONS, self.var_timer_mode.get())
        c["order"] = key_for(ORDER_OPTIONS, self.var_order.get())
        c["active_profile"] = self.profile
        try:
            minutes = int(self.var_afk_min.get())
        except ValueError:
            minutes = -1
        action = self.var_afk_action.get()
        c["afk"] = {"enabled": self.var_afk_on.get(), "minutes": minutes,
                    "action": action if action in c["profiles"] else AFK_HIDE_KEY}
        c["minimize_to_tray"] = self.var_tray.get()
        c["autosave"] = self.var_autosave.get()
        c["auto_connect"] = self.var_autoconnect.get()
        c["notifications"] = self.var_notify.get()
        c["focus_details"] = self.var_focus_details.get().strip()
        c["focus_state"] = self.var_focus_state.get().strip()
        return c

    def _get_saved(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.saved_cfg)

    def _update_dirty(self) -> None:
        dirty = self._collect() != self._get_saved()
        self.title(("● " if dirty else "") + self.base_title + (" (nicht gespeichert)" if dirty else ""))
        if dirty and self.var_autosave.get():
            self._debounce("autosave", 1200, self._autosave)

    def _autosave(self) -> None:
        """Leise speichern. Fehler stehen in der Statusleiste statt in einem Fenster."""
        errors = validate(self._collect())
        if errors:
            self._set_status(f"⚠ Noch nicht gespeichert: {errors[0]}")
            return
        if self.save(quiet=True):
            self._set_status("✓ Automatisch gespeichert" + (" – Discord aktualisiert gleich" if self.worker else ""))

    def _on_general_change(self) -> None:
        if self.loading:
            return
        self._update_onboarding()
        self._update_dirty()
        self._update_preview()
        self._debounce("appinfo", 800, self._fetch_app_info)

    def _on_form_change(self) -> None:
        if self.loading:
            return
        self._store_form()
        self._update_list_label(self.current)
        self._update_preview()
        self._debounce("image", 600, self._load_preview_image)
        self._update_dirty()

    # ================================================================ Profile
    def _refresh_profiles(self) -> None:
        names = list(self.cfg["profiles"])
        self.cb_profile.configure(values=names)
        self.var_profile.set(self.profile)
        self.cb_rule_profile.configure(values=names)
        self.cb_sched_profile.configure(values=names)
        self.cb_afk_action.configure(values=[AFK_HIDE_LABEL] + names)
        for var in (self.var_rule_profile, self.var_sched_profile):
            if var.get() not in names:
                var.set(self.profile)

    def _switch_profile(self, name: str, store: bool = True) -> None:
        if store:
            self._store_form()
        self.profile = name
        self.current = 0
        self._refresh_profiles()
        self._refresh_list()
        self._select(0)
        self._update_dirty()

    def _on_profile_select(self, _event=None) -> None:
        name = self.var_profile.get()
        if name != self.profile:
            self._switch_profile(name)
            if self.worker:
                self._set_status("Profil gewechselt – 💾 Speichern, damit Discord es übernimmt")

    def _ask_profile_name(self, title: str, initial: str = "") -> str | None:
        name = (ask_text(title, "Name des Profils:", initial) or "").strip()
        if not name:
            return None
        if name == AFK_HIDE_LABEL or (name in self.cfg["profiles"] and name != initial):
            messagebox.showwarning(title, f"Den Namen „{name}“ gibt es schon.")
            return None
        return name

    def add_profile(self) -> None:
        name = self._ask_profile_name("Neues Profil")
        if not name:
            return
        self._store_form()
        self.cfg["profiles"][name] = [dict(DEFAULT_STATUS, details="Neuer Status")]
        self._switch_profile(name, store=False)

    def rename_profile(self) -> None:
        old = self.profile
        new = self._ask_profile_name("Profil umbenennen", old)
        if not new or new == old:
            return
        self._store_form()
        self.cfg["profiles"] = {(new if k == old else k): v for k, v in self.cfg["profiles"].items()}
        for rule in self.cfg["app_rules"] + self.cfg["schedule"]:
            if rule["profile"] == old:
                rule["profile"] = new
        if self.var_afk_action.get() == old:
            self.var_afk_action.set(new)
        self.profile = new
        if self.pinned and self.pinned[0] == old:
            self._set_pin((new, self.pinned[1]))
        self._refresh_profiles()
        self._refresh_rules()
        self._update_dirty()

    def delete_profile(self) -> None:
        if len(self.cfg["profiles"]) == 1:
            messagebox.showinfo("Profil löschen", "Mindestens ein Profil muss bleiben.")
            return
        name = self.profile
        rules = [r for r in self.cfg["app_rules"] + self.cfg["schedule"] if r["profile"] == name]
        text = f"Profil „{name}“ wirklich löschen?"
        if rules:
            text += f"\n{len(rules)} Automatik-Regel(n) mit diesem Profil werden auch gelöscht."
        if not messagebox.askyesno("Profil löschen", text):
            return
        del self.cfg["profiles"][name]
        self.cfg["app_rules"] = [r for r in self.cfg["app_rules"] if r["profile"] != name]
        self.cfg["schedule"] = [r for r in self.cfg["schedule"] if r["profile"] != name]
        if self.var_afk_action.get() == name:
            self.var_afk_action.set(AFK_HIDE_LABEL)
        if self.pinned and self.pinned[0] == name:
            self.pinned = None          # Liste wird gleich beim Profilwechsel neu gezeichnet
            if self.worker:
                self.worker.pinned = None
                self.worker.refresh_event.set()
        self._refresh_rules()
        self._switch_profile(next(iter(self.cfg["profiles"])), store=False)

    # ================================================================ Status-Liste
    def _label(self, n: int, status: dict) -> str:
        active = "▶" if self.active == (self.profile, n) else "  "
        pin = "  📌" if self.pinned == (self.profile, n) else ""
        return f"{active} {n + 1}. {status['details'] or status['state'] or '(leer)'}{pin}"

    def _refresh_list(self) -> None:
        self.listbox.delete(0, "end")
        for n, s in enumerate(self.statuses):
            self.listbox.insert("end", self._label(n, s))
        self.listbox.selection_set(self.current)

    def _update_list_label(self, n: int) -> None:
        self.listbox.delete(n)
        self.listbox.insert(n, self._label(n, self.statuses[n]))
        if n == self.current:
            self.listbox.selection_set(n)

    def _select(self, n: int) -> None:
        n = max(0, min(n, len(self.statuses) - 1))
        self.current = n
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(n)
        self.listbox.see(n)
        self._write_form(self.statuses[n])
        self._update_pin_button()
        self._update_preview()
        self._load_preview_image()

    def _on_list_select(self, _event=None) -> None:
        sel = self.listbox.curselection()
        if sel and sel[0] != self.current:
            self._store_form()
            self._select(sel[0])

    def _structure_changed(self, select: int) -> None:
        if self.pinned and self.pinned[0] == self.profile:   # Reihenfolge geändert: Anheften lösen
            self._set_pin(None)
        self._refresh_list()
        self._select(select)
        self._update_dirty()

    def add_status(self) -> None:
        self._store_form()
        self.statuses.append(dict(DEFAULT_STATUS, details="Neuer Status"))
        self._structure_changed(len(self.statuses) - 1)

    def add_template(self, data: dict) -> None:
        self._store_form()
        current = self.statuses[self.current]
        status = {**DEFAULT_STATUS, "large_image": current["large_image"], "large_text": current["large_text"],
                  **copy.deepcopy(data)}
        self.statuses.append(status)
        self._structure_changed(len(self.statuses) - 1)

    def duplicate_status(self) -> None:
        self._store_form()
        self.statuses.insert(self.current + 1, copy.deepcopy(self.statuses[self.current]))
        self._structure_changed(self.current + 1)

    def delete_status(self) -> None:
        if len(self.statuses) == 1:
            messagebox.showinfo("Löschen", "Mindestens ein Status muss im Profil bleiben.")
            return
        del self.statuses[self.current]
        self._structure_changed(self.current - 1)

    def move_status(self, step: int) -> None:
        self._store_form()
        a, b = self.current, self.current + step
        if 0 <= b < len(self.statuses):
            self.statuses[a], self.statuses[b] = self.statuses[b], self.statuses[a]
            self._structure_changed(b)

    # ================================================================ Automatik
    def _running_programs(self) -> list[str]:
        psutil = get_psutil()
        if psutil is None:
            return []
        names = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info.get("name")
            except Exception:
                continue
            if name and (name.lower().endswith(".exe") or not IS_WINDOWS):
                names.add(name)
        return sorted(names, key=str.lower)

    def _refresh_rules(self) -> None:
        self.tree_apps.delete(*self.tree_apps.get_children())
        for rule in self.cfg["app_rules"]:
            self.tree_apps.insert("", "end", values=(rule["process"], rule["profile"]))
        self.tree_sched.delete(*self.tree_sched.get_children())
        for rule in self.cfg["schedule"]:
            days = ", ".join(DAY_SHORT[d] for d in sorted(rule["days"]))
            self.tree_sched.insert("", "end", values=(days, f"{rule['from']} – {rule['to']}", rule["profile"]))

    def _remove_selected(self, tree, rules: list) -> None:
        for index in sorted((tree.index(i) for i in tree.selection()), reverse=True):
            del rules[index]
        self._refresh_rules()
        self._update_dirty()

    def add_app_rule(self) -> None:
        proc = self.var_rule_proc.get().strip()
        if not proc:
            messagebox.showinfo("Programm-Erkennung", "Wähle oder tippe einen Programmnamen, z. B. "
                                + ("Code.exe" if IS_WINDOWS else "code"))
            return
        if IS_WINDOWS and not proc.lower().endswith(".exe"):
            proc += ".exe"
        self.cfg["app_rules"].append({"process": proc, "profile": self.var_rule_profile.get()})
        self.var_rule_proc.set("")
        self._refresh_rules()
        self._update_dirty()

    def remove_app_rule(self) -> None:
        self._remove_selected(self.tree_apps, self.cfg["app_rules"])

    def add_schedule(self) -> None:
        days = [d for d, var in enumerate(self.day_vars) if var.get()]
        start, end = self.var_from.get().strip(), self.var_to.get().strip()
        try:
            parse_hhmm(start)
            parse_hhmm(end)
        except ValueError:
            messagebox.showwarning("Zeitplan", "Bitte Uhrzeiten im Format 08:30 eingeben.")
            return
        if not days:
            messagebox.showwarning("Zeitplan", "Wähle mindestens einen Tag.")
            return
        self.cfg["schedule"].append({"days": days, "from": start, "to": end,
                                     "profile": self.var_sched_profile.get()})
        self._refresh_rules()
        self._update_dirty()

    def remove_schedule(self) -> None:
        self._remove_selected(self.tree_sched, self.cfg["schedule"])

    # ================================================================ Import / Export
    def export_profile(self) -> None:
        self._store_form()
        path = filedialog.asksaveasfilename(
            parent=self, title="Profil exportieren", defaultextension=".json",
            initialfile=f"{self.profile}.json", filetypes=[("Kaffee & Code Profil", "*.json")])
        if not path:
            return
        data = {"type": "kaffee-code-profil", "version": 1, "name": self.profile, "statuses": self.statuses}
        try:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            messagebox.showerror("Export", f"Speichern fehlgeschlagen:\n{e}")
            return
        self._set_status(f"📤 Profil „{self.profile}“ exportiert")

    def import_profile(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Profil importieren",
                                          filetypes=[("JSON-Dateien", "*.json"), ("Alle Dateien", "*.*")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            messagebox.showerror("Import", f"Die Datei konnte nicht gelesen werden:\n{e}")
            return
        stem = Path(path).stem
        if isinstance(data, list):
            found = {stem: data}
        elif isinstance(data, dict) and isinstance(data.get("profiles"), dict):
            found = data["profiles"]
        elif isinstance(data, dict) and isinstance(data.get("statuses"), list):
            found = {data.get("name") or stem: data["statuses"]}
        else:
            messagebox.showerror("Import", "In der Datei wurde kein Profil gefunden.")
            return
        self._store_form()
        last = None
        for name, statuses in found.items():
            clean = [normalize_status(s) for s in statuses or [] if isinstance(s, dict)]
            if not clean:
                continue
            base = str(name).strip() or "Import"
            unique, i = base, 2
            while unique in self.cfg["profiles"] or unique == AFK_HIDE_LABEL:
                unique, i = f"{base} ({i})", i + 1
            self.cfg["profiles"][unique] = clean
            last = unique
        if not last:
            messagebox.showerror("Import", "Die Datei enthält keine gültigen Status.")
            return
        self._switch_profile(last, store=False)
        self._set_status(f"📥 Importiert – jetzt im Profil „{last}“ (💾 Speichern nicht vergessen)")

    # ================================================================ Vorschau
    def _update_preview(self) -> None:
        s = self.statuses[self.current]
        self.pv_kind.config(text=self.var_type.get().upper())
        self.pv_name.config(text=self.app_name or "(Name deiner App)")
        # {programm} in der Vorschau mit dem ersten Programm aus der Programm-Erkennung zeigen
        rules = self.cfg.get("app_rules") or []
        extra = {"programm": program_label(rules[0]["process"]) if rules else "Code", "profil": self.profile}
        self.pv_details.config(text=fill(s["details"], extra))
        self.pv_state.config(text=fill(s["state"], extra))
        mode = key_for(TIMER_OPTIONS, self.var_timer_mode.get())
        try:
            interval = int(self.var_interval.get())
        except ValueError:
            interval = 0
        timer = {"off": "", "start": "⏱ 12:34 vergangen", "status": "⏱ 00:42 vergangen",
                 "countdown": f"⏱ noch {fmt_duration(interval)}"}[mode]
        self.pv_timer.config(text=timer)
        buttons = s.get("buttons", [])
        for label in self.pv_buttons:
            label.pack_forget()
        for i, label in enumerate(self.pv_buttons):
            if i < len(buttons) and buttons[i]["label"]:
                label.config(text=buttons[i]["label"])
                label.pack(fill="x", pady=(8 if i == 0 else 4, 0))

    def _fetch_app_info(self) -> None:
        cid = self.var_client.get().strip()
        if not cid.isdigit() or cid == self.fetched_cid:
            return
        self.fetched_cid = cid
        self.lbl_appname.config(text="… suche App-Namen")

        def job():
            try:
                name, assets = fetch_app_info(cid)
            except Exception:
                name, assets = None, {}
            self.messages.put(("appinfo", (cid, name, assets)))
        threading.Thread(target=job, daemon=True).start()

    def _load_preview_image(self) -> None:
        img = self.statuses[self.current]["large_image"].strip()
        url = img if img.startswith(("https://", "http://")) else self.assets.get(img)
        self.preview_url = url
        if not url:
            self._show_image(None)
            return
        if url in self.image_cache:
            self._show_image(self.image_cache[url])
            return
        self.pv_image.config(image="", text="lädt …")

        def job():
            try:
                data = http_get(url)
            except Exception:
                data = None
            self.messages.put(("image", (url, data)))
        threading.Thread(target=job, daemon=True).start()

    def _make_photo(self, data: bytes | None):
        if not data:
            return None
        try:
            photo = tk.PhotoImage(data=base64.b64encode(data).decode())
        except tk.TclError:
            return None  # Tk kann nur PNG/GIF anzeigen
        factor = max(1, math.ceil(max(photo.width(), photo.height()) / 80))
        return photo.subsample(factor) if factor > 1 else photo

    def _show_image(self, photo) -> None:
        self.preview_photo = photo
        if photo:
            self.pv_image.config(image=photo, text="")
        else:
            self.pv_image.config(image="", text="kein Bild" if not self.preview_url else "keine\nVorschau")

    # ================================================================ Tray-Icon
    @staticmethod
    def _tray_available() -> bool:
        """Nur nachsehen, ob die Pakete installiert sind, ohne sie zu laden (spart Startzeit)."""
        from importlib.util import find_spec
        return find_spec("pystray") is not None and find_spec("PIL") is not None

    def _setup_tray(self) -> None:
        try:
            import pystray
            from PIL import Image
        except ImportError:
            return

        try:
            img = Image.open(ICON_PNG).resize((64, 64), Image.LANCZOS) if ICON_PNG.exists() else draw_icon(64)
        except Exception:
            img = draw_icon(64)
        send = self.messages.put
        def pick(key):
            return lambda icon, item: send(("pin", key))

        def is_shown(key):
            return lambda item: self.pinned == key

        def status_items():
            """Alle Status aller Profile – Klick zeigt ihn sofort an, ohne das Fenster zu öffnen."""
            items = [pystray.MenuItem("Automatisch wechseln", pick(None), checked=is_shown(None), radio=True),
                     pystray.Menu.SEPARATOR]
            for pname, statuses in self._get_saved()["profiles"].items():
                for i, s in enumerate(statuses):
                    text = f"{pname}:  {s['details'] or s['state'] or '(leer)'}"[:60]
                    items.append(pystray.MenuItem(text, pick((pname, i)), checked=is_shown((pname, i)),
                                                  radio=True))
            return items

        def session(kind, minutes):
            return lambda icon, item: send(("session", (kind, minutes)))

        def session_items():
            items = [pystray.MenuItem(f"Fokus {m} Minuten", session("focus", m)) for m in FOCUS_MINUTES]
            items.append(pystray.Menu.SEPARATOR)
            items += [pystray.MenuItem(f"Unsichtbar für {m} Minuten", session("pause", m)) for m in PAUSE_MINUTES]
            items.append(pystray.Menu.SEPARATOR)
            items.append(pystray.MenuItem("Beenden", lambda icon, item: send(("session", None)),
                                          enabled=lambda item: self.session is not None))
            return items

        menu = pystray.Menu(
            pystray.MenuItem("Fenster öffnen", lambda icon, item: send(("tray", "open")), default=True),
            pystray.MenuItem("Status anzeigen", pystray.Menu(status_items)),
            pystray.MenuItem("Fokus & Pause", pystray.Menu(session_items)),
            pystray.MenuItem("Starten / Stoppen", lambda icon, item: send(("tray", "toggle"))),
            pystray.MenuItem("Nächster Status", lambda icon, item: send(("tray", "next"))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Beenden", lambda icon, item: send(("tray", "quit"))),
        )
        try:
            self.tray = pystray.Icon("kaffee_code", img, "Kaffee & Code", menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None

    # ================================================================ Aktionen
    def save(self, quiet: bool = False) -> bool:
        cfg = self._collect()
        errors = validate(cfg)
        if errors:
            self._show_window()
            messagebox.showwarning("Bitte korrigieren", "\n".join(f"• {e}" for e in errors[:15]))
            return False
        save_config(cfg)
        with self.lock:
            self.saved_cfg = copy.deepcopy(cfg)
        if self.worker:
            self.worker.refresh_event.set()
        self._refresh_tray_menu()
        self._update_dirty()
        if not quiet:
            self._set_status("💾 Gespeichert" + (" – Discord wird gleich aktualisiert" if self.worker else ""))
        return True

    def toggle(self) -> None:
        if self.worker:
            self.worker.stop_event.set()
            self.btn_start.state(["disabled"])
            self._set_status("⏹ Wird gestoppt …")
            return
        if not self.save(quiet=True):
            return
        try:
            import pypresence  # noqa: F401
        except ImportError:
            messagebox.showerror("Fehlt", f"pypresence ist nicht installiert.\nStarte das Programm über {START_SCRIPT}.")
            return
        self.worker = PresenceWorker(self._get_saved, self.messages, self.pinned)
        self.worker.session = self.session
        self.worker.start()
        self.btn_start.config(text="■  Stoppen", style="Danger.TButton")
        self._set_status("🔄 Verbinde mit Discord …")

    def _set_pin(self, pin: tuple | None) -> None:
        self.pinned = pin
        if self.worker:
            self.worker.pinned = pin
            self.worker.refresh_event.set()
        self._refresh_list()
        self._update_pin_button()
        self._refresh_tray_menu()

    def _refresh_tray_menu(self) -> None:
        if self.tray:
            try:
                self.tray.update_menu()     # Häkchen und Status-Liste im Tray-Menü neu aufbauen
            except Exception:
                pass

    def toggle_pin(self) -> None:
        here = (self.profile, self.current)
        self._set_pin(None if self.pinned == here else here)
        if self.pinned is None:
            self._set_status("Status wechseln wieder automatisch")
        else:
            self._set_status(f"📌 Nur „{self.profile}“ Status {self.current + 1} wird angezeigt"
                             + (" – gleich bei Discord (Änderungen vorher speichern)" if self.worker else ""))

    def _update_pin_button(self) -> None:
        self.btn_pin.config(text="Lösen" if self.pinned == (self.profile, self.current) else "Anheften")

    def next_status(self) -> None:
        if not self.worker:
            self._set_status("Erst auf ▶ Starten klicken")
            return
        if self.pinned is not None:
            self._set_pin(None)
        self.worker.skip_event.set()
        self._set_status("⏭ Wechselt gleich (Discord erlaubt nur alle 15 Sekunden ein Update)")

    def create_desktop_shortcut(self) -> None:
        if not IS_WINDOWS:
            self._create_linux_shortcut()
            return
        self._create_windows_shortcut()

    def _create_linux_shortcut(self) -> None:
        """Starter im Anwendungsmenü und – falls vorhanden – auf dem Desktop."""
        import subprocess
        written = []
        try:
            apps = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
            apps.mkdir(parents=True, exist_ok=True)
            menu_entry = apps / "kaffee-code.desktop"
            menu_entry.write_text(desktop_entry(), encoding="utf-8")
            menu_entry.chmod(0o755)
            written.append("Anwendungsmenü")
            try:
                desktop = Path(subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True,
                                              text=True, timeout=5).stdout.strip())
            except (OSError, subprocess.SubprocessError):
                desktop = Path.home() / "Desktop"
            if desktop.is_dir() and desktop != Path.home():
                icon = desktop / "kaffee-code.desktop"
                icon.write_text(desktop_entry(), encoding="utf-8")
                icon.chmod(0o755)
                # GNOME: Starter als vertrauenswürdig markieren, sonst fragt es beim ersten Start
                subprocess.run(["gio", "set", str(icon), "metadata::trusted", "true"],
                               capture_output=True, timeout=5)
                written.append("Desktop")
        except (OSError, subprocess.SubprocessError) as e:
            if not written:
                messagebox.showerror("Verknüpfung", f"Der Starter konnte nicht erstellt werden:\n{e}")
                return
        self._set_status(f"✓ Starter „Kaffee & Code“ angelegt: {' und '.join(written)}")

    def _create_windows_shortcut(self) -> None:
        """Legt „Kaffee & Code.lnk“ auf dem Desktop an (über Windows' eigenes WScript.Shell)."""
        exe = gui_python()

        def ps(text) -> str:            # Text sicher in PowerShell-Hochkommas einbetten
            return "'" + str(text).replace("'", "''") + "'"

        script = (
            "$d = [Environment]::GetFolderPath('Desktop'); "
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Kaffee & Code.lnk')); "
            f"$s.TargetPath = {ps(exe)}; "
            f"$s.Arguments = {ps(chr(34) + str(Path(__file__).resolve()) + chr(34))}; "
            f"$s.WorkingDirectory = {ps(APP_DIR)}; "
            + (f"$s.IconLocation = {ps(ICON_ICO)}; " if ICON_ICO.exists() else "") +
            "$s.Description = 'Discord-Aktivität'; $s.Save()"
        )
        try:
            import subprocess
            result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                                    capture_output=True, text=True, timeout=20,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ok = result.returncode == 0
            detail = result.stderr.strip()
        except (OSError, subprocess.SubprocessError) as e:
            ok, detail = False, str(e)
        if ok:
            self._set_status("✓ Verknüpfung „Kaffee & Code“ liegt jetzt auf dem Desktop")
        else:
            messagebox.showerror("Verknüpfung", f"Die Verknüpfung konnte nicht erstellt werden.\n\n{detail[:400]}")

    # ---------- Fokus-Timer und Pause
    def start_session(self, kind: str, minutes: int) -> None:
        self.session = {"kind": kind, "until": time.time() + minutes * 60}
        until = datetime.fromtimestamp(self.session["until"]).strftime("%H:%M")
        text = f"🎯 Fokus bis {until}" if kind == "focus" else f"⏸ Unsichtbar bis {until}"
        if self.worker:
            self.worker.session = self.session
            self.worker.refresh_event.set()
            self._set_status(text + " – Discord übernimmt es gleich")
        else:
            self.toggle()           # verbinden; der neue Worker übernimmt self.session
        self.btn_session.config(text="Fokus aktiv" if kind == "focus" else "Unsichtbar")
        self._refresh_tray_menu()

    def end_session(self) -> None:
        if not self.session:
            self._set_status("Kein Fokus-Timer und keine Pause aktiv")
            return
        self.session = None
        if self.worker:
            self.worker.session = None
            self.worker.refresh_event.set()
        self.btn_session.config(text="Fokus & Pause")
        self._set_status("Fokus/Pause beendet – normale Anzeige kommt gleich zurück")
        self._refresh_tray_menu()

    def _notify(self, text: str) -> None:
        """Benachrichtigung über das Tray-Symbol (Windows: unten rechts)."""
        if self.tray and self.var_notify.get():
            try:
                self.tray.notify(text, "Kaffee & Code")
            except Exception:
                pass

    def show_now(self, _event=None) -> None:
        """Doppelklick: diesen Status sofort anzeigen (anheften) und ggf. verbinden."""
        here = (self.profile, self.current)
        if self.pinned != here:
            self._set_pin(here)
        if self.worker:
            self._set_status(f"📌 „{self.statuses[self.current]['details'] or 'Status'}“ wird gleich angezeigt")
        else:
            self.toggle()

    def _toggle_autostart(self) -> None:
        enabled = self.var_autostart.get()
        try:
            set_autostart(enabled)
        except OSError as e:
            messagebox.showerror("Autostart", f"Konnte den Autostart nicht ändern:\n{e}")
            self.var_autostart.set(STARTUP_FILE.exists())
            return
        self._set_status("✅ Startet ab jetzt mit Windows und verbindet sich automatisch" if enabled
                         else "Autostart ausgeschaltet")

    def _poll_messages(self) -> None:
        try:
            while True:
                kind, data = self.messages.get_nowait()
                if kind == "log":
                    self._set_status(data)
                elif kind == "showing":
                    self.active = data
                    self._refresh_list()
                elif kind == "stopped":
                    self.worker = None
                    self.active = None
                    self._refresh_list()
                    self.btn_start.state(["!disabled"])
                    self.btn_start.config(text="▶  Starten", style="Accent.TButton")
                    if not self.var_status.get().startswith("❌"):
                        self._set_status("Gestoppt")
                elif kind == "appinfo":
                    cid, name, assets = data
                    if cid == self.var_client.get().strip():
                        self.app_name = name or ""
                        self.assets = assets
                        for box in self.image_boxes:        # Bild-Auswahl füllen
                            box.config(values=sorted(assets))
                        self.lbl_appname.config(text=f"→ Anzeigename: „{name}“" if name
                                                else "→ App nicht gefunden (ID prüfen)")
                        self._update_preview()
                        self._load_preview_image()
                elif kind == "image":
                    url, raw = data
                    photo = self._make_photo(raw)
                    self.image_cache[url] = photo
                    if url == self.preview_url:
                        self._show_image(photo)
                elif kind == "tray":
                    {"open": self._show_window, "toggle": self.toggle,
                     "next": self.next_status, "quit": self.quit_app}[data]()
                elif kind == "session":                 # Fokus/Pause aus dem Tray-Menü
                    if data:
                        self.start_session(*data)
                    else:
                        self.end_session()
                elif kind == "session_end":
                    self.session = None
                    self.btn_session.config(text="Fokus & Pause")
                    self._refresh_tray_menu()
                    self._notify("Fokus-Zeit ist vorbei – Zeit für eine Pause ☕" if data == "focus"
                                 else "Pause vorbei – deine Aktivität ist wieder sichtbar")
                elif kind == "notify":
                    self._notify(data)
                elif kind == "pin":                     # Auswahl im Tray-Menü
                    self._set_pin(data)
                    if data and not self.worker:
                        self.toggle()
                    elif self.worker:
                        self._set_status("Wird gleich angezeigt" if data else "Status wechseln wieder automatisch")
        except queue.Empty:
            pass
        self.after(200, self._poll_messages)

    def on_close(self) -> None:
        if self.tray and self.var_tray.get():
            self.withdraw()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                try:
                    self.tray.notify("Läuft unten rechts weiter. Rechtsklick auf das Symbol für Optionen.",
                                     "Kaffee & Code")
                except Exception:
                    pass
            return
        self.quit_app()

    def quit_app(self) -> None:
        if self._collect() != self._get_saved():
            self._show_window()
            answer = messagebox.askyesnocancel("Beenden", "Änderungen speichern?")
            if answer is None or (answer and not self.save(quiet=True)):
                return
        if self.worker:
            self.worker.stop_event.set()
            self.worker.join(timeout=3)  # Status bei Discord sauber entfernen
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.destroy()


def log_exception(exc_type, exc, tb, where: str = "") -> None:
    """Jeden Fehler mit Uhrzeit an fehler.log anhängen (ohne Konsole sieht man sie sonst nie)."""
    try:
        with ERROR_LOG.open("a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} {where} =====\n")
            f.write("".join(traceback.format_exception(exc_type, exc, tb)))
    except OSError:
        pass


_instance_lock = None     # hält Mutex/Sperrdatei, solange das Programm läuft


def single_instance() -> bool:
    """True, wenn noch keine andere Instanz läuft. Verhindert, dass ein altes Programm im Tray weiterläuft."""
    global _instance_lock
    try:
        if IS_WINDOWS:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            _instance_lock = kernel32.CreateMutexW(None, False, "KaffeeCode.DiscordPresence")
            return ctypes.get_last_error() != 183      # ERROR_ALREADY_EXISTS
        import fcntl
        _instance_lock = open(APP_DIR / ".lock", "w")
        fcntl.flock(_instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    except Exception:
        return True          # im Zweifel lieber starten


def main() -> None:
    sys.excepthook = lambda t, e, tb: log_exception(t, e, tb, "Programm")
    threading.excepthook = lambda a: log_exception(a.exc_type, a.exc_value, a.exc_traceback, "Thread")
    tk.Tk.report_callback_exception = lambda self, t, e, tb: log_exception(t, e, tb, "Fenster")
    if IS_WINDOWS:
        # Eigene App-Kennung: sonst zeigt die Taskleiste das Python-Logo statt unseres Icons
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KaffeeCode.DiscordPresence")
        except Exception:
            pass
    if not single_instance():
        native_messagebox.showinfo(
            "Kaffee & Code läuft schon",
            "Das Programm läuft bereits im Hintergrund (Symbol unten rechts in der Taskleiste).\n\n"
            "Doppelklick auf das Symbol öffnet das Fenster.\n"
            "Nach einem Update: Rechtsklick aufs Symbol → Beenden, dann neu starten.")
        return
    try:
        App().mainloop()
    except Exception:
        log_exception(*sys.exc_info(), "Start")
        native_messagebox.showerror("Fehler", f"Das Programm ist abgestürzt.\nDetails stehen in:\n{ERROR_LOG}")


if __name__ == "__main__":
    main()
