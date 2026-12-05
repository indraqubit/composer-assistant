#!/usr/bin/env python3
"""IQALA REAPER bridge, MCP side. Zero dependencies (stdlib only, Python 3.8+).

Speaks MCP over stdio (newline-delimited JSON-RPC 2.0) and forwards each tool call
to the Lua bridge running inside REAPER through ~/.iqala_reaper_bridge/.
Read state + transport, plus narrow writes (one undo each): add marker, move/copy items, rename/delete track, add track with item.
"""
import json
import os
import re
import sys
import threading
import time
import uuid

IPC_DIR = os.environ.get("IQALA_REAPER_BRIDGE_DIR", os.path.expanduser("~/.iqala_reaper_bridge"))
REQ, REQ_TMP, RESP = (os.path.join(IPC_DIR, n) for n in ("req.txt", "req.tmp", "resp.txt"))
TIMEOUT_S = float(os.environ.get("IQALA_REAPER_BRIDGE_TIMEOUT", "5"))
SERVER_INFO = {"name": "iqala-reaper-bridge", "version": "1.13.0"}
_reexec = False  # set by reaper_reload_bridge
_lock = threading.Lock()  # one request in flight (the IPC has one slot)

POS = {"type": ["number", "string"],
       "description": "Seconds (e.g. 4098.6), timecode h:mm:ss.ss / mm:ss.ss (e.g. 1:08:18.63), or SMPTE hh:mm:ss:ff at the project frame rate (e.g. 01:08:37:04)"}

TRACK_GUARD = {
    "track": {"type": "integer", "minimum": 1, "description": "1-based track index from reaper_list_tracks"},
    "expect_name": {"type": "string", "description": "Exact current track name (as in reaper_list_tracks); refused if it differs"}}

