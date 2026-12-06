#!/usr/bin/env bash
# Kaffee & Code – Start unter Linux
# Einmalig ausführbar machen:  chmod +x start.sh   danach:  ./start.sh
# (oder ohne chmod:  bash start.sh)

set -u
cd "$(dirname "$(readlink -f "$0")")" || exit 1

fail() {
    echo
    echo "❌ $1"
    # Bei Doppelklick im Dateimanager das Fenster offen halten
    if [ -t 0 ]; then read -r -p "Enter zum Schließen …" _; fi
    exit 1
}

# 1) Python 3.10+ suchen
PY=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        PY="$candidate"
        break
    fi
done
[ -n "$PY" ] || fail "Python 3.10 oder neuer fehlt.
   Debian/Ubuntu/Mint:  sudo apt install python3 python3-venv python3-tk
   Fedora:              sudo dnf install python3 python3-tkinter
   Arch/Manjaro:        sudo pacman -S python tk"

# 2) Tkinter (Fenster-Bibliothek) ist bei vielen Distributionen ein eigenes Paket
"$PY" -c 'import tkinter' 2>/dev/null || fail "Tkinter fehlt (wird für das Fenster gebraucht).
   Debian/Ubuntu/Mint:  sudo apt install python3-tk
   Fedora:              sudo dnf install python3-tkinter
   Arch/Manjaro:        sudo pacman -S tk"

# 3) Eigene Umgebung in .venv – neuere Distributionen verbieten pip install ins System-Python
if [ ! -x .venv/bin/python ]; then
    echo "Richte einmalig eine eigene Python-Umgebung ein (.venv) …"
    "$PY" -m venv .venv || fail "Konnte .venv nicht anlegen.
   Debian/Ubuntu/Mint:  sudo apt install python3-venv"
fi
VPY=.venv/bin/python

# 4) Pakete nur installieren, wenn eins fehlt (spart bei jedem weiteren Start Zeit)
if ! "$VPY" -c 'import pypresence, psutil, pystray, PIL' 2>/dev/null; then
    echo "Installiere fehlende Pakete …"
    "$VPY" -m pip install -q --disable-pip-version-check -r requirements.txt ||
        fail "Installation der Pakete fehlgeschlagen (Internetverbindung?)."
fi

# 5) Code vorab prüfen – sonst schließt sich das Programm bei einem Tippfehler still
"$VPY" -m py_compile rpc.py || fail "rpc.py enthält einen Fehler (siehe oben). Bitte die Meldung an Claude schicken."

# Hinweise zu optionalen Funktionen
command -v xprintidle >/dev/null 2>&1 ||
    echo "ℹ  Für die AFK-Erkennung bitte „xprintidle“ installieren (z. B. sudo apt install xprintidle). Nur X11, nicht Wayland."

# Icon erzeugen, falls es fehlt
[ -f icon.png ] || "$VPY" -c 'import rpc, sys; sys.exit(0 if rpc.ensure_icon_files() else 1)' ||
    echo "Hinweis: Icon konnte nicht erstellt werden, Details in fehler.log."

# 6) Starten – im Hintergrund, damit das Terminal geschlossen werden kann
nohup "$VPY" rpc.py >/dev/null 2>&1 &
echo "✓ Kaffee & Code läuft. Fehler landen in fehler.log."
