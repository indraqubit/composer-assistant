"""Project config for the composer-assistant tools: <project>/assistant.json.

The project root is the nearest folder, from this script's folder upward, that holds assistant.json.
Keys (see template/assistant.json):
  rpp        file name of the REAPER project, relative to the root (required)
  backups    REAPER backup folder, relative to the root (default "Backups")
  fps        frame rate for timecodes (default 24); REAPER display, frames truncated
  report     {"title": ..., "forbidden": [regex, ...]}: clean report for people outside the team
"""
import json, os, sys

NAME = "assistant.json"


def root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.exists(os.path.join(d, NAME)):
            return d
        up = os.path.dirname(d)
        if up == d:
            sys.exit("config: %s tidak ditemukan di folder ini atau di atasnya" % NAME)
        d = up


ROOT = root()
CFG = json.load(open(os.path.join(ROOT, NAME), encoding="utf-8"))
assert CFG.get("rpp"), "config: assistant.json butuh kunci 'rpp' (nama file .RPP)"
RPP = os.path.join(ROOT, CFG["rpp"])
BACKUPS = os.path.join(ROOT, CFG.get("backups", "Backups"))
FPS = int(round(float(CFG.get("fps", 24))))
ASSIST = os.path.join(ROOT, "_assistant")
REPORT = CFG.get("report", {})