TOOLS = [
    {"name": "reaper_status",
     "description": "REAPER project path, unsaved-changes flag, play state, playhead/edit cursor, tempo, track/item/marker counts.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "reaper_list_tracks",
     "description": "All tracks in order: index, name, parent folder, folder depth, mute (own and effective via parents), item and muted-item counts.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "reaper_list_items",
     "description": "Media items overlapping a time range: track, take name, source file, start/end, mute state. Unmuted only unless include_muted.",
     "inputSchema": {"type": "object", "properties": {
         "start": POS, "end": POS,
         "track_contains": {"type": "string", "description": "Case-insensitive filter on track name"},
         "include_muted": {"type": "boolean", "default": False},
         "limit": {"type": "integer", "default": 300, "maximum": 1000}}}},
    {"name": "reaper_list_markers",
     "description": "Markers and regions with number, name, start/end. Optional filters keep output small: start/end (overlap), name_contains, kind.",
     "inputSchema": {"type": "object", "properties": {
         "start": POS, "end": POS,
         "name_contains": {"type": "string", "description": "Case-insensitive"},
         "kind": {"type": "string", "enum": ["marker", "region"]}}}},
    {"name": "reaper_transport",
     "description": "Play, stop or pause from the current position.",
     "inputSchema": {"type": "object", "required": ["action"], "properties": {
         "action": {"type": "string", "enum": ["play", "stop", "pause"]}}}},
    {"name": "reaper_seek",
     "description": "Move the playhead/edit cursor to a time, or to the first marker/region whose name contains `marker` (case-insensitive). Optionally start playback.",
     "inputSchema": {"type": "object", "properties": {
         "position": POS,
         "marker": {"type": "string"},
         "play": {"type": "boolean", "default": False}}}},
    {"name": "reaper_play_range",
     "description": "Play from start and stop automatically at end (max 600 s). For previewing a cue or a transition.",
     "inputSchema": {"type": "object", "required": ["start", "end"], "properties": {"start": POS, "end": POS}}},
    {"name": "reaper_reload_bridge",
     "description": "Reload the bridge from disk on both sides (Lua inside REAPER, then this MCP server) so newly added tools work without restarting REAPER or the app. Refuses if the new Lua file does not compile. Call RefreshMcpTools afterwards.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "reaper_add_marker",
     "description": "Add one project marker (not a region) at a time, as one undo step. Idempotent: same name within 1 ms returns the existing marker. Cannot delete, move or edit anything else. Does not save the project.",
     "inputSchema": {"type": "object", "required": ["position", "name"], "properties": {
         "position": POS,
         "name": {"type": "string", "maxLength": 128},
         "color": {"type": "string", "description": "#RRGGBB, optional (default: REAPER's marker colour)"}}}},
    {"name": "reaper_add_region",
     "description": "Add one region from start to end, or from the user's current time selection when start and end are both omitted. One undo step. Idempotent: same name with start and end within 1 ms returns the existing region. Cannot delete, move or edit anything else. Does not save the project.",
     "inputSchema": {"type": "object", "required": ["name"], "properties": {
         "name": {"type": "string", "maxLength": 128},
         "start": POS, "end": POS,
         "color": {"type": "string", "description": "#RRGGBB, optional (default: REAPER's region colour)"}}}},
    {"name": "reaper_get_selection",
     "description": "What the user has selected right now: time selection, edit cursor and the region it sits in, selected items (track, take, source, start/end, mute) and selected tracks. Cheap; use instead of a screenshot.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "default": 200, "maximum": 1000}}}},
    {"name": "reaper_get_item_props",
     "description": "Detailed item properties: GUID, lock, item/take volume (dB), polarity, pan, fades (length, auto-crossfade length, shape), take start offset, playrate, pitch, take count, take FX count. Either selected items (selected=true) or items overlapping start/end, optionally filtered by track name.",
     "inputSchema": {"type": "object", "properties": {
         "selected": {"type": "boolean", "default": False},
         "start": POS, "end": POS,
         "track_contains": {"type": "string", "description": "Case-insensitive filter on track name"},
         "include_muted": {"type": "boolean", "default": False},
         "limit": {"type": "integer", "default": 100, "maximum": 1000}}}},
    {"name": "reaper_list_fx",
     "description": "Track FX (read-only): track index/name, parent folder, is_folder, effective mute, FX slot (1-based), FX name, enabled (not bypassed), offline. Includes input FX (input_fx=true). Filters: track_contains, fx_contains (e.g. 'shimmer'), outside_folders=true for tracks not inside any folder; include_master adds the master track (index 0).",
     "inputSchema": {"type": "object", "properties": {
         "track_contains": {"type": "string", "description": "Case-insensitive filter on track name"},
         "fx_contains": {"type": "string", "description": "Case-insensitive filter on FX name"},
         "outside_folders": {"type": "boolean", "default": False, "description": "Only tracks with no parent folder (folder parents at top level are included)"},
         "include_master": {"type": "boolean", "default": False},
         "limit": {"type": "integer", "default": 500, "maximum": 1000}}}},
    {"name": "reaper_render_range_to_wav",
     "description": "Render the master mix of a time range (max 600 s) to a 24-bit WAV for measurement (RMS, LUFS, onsets). Normalize, dither and tail are off. The project's render settings are restored afterwards; nothing in the arrangement changes. Default folder <project folder>/_assistant/renders (falls back to ~/.iqala_reaper_bridge/renders for an unsaved project). Blocks REAPER while rendering. Refused while REAPER's 'Set media items offline when stopped and application is not active' (Preferences > Media) is on: in the background it makes audio-file items render silent.",
     "inputSchema": {"type": "object", "required": ["start", "end"], "properties": {
         "start": POS, "end": POS,
         "name": {"type": "string", "description": "Optional file name stem; a time suffix is always added"},
         "srate": {"type": "integer", "default": 48000},
         "channels": {"type": "integer", "enum": [1, 2], "default": 2},
         "master_fx": {"type": "string", "enum": ["on", "bypass"], "default": "on", "description": "bypass = master FX disabled for this render only, restored afterwards"},
         "folder": {"type": "string", "description": "Optional output folder: absolute, or relative to the project folder. Default _assistant/renders"}}}},
    {"name": "reaper_save",
     "description": "Save the active REAPER project to its existing .RPP path (no Save As dialog). Refuses untitled projects or while recording. Idempotent: skips writing when there are no unsaved changes unless force=true.",
     "inputSchema": {"type": "object", "properties": {
         "force": {"type": "boolean", "default": False, "description": "Save even if unsaved_changes is false"}}}},
    {"name": "reaper_move_items",
     "description": "Move media items (by GUID from reaper_get_item_props) to another track. Time position is unchanged. All GUIDs are resolved before anything moves; one undo step. Does not save.",
     "inputSchema": {"type": "object", "required": ["guids", "track", "expect_name"], "properties": dict(TRACK_GUARD, **{
         "guids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 100}})}},
    {"name": "reaper_delete_items",
     "description": "Delete media items by GUID (from reaper_get_item_props), guarded by the exact active-take name every item must carry (call once per take name). All GUIDs are resolved and checked before anything is deleted; one undo step. Does not save.",
     "inputSchema": {"type": "object", "required": ["guids", "expect_take"], "properties": {
         "guids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 100},
         "expect_take": {"type": "string", "description": "Exact active-take name of every item; refused if any differs"}}}},
    {"name": "reaper_rename_track",
     "description": "Rename one track. One undo step. Does not save.",
     "inputSchema": {"type": "object", "required": ["track", "expect_name", "new_name"], "properties": dict(TRACK_GUARD, **{
         "new_name": {"type": "string", "maxLength": 128}})}},
    {"name": "reaper_rename_region",
     "description": "Rename one region (or marker) by its number, guarded by its exact current name (\"\" for an unnamed one; see reaper_list_markers). Position, length, colour and number are kept. One undo step; no change if it already has new_name. Does not save.",
     "inputSchema": {"type": "object", "required": ["number", "expect_name", "new_name"], "properties": {
         "kind": {"type": "string", "enum": ["region", "marker"], "default": "region"},
         "number": {"type": "integer", "description": "Region/marker number as in reaper_list_markers"},
         "expect_name": {"type": "string", "description": "Exact current name; refused if it differs. Empty string for an unnamed region"},
         "new_name": {"type": "string", "maxLength": 128}}}},
    {"name": "reaper_delete_track",
     "description": "Delete one EMPTY track (no items) that is not a folder start or end. Reports FX and sends removed with it. Track indices below it shift up by one; re-list tracks afterwards. One undo step. Does not save.",
     "inputSchema": {"type": "object", "required": ["track", "expect_name"], "properties": TRACK_GUARD}},
    {"name": "reaper_add_track_with_item",
     "description": "Add a NEW track at the top (index 0, outside folders) holding one audio file, as one undo step. Place it by `position` (item start) or by `align_at` + `align_offset_s` (that moment inside the file, e.g. the hit onset, lands on align_at; the snap offset is set there). Idempotent: if a track with this name exists, nothing changes. Does not save.",
     "inputSchema": {"type": "object", "required": ["track_name", "file"], "properties": {
         "track_name": {"type": "string", "maxLength": 128},
         "file": {"type": "string", "description": "Audio file (wav aif aiff mp3 flac ogg): absolute, ~/..., or relative to the project folder (e.g. SFX/boom.wav)"},
         "position": POS, "align_at": POS,
         "align_offset_s": {"type": "number", "description": "Seconds into the file that should land on align_at (e.g. hit onset)"},
         "take_offset_s": {"type": "number", "default": 0, "description": "Start playing the file from here"},
         "length_s": {"type": "number", "description": "Item length; default = rest of the file"},
         "fade_in_s": {"type": "number", "default": 0}, "fade_out_s": {"type": "number", "default": 0},
         "track_volume_db": {"type": "number", "default": 0}, "mute_track": {"type": "boolean", "default": False},
         "take_name": {"type": "string", "maxLength": 128}}}},
    {"name": "reaper_copy_items",
     "description": "Copy one item (GUID from reaper_get_item_props) to one or more times, with its fades, offsets and take FX. Same track by default, or a target track (track + expect_name). anchor=start: the copy starts at the time; anchor=snap: the copy's snap point (e.g. hit onset) lands there. Skips a time where the target track already has an item from the same source within ±1 frame. One undo step. Does not save.",
     "inputSchema": {"type": "object", "required": ["guid", "times"], "properties": {
         "guid": {"type": "string"},
         "times": {"type": "array", "items": POS, "minItems": 1, "maxItems": 50},
         "anchor": {"type": "string", "enum": ["start", "snap"], "default": "start"},
         "track": TRACK_GUARD["track"], "expect_name": TRACK_GUARD["expect_name"]}}},
]


class BridgeError(Exception):
    pass


def _folder(v):
    if not v:
        return None
    v = os.path.expanduser(str(v))
    if ".." in v or "\n" in v:
        raise BridgeError("folder must not contain '..' or newlines")
    return v


def to_seconds(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    if re.fullmatch(r"\d+:\d\d:\d\d:\d\d", s):  # SMPTE hh:mm:ss:ff, project frame rate
        h, m, sec, fr = (int(x) for x in s.split(":"))
        fps = float(call_lua("status").get("frame_rate") or 0)
        if fps <= 0 or fr >= round(fps):
            raise BridgeError("bad SMPTE %r for project frame rate %s" % (v, fps))
        return h * 3600 + m * 60 + sec + fr / fps
    parts = s.split(":")
    if not 2 <= len(parts) <= 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise BridgeError("bad time %r: use seconds or h:mm:ss.ss" % v)
    secs = 0.0
    for p in parts:
        secs = secs * 60 + float(p)
    return secs


def call_lua(cmd, _timeout=None, **args):
    """Write one request, wait for the matching response. Raises BridgeError."""
    os.makedirs(IPC_DIR, exist_ok=True)
    rid = uuid.uuid4().hex[:12]
    lines = [rid, cmd] + ["%s=%s" % (k, str(v).replace("\n", " ")) for k, v in args.items() if v is not None]
    with _lock:
        for stale in (RESP,):
            if os.path.exists(stale):
                os.remove(stale)
        with open(REQ_TMP, "w") as f:
            f.write("\n".join(lines))
        os.replace(REQ_TMP, REQ)
        deadline = time.monotonic() + (_timeout or TIMEOUT_S)
        while time.monotonic() < deadline:
            if os.path.exists(RESP):
                try:
                    with open(RESP) as f:
                        body = json.load(f)
                except (ValueError, OSError):  # half-written or swapped mid-read
                    time.sleep(0.02)
                    continue
                try:
                    os.remove(RESP)
                except OSError:
                    pass
                if body.get("id") != rid:
                    continue  # stale answer to a timed-out request
                if not body.get("ok"):
                    raise BridgeError("REAPER: " + str(body.get("error")))
                return body.get("result")
            time.sleep(0.02)
        if os.path.exists(REQ):
            os.remove(REQ)
    raise BridgeError("No answer from REAPER within %.0f s. Is REAPER open and is "
                      "iqala_reaper_bridge.lua running (Actions > Run ReaScript)?" % (_timeout or TIMEOUT_S))


def b(v):
    return "1" if v else "0"


def run_tool(name, a):
    if name == "reaper_status":
        return call_lua("status")
    if name == "reaper_list_tracks":
        return call_lua("tracks")
    if name == "reaper_list_markers":
        ms = call_lua("markers")
        t0 = to_seconds(a["start"]) if "start" in a else None
        t1 = to_seconds(a["end"]) if "end" in a else None
        q = (a.get("name_contains") or "").lower()
        out = []
        for m in ms:
            e = m["end_s"] if m.get("end_s") is not None else m["start_s"]
            if t0 is not None and e < t0: continue
            if t1 is not None and m["start_s"] > t1: continue
            if q and q not in (m.get("name") or "").lower(): continue
            if a.get("kind") and m["kind"] != a["kind"]: continue
            out.append(m)
        return out
    if name == "reaper_list_items":
        limit = min(int(a.get("limit", 300)), 1000)
        return call_lua("items",
                        start_s=to_seconds(a["start"]) if "start" in a else None,
                        end_s=to_seconds(a["end"]) if "end" in a else None,
                        track_contains=a.get("track_contains"),
                        include_muted=b(a.get("include_muted", False)), limit=limit)
    if name == "reaper_transport":
        if a.get("action") not in ("play", "stop", "pause"):
            raise BridgeError("action must be play, stop or pause")
        return call_lua("transport", action=a["action"])
    if name == "reaper_seek":
        if ("position" in a) == ("marker" in a):
            raise BridgeError("give exactly one of position or marker")
        if "marker" in a:
            q = a["marker"].lower()
            hits = [m for m in call_lua("markers") if q in (m.get("name") or "").lower()]
            if not hits:
                raise BridgeError("no marker/region name contains %r" % a["marker"])
            pos = hits[0]["start_s"]
        else:
            pos = to_seconds(a["position"])
        return call_lua("seek", position_s=pos, play=b(a.get("play", False)))
    if name == "reaper_play_range":
        s, e = to_seconds(a["start"]), to_seconds(a["end"])
        if e <= s or e - s > 600:
            raise BridgeError("need start < end and range <= 600 s")
        return call_lua("play_range", start_s=s, end_s=e)
    if name == "reaper_reload_bridge":
        r = call_lua("reload")
        global _reexec
        _reexec = True  # main loop re-execs this server after replying
        return r
    if name == "reaper_add_marker":
        nm = str(a.get("name", "")).replace("\n", " ").strip()
        if not 1 <= len(nm) <= 128:
            raise BridgeError("name must be 1..128 characters")
        col = a.get("color")
        if col is not None and not re.fullmatch(r"#?[0-9A-Fa-f]{6}", str(col)):
            raise BridgeError("color must be #RRGGBB")
        return call_lua("add_marker", position_s=to_seconds(a["position"]), name=nm, color=col)
    if name == "reaper_add_region":
        nm = str(a.get("name", "")).replace("\n", " ").strip()
        if not 1 <= len(nm) <= 128:
            raise BridgeError("name must be 1..128 characters")
        col = a.get("color")
        if col is not None and not re.fullmatch(r"#?[0-9A-Fa-f]{6}", str(col)):
            raise BridgeError("color must be #RRGGBB")
        has_s, has_e = a.get("start") is not None, a.get("end") is not None
        if has_s != has_e:
            raise BridgeError("give both start and end, or neither (uses the time selection)")
        s = to_seconds(a["start"]) if has_s else None
        e = to_seconds(a["end"]) if has_e else None
        if has_s and not 0 <= s < e:
            raise BridgeError("need 0 <= start < end")
        return call_lua("add_region", start_s=s, end_s=e, name=nm, color=col)
    if name == "reaper_rename_region":
        new = str(a["new_name"]).replace("\n", " ").strip()
        if not 1 <= len(new) <= 128:
            raise BridgeError("new_name must be 1..128 characters")
        kind = a.get("kind", "region")
        if kind not in ("region", "marker"):
            raise BridgeError("kind must be region or marker")
        return call_lua("rename_region", kind=kind, number=int(a["number"]),
                        expect_name=str(a["expect_name"]).replace("\n", " "), new_name=new)
    if name == "reaper_get_selection":
        return call_lua("selection", limit=min(int(a.get("limit", 200)), 1000))
    if name == "reaper_get_item_props":
        limit = min(int(a.get("limit", 100)), 1000)
        if a.get("selected"):
            return call_lua("item_props", selected="1", limit=limit)
        return call_lua("item_props",
                        start_s=to_seconds(a["start"]) if "start" in a else None,
                        end_s=to_seconds(a["end"]) if "end" in a else None,
                        track_contains=a.get("track_contains"),
                        include_muted=b(a.get("include_muted", False)), limit=limit)
    if name == "reaper_list_fx":
        return call_lua("list_fx", track_contains=a.get("track_contains"), fx_contains=a.get("fx_contains"),
                        outside_folders=b(a.get("outside_folders", False)),
                        include_master=b(a.get("include_master", False)),
                        limit=min(int(a.get("limit", 500)), 1000))
    if name == "reaper_render_range_to_wav":
        s, e = to_seconds(a["start"]), to_seconds(a["end"])
        if e <= s or e - s > 600:
            raise BridgeError("need start < end and range <= 600 s")
        ch = int(a.get("channels", 2))
        if ch not in (1, 2):
            raise BridgeError("channels must be 1 or 2")
        nm = re.sub(r"[^\w\-]", "_", str(a.get("name") or ""))[:64]
        # rendering blocks REAPER; allow generous time (realtime x2 + 30 s, capped)
        return call_lua("render_range", _timeout=min(30 + 2 * (e - s), 1300),
                        start_s=s, end_s=e, srate=int(a.get("srate", 48000)), channels=ch,
                        name=nm or None, dir=_folder(a.get("folder")),
                        master_fx=(a.get("master_fx") if a.get("master_fx") in ("on", "bypass") else None))
    if name == "reaper_save":
        return call_lua("save", force=b(a.get("force", False)))
    if name == "reaper_delete_items":
        gs = [str(g).strip() for g in a["guids"]]
        if not 1 <= len(gs) <= 100 or not all(re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", g) for g in gs):
            raise BridgeError("guids: 1..100 GUIDs like {XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}")
        want = str(a.get("expect_take", "")).replace("\n", " ")
        if not want:
            raise BridgeError("expect_take must be the exact take name")
        return call_lua("delete_items", guids=",".join(gs), expect_take=want)
    if name in ("reaper_move_items", "reaper_rename_track", "reaper_delete_track"):
        tr, nm = int(a["track"]), str(a["expect_name"]).replace("\n", " ")
        if name == "reaper_move_items":
            gs = [str(g).strip() for g in a["guids"]]
            if not 1 <= len(gs) <= 100 or not all(re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", g) for g in gs):
                raise BridgeError("guids: 1..100 GUIDs like {XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}")
            return call_lua("move_items", track=tr, expect_name=nm, guids=",".join(gs))
        if name == "reaper_rename_track":
            new = str(a["new_name"]).replace("\n", " ").strip()
            if not 1 <= len(new) <= 128:
                raise BridgeError("new_name must be 1..128 characters")
            return call_lua("rename_track", track=tr, expect_name=nm, new_name=new)
        return call_lua("delete_track", track=tr, expect_name=nm)
    if name == "reaper_add_track_with_item":
        nm = str(a["track_name"]).replace("\n", " ").strip()
        if not 1 <= len(nm) <= 128:
            raise BridgeError("track_name must be 1..128 characters")
        f = os.path.expanduser(str(a["file"]))
        if "\n" in f or not re.search(r"\.(wav|aif|aiff|mp3|flac|ogg)$", f, re.I):
            raise BridgeError("file must be one audio file path (wav aif aiff mp3 flac ogg)")
        if ("position" in a) == ("align_at" in a):
            raise BridgeError("give exactly one of position or align_at")
        num = lambda k: float(a[k]) if a.get(k) is not None else None
        tn = a.get("take_name")
        return call_lua("add_track_with_item", track_name=nm, file=f,
                        position_s=to_seconds(a["position"]) if "position" in a else None,
                        align_at_s=to_seconds(a["align_at"]) if "align_at" in a else None,
                        align_offset_s=num("align_offset_s"), take_offset_s=num("take_offset_s"),
                        length_s=num("length_s"), fade_in_s=num("fade_in_s"), fade_out_s=num("fade_out_s"),
                        track_volume_db=num("track_volume_db"), mute_track=b(a.get("mute_track", False)),
                        take_name=str(tn).replace("\n", " ")[:128] if tn else None)
    if name == "reaper_copy_items":
        g = str(a["guid"]).strip()
        if not re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", g):
            raise BridgeError("guid must look like {XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}")
        ts = [to_seconds(t) for t in a["times"]]
        if not 1 <= len(ts) <= 50:
            raise BridgeError("times: 1..50 values")
        anchor = a.get("anchor", "start")
        if anchor not in ("start", "snap"):
            raise BridgeError("anchor must be start or snap")
        if ("track" in a) != ("expect_name" in a):
            raise BridgeError("give track and expect_name together, or neither (same track)")
        return call_lua("copy_items", guid=g, times_s=",".join(repr(t) for t in ts), anchor=anchor,
                        track=int(a["track"]) if "track" in a else None,
                        expect_name=str(a["expect_name"]).replace("\n", " ") if "expect_name" in a else None)
    raise BridgeError("unknown tool " + name)


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None  # notification (e.g. notifications/initialized)
    if method == "initialize":
        pv = (msg.get("params") or {}).get("protocolVersion", "2025-06-18")
        result = {"protocolVersion": pv, "capabilities": {"tools": {"listChanged": True}}, "serverInfo": SERVER_INFO}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params") or {}
        try:
            out = run_tool(p.get("name"), p.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": False}
        except (BridgeError, KeyError, ValueError, TypeError) as e:
            result = {"content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: %s" % method}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    if "--reexec" in sys.argv:  # after reaper_reload_bridge: tell the client to re-list tools
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}) + "\n")
        sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = handle(msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
        if _reexec:  # same pid and stdio, new code; client then re-lists tools
            os.execv(sys.executable, [sys.executable, "-I", os.path.abspath(__file__), "--reexec"])


if __name__ == "__main__":
    main()
