#!/usr/bin/env python3
"""Edit journal: every REAPER save (Backups/<project>-*.rpp-bak + the live .RPP) diffed against the save before it.

    python3 -I _assistant/jurnal_edit.py                         # process new saves, write jurnal_edit.json + .md
    python3 -I _assistant/jurnal_edit.py --check                 # exit 1 if a save is not in the journal yet
    python3 -I _assistant/jurnal_edit.py --map ID=#4 ID=- ID=mix # map changes to revision items

Map values: '#N' = revision item N, '-' = not an item (spontaneous edit), 'mix' = mix adjustment.
Single source: _assistant/jurnal_edit.json. jurnal_edit.md is built from it (do not edit).
Needs REAPER's timestamped backups: Preferences > Project > Backups, "Timestamp backup", folder "Backups".
"""
import glob, json, os, re, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config, rpp_diff

rpp_diff.FPS = config.FPS
J = os.path.join(config.ASSIST, "jurnal_edit.json")
MD = os.path.join(config.ASSIST, "jurnal_edit.md")
STEM = os.path.splitext(os.path.basename(config.RPP))[0]


def saves():
    out = []
    for p in glob.glob(os.path.join(config.BACKUPS, glob.escape(STEM) + "-*.rpp-bak")):
        m = re.search(r"(\d{4}-\d\d-\d\d)_(\d\d)(\d\d)(\d\d)\.rpp-bak$", p)
        if m:
            out.append(("%s %s:%s:%s" % m.groups(), os.path.basename(p), p))
    out.sort()
    t = datetime.datetime.fromtimestamp(os.path.getmtime(config.RPP)).strftime("%Y-%m-%d %H:%M:%S")
    if not out or t > out[-1][0]:
        out.append((t, "RPP " + t, config.RPP))
    return out


def load():
    if os.path.exists(J):
        return json.load(open(J, encoding="utf-8"))
    sv = [s for s in saves() if not s[1].startswith("RPP ")]
    assert sv, "jurnal: belum ada backup bertanggal di %s (nyalakan Timestamp backup di REAPER)" % config.BACKUPS
    return {"_aturan": "SSOT edit manual. Dibangun oleh jurnal_edit.py; 'map' diisi lewat --map (#N = butir revisi, '-' = spontan, 'mix' = mix, null = belum dipetakan).",
            "last": sv[-1][1], "ditinjau_sampai": sv[-1][0], "saves": []}


def render(j):
    L = ["# Jurnal edit manual (REAPER)", "",
         "Dibangun dari `jurnal_edit.json` oleh `jurnal_edit.py`. Jangan diedit. Satu blok per save; TC cara REAPER (frame dipotong).",
         "Baris: `ID` TC | track (#nomor track di REAPER) | perubahan · **pemetaan** (#N = butir revisi, - = spontan, mix, ? = belum).", ""]
    for s in reversed(j["saves"]):
        L.append("## %s · %s" % (s["t"], s["src"]))
        for c in s["changes"]:
            L.append("- `%s` %s | %s | %s · **%s**" % (c["id"], c["tc"], c["track"], c["what"], c["map"] or "?"))
        L.append("")
    return "\n".join(L)


def process(j):
    sv = saves()
    names = [n for _, n, _ in sv]
    assert j["last"] in names, "jurnal: save terakhir '%s' tidak ditemukan di %s" % (j["last"], config.BACKUPS)
    new = 0
    for i in range(names.index(j["last"]) + 1, len(sv)):
        prev, cur = sv[i - 1], sv[i]
        rows = rpp_diff.diff(prev[2], cur[2])
        if rows:
            sid = cur[0].replace("-", "").replace(":", "").replace(" ", "-")
            j["saves"].append({"t": cur[0], "src": cur[1], "changes": [
                {"id": "%s-%d" % (sid, k + 1), "tc": rpp_diff.tc(s) if s else "track", "track": t, "what": w, "map": None}
                for k, (s, t, w) in enumerate(rows)]})
            new += 1
        if not cur[1].startswith("RPP "):
            j["last"] = cur[1]
    return new


def check(j):
    import copy
    j2 = copy.deepcopy(j)
    j2["saves"] = [s for s in j2["saves"] if not s["src"].startswith("RPP ")]
    process(j2)
    strip = lambda js: [(s["src"], [(c["id"], c["what"]) for c in s["changes"]]) for s in js["saves"]]
    if strip(j2) != strip(j) or j2["last"] != j["last"]:
        sys.exit("jurnal: ada save REAPER yang belum dicatat; jalankan python3 -I _assistant/jurnal_edit.py")
    print("jurnal: ok")


def apply_map(j):
    pairs = dict(a.split("=", 1) for a in sys.argv[sys.argv.index("--map") + 1:])
    hit = 0
    for s in j["saves"]:
        for c in s["changes"]:
            if c["id"] in pairs:
                c["map"] = pairs[c["id"]]
                hit += 1
    if hit != len(pairs):
        sys.exit("jurnal: %d dari %d ID tidak ditemukan" % (len(pairs) - hit, len(pairs)))


def update(j):
    # the live .RPP entry is re-diffed against the newest backup each run; keep its mappings
    old = {c["id"]: c["map"] for s in j["saves"] for c in s["changes"]}
    j["saves"] = [s for s in j["saves"] if not s["src"].startswith("RPP ")]
    new = process(j)
    for s in j["saves"]:
        for c in s["changes"]:
            if c["map"] is None and old.get(c["id"]):
                c["map"] = old[c["id"]]
    print("jurnal: %d save dengan perubahan dicatat" % new)


def main():
    flags = [a for a in sys.argv[1:] if a.startswith("-")]
    if any(f not in ("--check", "--map") for f in flags):
        sys.exit(__doc__)
    j = load()
    if "--check" in sys.argv:
        check(j)
    else:
        if "--map" in sys.argv:
            apply_map(j)
        else:
            update(j)
        json.dump(j, open(J, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        open(MD, "w", encoding="utf-8").write(render(j))


if __name__ == "__main__":
    main()
