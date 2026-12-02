#!/usr/bin/env python3
"""Diff two saves of a REAPER project (.RPP): the edits a person made, in plain Indonesian.

    python3 -I _assistant/rpp_diff.py OLD.RPP NEW.RPP [--fps 24]

Reads items (by IGUID), tracks (by GUID), FX add/remove/bypass, envelope points, markers and
regions. Timecodes use REAPER's display (frames truncated; fps from assistant.json, default 24). Not visible: plugin parameter
values (binary state changes on every save), view/zoom/cursor/selection.
"""
import math, re, shlex, sys

FPS = 24


def tc(s):
    fr = math.floor(s * FPS + 1e-6)
    sec, f = divmod(fr, FPS)
    h, r = divmod(sec, 3600)
    m, sec = divmod(r, 60)
    return "%02d:%02d:%02d:%02d" % (h, m, sec, f)


def db(v):
    return "-inf" if v <= 0 else "%+.1f dB" % (20 * math.log10(v))


def parse(path):
    tracks, items, marks = {}, {}, {}
    stack, tr, it, env, fxbyp = [], None, None, None, None
    order = 0
    for raw in open(path, encoding="utf-8", errors="replace"):
        s = raw.strip()
        if s.startswith("<"):
            tag = s[1:].split(" ", 1)[0]
            stack.append(tag)
            if tag == "TRACK":
                order += 1
                gid = s.split(" ", 1)[1] if " " in s else "T%d" % order
                tr = tracks[gid] = {"i": order, "name": "", "vol": 1.0, "mute": 0, "fx": [], "env": {}}
            elif tag == "ITEM" and tr is not None:
                it = {"tr": gid, "pos": 0.0, "len": 0.0, "mute": 0, "fi": 0.0, "fo": 0.0, "vol": 1.0, "rate": 1.0,
                      "soffs": 0.0, "name": "", "file": ""}
            elif tr is not None and it is None and tag in ("VST", "AU", "JS", "CLAP", "DX", "LV2") and "FXCHAIN" in stack:
                m = re.match(r'<\w+\s+"([^"]*)"', s) or re.match(r"<\w+\s+(\S+)", s)
                tr["fx"].append((m.group(1) if m else s[:40], fxbyp))
            elif tr is not None and it is None and (tag.endswith("ENV") or tag.endswith("ENV2") or tag == "PARMENV"):
                env = tag + (" " + s.split(" ", 2)[1] if tag == "PARMENV" and " " in s else "")
                tr["env"].setdefault(env, [])
            continue
        if s == ">":
            tag = stack.pop() if stack else ""
            if tag == "ITEM" and it is not None:
                items[it.get("id", "%s@%.4f" % (it["tr"], it["pos"]))] = it
                it = None
            elif tag == "TRACK":
                tr = None
            elif env and (tag.endswith("ENV") or tag.endswith("ENV2") or tag == "PARMENV"):
                env = None
            continue
        k, _, v = s.partition(" ")
        top = stack[-1] if stack else ""
        if top == "REAPER_PROJECT" and k == "MARKER":
            try:
                p = shlex.split(v)
            except ValueError:
                continue
            idx, pos, name = int(p[0]), float(p[1]), p[2]
            isr = len(p) > 3 and (int(p[3]) & 1) == 1
            key = ("region" if isr else "marker", idx)
            if key in marks and isr and marks[key].get("end") is None and name == "":
                marks[key]["end"] = pos
            else:
                marks[key] = {"pos": pos, "name": name, "end": None}
        elif tr is not None and it is not None and top == "ITEM":
            if k == "POSITION": it["pos"] = float(v)
            elif k == "LENGTH": it["len"] = float(v)
            elif k == "MUTE": it["mute"] = int(v.split()[0])
            elif k == "FADEIN": it["fi"] = float(v.split()[1])
            elif k == "FADEOUT": it["fo"] = float(v.split()[1])
            elif k == "VOLPAN": it["vol"] = float(v.split()[0])
            elif k == "PLAYRATE": it["rate"] = float(v.split()[0])
            elif k == "SOFFS": it["soffs"] = float(v.split()[0])
            elif k == "IGUID": it["id"] = v
            elif k == "NAME" and not it["name"]: it["name"] = v.strip('"')
        elif tr is not None and it is not None and top == "SOURCE" and k == "FILE" and not it["file"]:
            try:
                it["file"] = shlex.split(v)[0].split("/")[-1]
            except ValueError:
                it["file"] = v.split("/")[-1]
        elif tr is not None and it is None:
            if top == "TRACK":
                if k == "NAME": tr["name"] = v.strip('"')
                elif k == "VOLPAN": tr["vol"] = float(v.split()[0])
                elif k == "MUTESOLO": tr["mute"] = int(v.split()[0])
            elif top == "FXCHAIN" and k == "BYPASS":
                fxbyp = v.split()[0]
            elif env and k == "PT":
                tr["env"][env].append(v)
    return tracks, items, marks


