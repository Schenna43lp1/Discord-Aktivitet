# ☕ Kaffee & Code – Discord-Aktivität

Ein kleines Windows-Programm, das deine eigene **Discord-Aktivität** (Rich Presence) auf deinem Profil anzeigt,
zum Beispiel „Spielt **Kaffee & Code** · Am Coden · seit 14:02“.

Es ist **kein Bot** und braucht **keinen Token**. Das Programm spricht nur mit der Discord-App auf deinem PC,
das ist von Discord ausdrücklich erlaubt.

---

## Voraussetzungen

- Windows 10 oder 11 **oder** Linux mit Desktop (siehe [Linux](#linux))
- [Python 3.11+](https://www.python.org/downloads/) (getestet wird mit Python 3.14)
- Die **Discord-Desktop-App** muss laufen (Browser-Discord funktioniert nicht)
- In Discord: *Einstellungen → Aktivitätsprivatsphäre → „Aktivitätsstatus teilen“* ist eingeschaltet

## Einrichtung (einmalig)

1. Öffne das [Discord Developer Portal](https://discord.com/developers/applications) und klicke **New Application**.
2. Gib ihr den Namen, der auf deinem Profil stehen soll (z. B. `Kaffee & Code`). Der Name erscheint als „Spielt **…**“.
3. Kopiere unter **General Information** die **Application ID**.
4. *Optional:* Lade unter **Rich Presence → Art Assets** Bilder hoch. Du kannst stattdessen auch direkt
   Bild-URLs (`https://…`) verwenden.

## Starten

Doppelklick auf **`start.bat`**.

Beim ersten Start werden die nötigen Pakete automatisch installiert. Danach öffnet sich das Fenster:

1. Oben erscheint ein **Einrichtungs-Hinweis**: Application ID dort einfügen. Der Hinweis verschwindet danach von selbst.
2. Links einen Status markieren und rechts im Tab **✎ Status** Text, Bilder und Buttons eintragen.
3. Unten **▶ Starten** klicken. Fertig.

Ab dem zweiten Start verbindet sich das Programm **von selbst** mit Discord, ohne Klick auf *Starten*.

**Noch schneller:**
- **Doppelklick** auf einen Status in der Liste: Er wird sofort auf Discord angezeigt.
- **Rechtsklick aufs Tray-Symbol → Status anzeigen**: Status wechseln, ohne das Fenster zu öffnen.
- *Einstellungen → Verknüpfung auf dem Desktop erstellen*: Danach reicht ein Doppelklick auf dem Desktop.

Änderungen werden **automatisch gespeichert** (abschaltbar unter *Einstellungen*).
Fährst du mit der Maus über einen Button, erscheint eine kurze Erklärung. **? Hilfe** oben rechts öffnet diese Anleitung.

### Aufbau des Fensters

| Bereich | Inhalt |
|---|---|
| **Links** | Profil wählen und die Status dieses Profils (▶ = wird gerade angezeigt, 📌 = angeheftet) |
| **Tab ✎ Status** | Den markierten Status bearbeiten: Text · Bilder · Buttons |
| **Tab Anzeige** | Application ID, Aktivitätsart, Wechselzeit, Reihenfolge, Timer, mit Erklärungen |
| **Tab Automatik** | AFK, Programm-Erkennung, Zeitplan |
| **Tab Einstellungen** | Automatisch speichern, Infobereich, Autostart, Import/Export |
| **Rechts** | Live-Vorschau, wie andere dein Profil sehen |
| **Unten** | Status-Punkt (grün = läuft) und die Buttons Fokus & Pause · Anheften · Nächster · Speichern · Starten |

### Linux

```bash
chmod +x start.sh     # nur beim ersten Mal
./start.sh
```

`start.sh` prüft Python und Tkinter, legt beim ersten Start eine eigene Umgebung in `.venv` an und installiert dort die Pakete.
Fehlt etwas, nennt es den passenden Installationsbefehl für Debian/Ubuntu, Fedora und Arch.

Unterschiede zu Windows:

| Funktion | Linux |
|---|---|
| Desktop-Verknüpfung | Legt einen Starter im **Anwendungsmenü** und auf dem Desktop an |
| Mit Windows starten | Heißt hier: Autostart über `~/.config/autostart` |
| AFK-Erkennung | Braucht `xprintidle` (`sudo apt install xprintidle`), funktioniert nur unter **X11**, nicht unter Wayland |
| Programm-Erkennung | Programmnamen ohne `.exe`, z. B. `code`, `spotify`, `steam` |
| Infobereich-Symbol | Braucht eine Taskleiste mit Tray-Unterstützung (bei GNOME z. B. die Erweiterung „AppIndicator“) |
| Discord als Flatpak/Snap | Kann die Verbindung verhindern, weil Discord dann abgeschottet läuft. Die normale `.deb`/`.rpm`/AUR-Version funktioniert am zuverlässigsten |

---

## Funktionen

| Bereich | Was es kann |
|---|---|
| **Status** | Obere und untere Zeile, großes und kleines Bild mit Hover-Text, bis zu 2 Buttons mit Links |
| **Aktivitätsart** | Spielt · Hört · Schaut · Tritt an in |
| **Timer** | Kein Timer · seit Programmstart · seit Statuswechsel · Countdown bis zum nächsten Wechsel |
| **Wechsel** | Mehrere Status der Reihe nach oder zufällig, Intervall frei wählbar (mind. 15 Sekunden) |
| **Profile** | Mehrere Status-Sets, z. B. „Arbeit“, „Freizeit“, „Zocken“ |
| **Zeitplan** | Profil automatisch nach Wochentag und Uhrzeit (auch über Mitternacht, z. B. 22:00–02:00) |
| **Programm-Erkennung** | Profil automatisch, wenn ein Programm läuft, z. B. `Code.exe` → „Coden“ |
| **AFK** | Nach X Minuten ohne Maus/Tastatur: Aktivität ausblenden oder ein AFK-Profil zeigen |
| **Anheften / Nächster** | Einen Status festhalten oder sofort zum nächsten springen |
| **Platzhalter** | `{uhrzeit}` `{datum}` `{wochentag}` `{profil}` `{programm}` in jedem Text (`{programm}` = von der Programm-Erkennung gefundenes Programm) |
| **Fokus-Timer** | 25 oder 50 Minuten „Im Fokus 🎯“ mit Countdown auf Discord; Text unter *Einstellungen* änderbar |
| **Unsichtbar-Pause** | Aktivität für 15, 30 oder 60 Minuten ausblenden, danach geht es automatisch weiter |
| **Benachrichtigungen** | Meldung, wenn Fokus oder Pause vorbei sind oder die Discord-Verbindung abreißt |
| **Bild-Auswahl** | Die Bild-Felder zeigen per Pfeil deine im Developer Portal hochgeladenen Bilder |
| **Vorlagen** | 9 fertige Status zum Anklicken |
| **Import / Export** | Profile als `.json` sichern oder mit Freunden teilen |
| **Live-Vorschau** | Zeigt ungefähr, wie andere dein Profil sehen, inkl. App-Name und Bild |
| **Infobereich** | Läuft nach dem Schließen unten rechts weiter (Rechtsklick aufs Symbol für Optionen) |
| **Autostart** | Startet mit Windows, minimiert, und verbindet sich automatisch |
| **Design** | Durchgehend dunkel, inkl. Titelleiste und Dialogen; überall scrollbar |

### Welcher Status wird gezeigt?

Wenn mehrere Regeln gleichzeitig passen, gilt diese Reihenfolge:

```
🎯 Fokus / ⏸ Pause  ›  📌 Angeheftet  ›  AFK  ›  Programm-Erkennung  ›  Zeitplan  ›  im Fenster ausgewähltes Profil
```

Das Programm prüft alle 5 Sekunden, ob sich etwas geändert hat.

### Platzhalter

Platzhalter werden beim Anzeigen durch den aktuellen Wert ersetzt. Sie funktionieren in der **oberen und unteren Zeile**
und in den **Texten der Bilder** (beim Drüberfahren), nicht in Buttons.

| Platzhalter | Wird zu | Beispiel |
|---|---|---|
| `{uhrzeit}` | aktuelle Uhrzeit | `14:05` |
| `{datum}` | heutiges Datum | `06.12.2026` |
| `{wochentag}` | heutiger Wochentag | `Sonntag` |
| `{profil}` | Name des gerade aktiven Profils | `Arbeit` |
| `{programm}` | Programm, das die **Programm-Erkennung** gefunden hat, ohne `.exe` | `Code` |

Beispiele:

```
Am Coden seit {uhrzeit}          →  Am Coden seit 14:05
{wochentag}, {datum}             →  Sonntag, 06.12.2026
Arbeitet in {programm}           →  Arbeitet in Code
Profil: {profil}                 →  Profil: Arbeit
```

Gut zu wissen:
- Der Wert gilt ab dem **letzten Statuswechsel**. `{uhrzeit}` läuft also nicht live mit, dafür gibt es den Timer.
- `{programm}` ist nur gefüllt, wenn unter *Automatik → Programm-Erkennung* eine Regel greift. Sonst ist es leer.
  Bleibt dadurch eine Zeile leer oder fast leer, lässt das Programm sie weg, statt Discord einen Fehler zu schicken.
- Die Live-Vorschau zeigt für `{programm}` das erste Programm aus deinen Regeln (oder `Code`).

### Tastenkürzel

| Kürzel | Aktion |
|---|---|
| `Strg + S` | Speichern |
| `Strg + N` | Neuer Status |

Ein **●** im Fenstertitel bedeutet: Es gibt ungespeicherte Änderungen. Discord übernimmt Änderungen erst nach dem Speichern.

---

## Dateien

| Datei | Zweck |
|---|---|
| `start.bat` | **Windows:** Startet das Programm, installiert fehlende Pakete und prüft den Code vorab |
| `start.sh` | **Linux:** dasselbe, mit eigener Python-Umgebung in `.venv` |
| `rpc.py` | Das Programm selbst |
| `config.json` | Deine Einstellungen (wird vom Programm geschrieben, Bearbeiten von Hand ist nicht nötig) |
| `requirements.txt` | Benötigte Pakete: `pypresence`, `psutil`, `pystray`, `Pillow` |
| `fehler.log` | Entsteht nur bei Fehlern, mit Uhrzeit und Ort des Fehlers |
| `icon.svg` | Das App-Icon als Vektorgrafik (zum Ansehen oder Bearbeiten) |
| `icon.png` / `icon.ico` | Werden beim ersten Start aus demselben Motiv erzeugt; für Fenster, Taskleiste, Tray und Verknüpfung |

---

## Hilfe bei Problemen

**„Python wurde nicht gefunden“**
Python von python.org installieren und beim Setup den Haken bei *„Add python.exe to PATH“* setzen.

**Auf dem Profil steht ein falscher Name (z. B. ein alter App-Name)**
Der angezeigte Name ist der Name der Application im Developer Portal. Dort umbenennen und speichern.
Danach Discord **komplett** beenden (Rechtsklick aufs Discord-Symbol unten rechts → *Discord beenden*) und neu starten.

**Es wird keine Aktivität angezeigt**
- Läuft die Discord-**Desktop**-App?
- Ist „Aktivitätsstatus teilen“ in Discord eingeschaltet?
- Steht unten im Programm ein grüner Punkt? Gelb heißt „verbindet / Warnung“, rot heißt „Fehler“.

**Das Bild erscheint nicht**
Die URL muss öffentlich erreichbar sein und direkt auf ein Bild zeigen. Teste sie im Browser.
In der Vorschau können nur PNG und GIF angezeigt werden; Discord selbst kann auch JPG.

**Meine Buttons sind nicht zu sehen**
Das ist normal: Discord zeigt dir deine eigenen Buttons nicht an. Andere sehen sie.

**Das Programm schließt sich sofort oder stürzt ab**
Schau in `fehler.log`. Für die vollständige Meldung kannst du das Programm auch mit sichtbarer Konsole starten:

```
"%LOCALAPPDATA%\Programs\Python\Python314\python.exe" rpc.py
```

---

## Hinweise

- Discord erlaubt höchstens **ein Update alle 15 Sekunden**. Kürzere Wechsel sind nicht möglich.
- Textfelder brauchen 2 bis 128 Zeichen, Button-Texte höchstens 32 Zeichen.
- Verwende fremde Logos oder Markennamen nur, wenn du sie nutzen darfst.
