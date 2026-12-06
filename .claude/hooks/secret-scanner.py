#!/usr/bin/env python3
"""PreToolUse-Hook für Bash: blockiert Befehle, die Geheimnisse enthalten oder ausgeben.

Claude Code übergibt den Tool-Aufruf als JSON auf stdin.
Exit 0 = erlauben, Exit 2 = blockieren (die Meldung auf stderr bekommt Claude zu sehen).
"""
import json
import re
import sys

# Bekannte Formen echter Zugangsdaten
SECRET_PATTERNS = [
    ("Anthropic-API-Key", r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    ("OpenAI-API-Key", r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}"),
    ("GitHub-Token", r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}|\bgithub_pat_[A-Za-z0-9_]{60,}"),
    ("AWS-Access-Key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Google-API-Key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Slack-Token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("Discord-Bot/User-Token", r"\b[MNO][A-Za-z0-9_\-]{23,27}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,40}\b"),
    ("Discord-Webhook", r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_\-]{30,}"),
    ("Stripe-Key", r"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}"),
    ("Privater Schlüssel", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ("JWT", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    ("Passwort in URL", r"[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s@]{3,}@"),
]

# Befehle, die den Inhalt von Geheimnis-Dateien ausgeben würden
READ_SECRET_FILE = re.compile(
    r"\b(?:cat|type|bat|less|more|head|tail|Get-Content|gc|xxd|strings)\b[^|;&\n]*"
    r"(?:\.env\b(?!\.example|\.sample|\.template)|id_rsa\b|id_ed25519\b|\.pem\b|credentials\.json\b)",
    re.IGNORECASE,
)


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0        # unlesbare Eingabe: nichts zu prüfen

    if data.get("tool_name") != "Bash":
        return 0
    command = str((data.get("tool_input") or {}).get("command", ""))

    for name, pattern in SECRET_PATTERNS:
        if re.search(pattern, command):
            print(f"Blockiert vom Secret-Scanner: Der Befehl enthält offenbar ein Geheimnis ({name}). "
                  "Geheimnisse nicht in Befehle schreiben, sondern aus einer Umgebungsvariable oder Datei lesen.",
                  file=sys.stderr)
            return 2

    if READ_SECRET_FILE.search(command):
        print("Blockiert vom Secret-Scanner: Der Befehl würde eine Datei mit Zugangsdaten ausgeben "
              "(.env, privater Schlüssel o. Ä.). Nur prüfen, ob ein Wert existiert, nie den Inhalt anzeigen.",
              file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
