#!/usr/bin/env python3
"""Revision page + clean progress report, both built from _assistant/revisi/revisi.json (single source).

    python3 -I _assistant/revisi.py           # write revisi.html and laporan.html
    python3 -I _assistant/revisi.py --check   # exit 1 if either page is not what a build gives

revisi.html (for the composer): open count, ONE question about unmapped edits from the edit journal,
done list with timecodes, full table with internal notes.
laporan.html (for art director / producer): items, status, timecodes. No internal notes; any text
matching assistant.json report.forbidden makes the build fail.
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

DIR = os.path.join(config.ASSIST, "revisi")
JSON_P = os.path.join(DIR, "revisi.json")
PAGE_P = os.path.join(DIR, "revisi.html")
REP_P = os.path.join(DIR, "laporan.html")
JURNAL_P = os.path.join(config.ASSIST, "jurnal_edit.json")
TC_RE = re.compile(r"^\d\d:\d\d:\d\d:\d\d–\d\d:\d\d:\d\d:\d\d$")
STATUS = {"selesai": "Selesai", "bisa": "Bisa sekarang", "bahan": "Butuh bahan", "lock": "Tunggu picture lock"}
MIX = re.compile(r"^(fader |automation |FX ditambah|FX dihapus|FX .*(bypass|aktif lagi))")

CSS = """:root{--bg:#ffffff;--ink:#16181d;--muted:#5b616c;--line:#d6d9df;--done:#0f766e;--done-soft:#d9f1ee;--open:#9a5b06;--open-soft:#fbead0;--wait:#5b616c;--wait-soft:#e5e7eb;--accent:#4338ca}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#121418;--ink:#e8eaee;--muted:#9aa1ad;--line:#2b303a;--done:#5ad1c4;--done-soft:#12312e;--open:#f0b35b;--open-soft:#3a2a10;--wait:#9aa1ad;--wait-soft:#262a33;--accent:#9b95ff;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#121418;--ink:#e8eaee;--muted:#9aa1ad;--line:#2b303a;--done:#5ad1c4;--done-soft:#12312e;--open:#f0b35b;--open-soft:#3a2a10;--wait:#9aa1ad;--wait-soft:#262a33;--accent:#9b95ff;color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px max(16px,5vw)}
.wrap{max-width:960px;margin:0 auto}
h1{font-size:34px;line-height:1.1;letter-spacing:-.02em;margin:0 0 4px}
h2{font-size:19px;margin:28px 0 10px;padding-left:10px;border-left:4px solid var(--accent)}
.lede{color:var(--muted);margin:0}
.big{font-size:44px;font-weight:600;line-height:1;margin:20px 0 8px}.big small{font-size:16px;font-weight:400;color:var(--muted);margin-left:6px}
.cells{display:grid;grid-template-columns:repeat(auto-fill,minmax(30px,1fr));gap:5px;margin:12px 0}
.cell{aspect-ratio:1;border-radius:4px;display:grid;place-items:center;font:600 12px ui-monospace,Menlo,monospace}
.s-selesai{background:var(--done);color:var(--bg)}.s-bisa{background:var(--open-soft);color:var(--open)}.s-bahan,.s-lock{background:var(--wait-soft);color:var(--wait)}
.ask{border:1px solid var(--line);border-radius:6px;padding:14px 16px}.ask p{margin:0 0 6px}.ask .sub{color:var(--muted);font-size:14px;margin:0}
ul.done{list-style:none;padding:0;margin:0}ul.done li{padding:6px 0;border-top:1px solid var(--line)}ul.done li:first-child{border-top:0}
.no{font:600 13px ui-monospace,Menlo,monospace;color:var(--muted);margin-right:6px}.tc{font:13px ui-monospace,Menlo,monospace;color:var(--done);margin-left:6px}
.tbl{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px}th,td{text-align:left;padding:7px 8px;border-top:1px solid var(--line);vertical-align:top}th{font-size:13px;color:var(--muted);font-weight:600}
.st{font-size:13px;font-weight:600;padding:2px 9px;border-radius:999px;white-space:nowrap}
.st.selesai{background:var(--done-soft);color:var(--done)}.st.bisa{background:var(--open-soft);color:var(--open)}.st.bahan,.st.lock{background:var(--wait-soft);color:var(--wait)}
td.mono{font:13px ui-monospace,Menlo,monospace;white-space:nowrap}
"""


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def load():
    data = json.load(open(JSON_P, encoding="utf-8"))
    errs = []
    seen = set()
    for b in data["butir"]:
        if b["no"] in seen:
            errs.append("butir %s: nomor ganda" % b["no"])
        seen.add(b["no"])
        if b["status"] not in STATUS:
            errs.append("butir %s: status '%s' bukan salah satu dari %s" % (b["no"], b["status"], ", ".join(STATUS)))
        if b["status"] == "selesai" and not TC_RE.match(b.get("tc", "")):
            errs.append("butir %s: selesai tanpa tc hh:mm:ss:ff–hh:mm:ss:ff" % b["no"])
        if b["status"] != "selesai" and b.get("tc"):
            errs.append("butir %s: tc diisi tapi status bukan selesai" % b["no"])
    return data, errs


def page(title, body):
    return ('<!doctype html>\n<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style></head>\n<body><div class="wrap">\n%s\n</div></body></html>\n' % (esc(title), CSS, body))


def head(data, title):
    items = data["butir"]
    done = sum(b["status"] == "selesai" for b in items)
    cells = "".join('<div class="cell s-%s" title="#%d %s">%d</div>' % (b["status"], b["no"], esc(STATUS[b["status"]]), b["no"]) for b in items)
    return ('<header><h1>%s</h1><p class="lede">Diperbarui %s.</p></header>\n'
            '<div class="big">%d<small>dari %d butir selesai</small></div><div class="cells">%s</div>'
            % (esc(title), esc(data.get("diperbarui", "")), done, len(items), cells))


def question():
    """ONE question about manual edits not yet mapped to an item; mix adjustments are only counted."""
    j = json.load(open(JURNAL_P, encoding="utf-8")) if os.path.exists(JURNAL_P) else {"saves": []}
    cut = j.get("ditinjau_sampai", "")
    rows = [c for s in j["saves"] if s["t"] > cut for c in s["changes"] if not c["map"]]
    ask = [c for c in rows if not MIX.match(c["what"])]
    groups = {}
    for c in ask:
        groups.setdefault(re.sub(r" \(#\d+\)$", "", c["track"]), []).append(c)
    if groups:
        trk, cs = next(iter(groups.items()))
        tcs = [c["tc"] for c in cs if c["tc"] != "track"]
        q = '<p><b>%s</b>%s: %s</p><p>Ini butir nomor berapa, atau bukan butir?</p>' % (
            esc(trk), (" sekitar " + tcs[0]) if tcs else "", esc("; ".join(c["what"] for c in cs[:3])))
        sub = "Masih %d track lain, satu per giliran." % (len(groups) - 1) if len(groups) > 1 else "Ini pertanyaan terakhir."
    else:
        q, sub = "<p>Tidak ada edit yang perlu ditanya.</p>", ""
    mix = len(rows) - len(ask)
    if mix:
        sub += " %d penyesuaian mix tidak ditanya." % mix
    return '<h2>Satu pertanyaan</h2><div class="ask">%s<p class="sub">%s Detail: <code>_assistant/jurnal_edit.md</code>.</p></div>' % (q, esc(sub.strip()))


def table(items, internal):
    th = "<th>#</th><th>Butir</th><th>Sumber</th><th>Status</th><th>TC</th>" + ("<th>Catatan</th>" if internal else "")
    tr = ""
    for b in items:
        tr += '<tr><td class="no">%d</td><td>%s</td><td>%s</td><td><span class="st %s">%s</span></td><td class="mono">%s</td>%s</tr>' % (
            b["no"], esc(b["judul"]), esc(", ".join(b.get("sumber", []))), b["status"], STATUS[b["status"]], esc(b.get("tc", "")),
            ("<td>%s</td>" % esc(b.get("ket", ""))) if internal else "")
    return '<div class="tbl"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (th, tr)


def build(data):
    items = sorted(data["butir"], key=lambda b: b["no"])
    data = dict(data, butir=items)
    done = [b for b in items if b["status"] == "selesai"]
    dl = "".join('<li><span class="no">#%d</span>%s<span class="tc">%s</span></li>' % (b["no"], esc(b["judul"]), esc(b["tc"])) for b in done) or "<li>Belum ada.</li>"
    title = data.get("judul", "Revisi musik")
    rev = page(title, head(data, title) + question() + '<h2>Sudah selesai</h2><ul class="done">%s</ul>' % dl
               + "<h2>Semua butir</h2>" + table(items, True))
    rtitle = config.REPORT.get("title", "Laporan progres musik")
    rep = page(rtitle, head(data, rtitle) + "<h2>Daftar butir</h2>" + table(items, False))
    errs = []
    text = re.sub(r"<style>.*?</style>|<[^>]+>", " ", rep, flags=re.S)
    for pat in config.REPORT.get("forbidden", []):
        for m in re.finditer(pat, text, re.I):
            errs.append("laporan memuat kata terlarang '%s': ...%s..." % (pat, text[max(0, m.start() - 30):m.end() + 30].strip()))
    return rev, rep, errs


def main():
    if any(a != "--check" for a in sys.argv[1:]):
        sys.exit(__doc__)
    data, errs = load()
    rev, rep, e2 = build(data) if not errs else ("", "", [])
    errs += e2
    if errs:
        sys.exit("revisi: " + "\nrevisi: ".join(errs))
    old = [open(p, encoding="utf-8").read() if os.path.exists(p) else "" for p in (PAGE_P, REP_P)]
    if "--check" in sys.argv:
        if old != [rev, rep]:
            sys.exit("revisi: revisi.html/laporan.html tidak cocok dengan revisi.json; jalankan python3 -I _assistant/revisi.py")
        print("revisi: ok")
    else:
        open(PAGE_P, "w", encoding="utf-8").write(rev)
        open(REP_P, "w", encoding="utf-8").write(rep)
        print("revisi: halaman + laporan dibangun (%d/%d selesai)" % (sum(b["status"] == "selesai" for b in data["butir"]), len(data["butir"])))


if __name__ == "__main__":
    main()
