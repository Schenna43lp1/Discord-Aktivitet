"""Erzeugt icon.png und icon.ico neu (Doppelklick oder: python make_icon.py)."""
import rpc

for f in (rpc.ICON_PNG, rpc.ICON_ICO):
    f.unlink(missing_ok=True)          # immer frisch zeichnen
print("Icon erstellt." if rpc.ensure_icon_files() else "Fehler – Details in fehler.log")