def diff(a_path, b_path):
    """List of (start_s, track_label, text)."""
    (Ta, Ia, Ma), (Tb, Ib, Mb) = parse(a_path), parse(b_path)
    out = []
    lab = lambda T, g: (T.get(g, {}).get("name") or "(tanpa nama)") + " (#%d)" % T.get(g, {}).get("i", 0)
    for g, t in Tb.items():
        if g not in Ta:
            out.append((0, lab(Tb, g), "track baru"))
            continue
        o = Ta[g]
        if o["name"] != t["name"]:
            out.append((0, lab(Tb, g), "nama track: '%s' → '%s'" % (o["name"], t["name"])))
        if o["mute"] != t["mute"]:
            out.append((0, lab(Tb, g), "track %s" % ("dimute" if t["mute"] else "tidak dimute lagi")))
        if abs(o["vol"] - t["vol"]) > 1e-6:
            out.append((0, lab(Tb, g), "fader %s → %s" % (db(o["vol"]), db(t["vol"]))))
        on, nn = [f for f, _ in o["fx"]], [f for f, _ in t["fx"]]
        for f in nn:
            if nn.count(f) > on.count(f):
                out.append((0, lab(Tb, g), "FX ditambah: %s" % f))
        for f in on:
            if on.count(f) > nn.count(f):
                out.append((0, lab(Tb, g), "FX dihapus: %s" % f))
        if on == nn:
            for (f, b0), (_, b1) in zip(o["fx"], t["fx"]):
                if b0 != b1:
                    out.append((0, lab(Tb, g), "FX %s: %s" % (f, "di-bypass" if b1 == "1" else "aktif lagi")))
        for e in set(o["env"]) | set(t["env"]):
            p0, p1 = o["env"].get(e, []), t["env"].get(e, [])
            if p0 != p1:
                out.append((0, lab(Tb, g), "automation %s diubah (%d → %d titik)" % ({"VOLENV2": "volume", "PANENV2": "pan", "MUTEENV": "mute"}.get(e.split()[0], e.lower()), len(p0), len(p1))))
    for g in Ta:
        if g not in Tb:
            out.append((0, lab(Ta, g), "track dihapus"))
    rng = lambda x: "%s–%s" % (tc(x["pos"]), tc(x["pos"] + x["len"]))
    added = {}
    for k, x in Ib.items():
        if k not in Ia:
            added.setdefault((x["tr"], x["file"] or x["name"]), []).append(x)
            continue
        o = Ia[k]
        ch = []
        if o["tr"] != x["tr"]: ch.append("pindah dari track %s" % lab(Ta, o["tr"]))
        if abs(o["pos"] - x["pos"]) > 1e-4:
            ch.append("digeser %+.2f s" % (x["pos"] - o["pos"]) if abs(o["len"] - x["len"]) < 1e-4 else "posisi %s → %s" % (rng(o), rng(x)))
        elif abs(o["len"] - x["len"]) > 1e-4: ch.append("panjang %s → %s" % (rng(o), rng(x)))
        if o["mute"] != x["mute"]: ch.append("dimute" if x["mute"] else "tidak dimute lagi")
        if abs(o["fi"] - x["fi"]) > 0.005: ch.append("fade in %.2f → %.2f s" % (o["fi"], x["fi"]))
        if abs(o["fo"] - x["fo"]) > 0.005: ch.append("fade out %.2f → %.2f s" % (o["fo"], x["fo"]))
        if abs(o["vol"] - x["vol"]) > 1e-4: ch.append("level item %s → %s" % (db(o["vol"]), db(x["vol"])))
        if abs(o["rate"] - x["rate"]) > 1e-6: ch.append("playrate %.3f → %.3f" % (o["rate"], x["rate"]))
        if abs(o["soffs"] - x["soffs"]) > 1e-4 and not ch: ch.append("isi digeser (offset %.2f → %.2f s)" % (o["soffs"], x["soffs"]))
        if ch:
            out.append((x["pos"], lab(Tb, x["tr"]), "%s %s: %s" % (x["name"] or x["file"], rng(x), "; ".join(ch))))
    for (g, src), xs in added.items():
        xs.sort(key=lambda x: x["pos"])
        if len(xs) == 1:
            out.append((xs[0]["pos"], lab(Tb, g), "item baru %s %s" % (src, rng(xs[0]))))
        else:
            out.append((xs[0]["pos"], lab(Tb, g), "%d item baru %s: %s" % (len(xs), src, ", ".join(rng(x) for x in xs))))
    for k, x in Ia.items():
        if k not in Ib:
            out.append((x["pos"], lab(Ta, x["tr"]), "item dihapus %s %s" % (x["name"] or x["file"], rng(x))))
    for key, m in Mb.items():
        kind, idx = key
        span = tc(m["pos"]) + ("–" + tc(m["end"]) if m["end"] is not None else "")
        if key not in Ma:
            out.append((m["pos"], "(%s)" % kind, "%s #%d dibuat %s%s" % (kind, idx, span, (" '%s'" % m["name"]) if m["name"] else "")))
        else:
            o = Ma[key]
            if o["name"] != m["name"]:
                out.append((m["pos"], "(%s)" % kind, "%s #%d %s: nama '%s' → '%s'" % (kind, idx, span, o["name"], m["name"])))
            if abs(o["pos"] - m["pos"]) > 1e-4 or (o["end"] or 0) != (m["end"] or 0):
                out.append((m["pos"], "(%s)" % kind, "%s #%d dipindah/diubah panjang → %s" % (kind, idx, span)))
    for key, m in Ma.items():
        if key not in Mb:
            out.append((m["pos"], "(%s)" % key[0], "%s #%d dihapus (%s '%s')" % (key[0], key[1], tc(m["pos"]), m["name"])))
    out.sort(key=lambda r: (r[0], r[1]))
    return out


if __name__ == "__main__":
    if "--fps" in sys.argv:
        FPS = int(round(float(sys.argv[sys.argv.index("--fps") + 1])))
    for s, t, w in diff(sys.argv[1], sys.argv[2]):
        print("%s | %s | %s" % (tc(s) if s else "track", t, w))
