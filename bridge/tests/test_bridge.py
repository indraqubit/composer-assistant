"""End-to-end test: real Lua bridge (mock REAPER API via lupa) + real server.py over stdio."""
import json, os, subprocess, sys, tempfile, threading, time
import lupa

BR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
home = tempfile.mkdtemp()
os.environ["HOME"] = home

MOCK = r'''
local T = {}   -- tracks
local function mk(name, mute, parent) local t={name=name, mute=mute, parent=parent, items={}}; T[#T+1]=t; return t end
local f1 = mk("STRINGS BUS", 0, nil); f1.depth = 1
local a  = mk("PAD Cue 3", 0, f1)
local arch = mk("UNUSED", 1, nil)
local d  = mk("Old Take (2)", 0, arch)
local u  = mk("", 0, nil)
local NG = 0
local function newguid() NG = NG + 1; return string.format("{%08X-0000-0000-0000-000000000000}", NG) end
local function it(tr,pos,len,mute,take,src) tr.items[#tr.items+1]={pos=pos,len=len,mute=mute,tr=tr,guid=newguid(),take={name=take,src={file=src}}} end
FILES = { ["/snd/boom.wav"] = 5.0, ["/Users/x/Films/DEMO/SFX/rel.wav"] = 3.0 }
it(a, 765.42, 54.91, 0, "pad v4", "/Users/x/SFX/demo_pad_cue_v4.wav")
it(d, 100, 10, 1, "dead", "/a/dead.wav")
it(u, 4098.6, 20, 0, 'quote"and\\slash', "/b/c.wav")
local MK = { {false, 23.76, 0, "CUE 1 START", 101}, {true, 993.86, 1270.55, "THEME", 58}, {true, 4098.63, 4117.21, "NO MUSIC YET", 1}, {true, 3377.35, 3393.74, "", 10}, {false, 2638.57, 0, "soft hit", 3}, {true, 2632.84, 2643.02, "dup a", 6}, {true, 2447.26, 2464.78, "dup b", 6} }
local st = {play=0, pos=0, cur=0, dirty=0, path="/Users/x/Films/DEMO/DEMO.RPP"}
reaper = {}
function reaper.defer(fn) DEFERRED = fn end
function reaper.ShowConsoleMsg(s) end
function reaper.EnumProjects(i, s) return 0, st.path end
function reaper.GetPlayState() return st.play end
CONFIG = {offlineinact = "1"}
function reaper.get_config_var_string(k) if CONFIG[k] then return true, CONFIG[k] end return false, "" end
function reaper.GetPlayPosition() return st.pos end
function reaper.GetCursorPosition() return st.cur end
function reaper.IsProjectDirty() return st.dirty end
function reaper.Master_GetTempo() return 120.0 end
function reaper.CountTracks() return #T end
function reaper.GetTrack(_, i) return T[i+1] end
function reaper.GetTrackName(tr) return true, (tr.name ~= "" and tr.name or "Track ?") end
function reaper.GetSetMediaTrackInfo_String(tr, k, v, set) if set then tr.name = v end return true, tr.name end
function reaper.GetMediaTrackInfo_Value(tr, k)
  if k=="B_MUTE" then return tr.mute end
  if k=="I_FOLDERDEPTH" then return tr.depth or 0 end
  if k=="IP_TRACKNUMBER" then for i,x in ipairs(T) do if x==tr then return i end end end
  if k=="I_SOLO" then return tr.solo or 0 end
end
function reaper.GetParentTrack(tr) return tr.parent end
function reaper.CountTrackMediaItems(tr) return #tr.items end
function reaper.GetTrackMediaItem(tr, j) return tr.items[j+1] end
function reaper.GetMediaItemInfo_Value(it, k)
  if k=="D_POSITION" then return it.pos elseif k=="D_LENGTH" then return it.len elseif k=="B_MUTE" then return it.mute elseif k=="D_SNAPOFFSET" then return it.snap or 0 end
end
function reaper.GetActiveTake(it) return it.take end
function reaper.CountMediaItems() local n=0; for _,t in ipairs(T) do n=n+#t.items end; return n end
function reaper.GetMediaItem(_, i) for _,t in ipairs(T) do if i < #t.items then return t.items[i+1] end; i = i - #t.items end end
function reaper.GetSetMediaItemInfo_String(it, k, v, set) return true, it.guid end
function reaper.GetMediaItem_Track(it) return it.tr end
function reaper.MoveMediaItemToTrack(it, dst)
  for j,x in ipairs(it.tr.items) do if x==it then table.remove(it.tr.items, j) break end end
  dst.items[#dst.items+1] = it; it.tr = dst; return true end
function reaper.TrackFX_GetCount(tr) return #(tr.fx or {}) end
function reaper.TrackFX_GetRecCount(tr) return #(tr.recfx or {}) end
local function fxat(tr, i) if i >= 0x1000000 then return tr.recfx[i - 0x1000000 + 1] end return tr.fx[i + 1] end
function reaper.TrackFX_GetFXName(tr, i, b) return true, fxat(tr, i).name end
function reaper.TrackFX_GetEnabled(tr, i) return fxat(tr, i).on end
function reaper.TrackFX_GetOffline(tr, i) return fxat(tr, i).off or false end
MASTER = {name="", mute=0, items={}, fx={{name="VST3: Pro-L 2 (FabFilter)", on=true}}}
function reaper.GetMasterTrack() return MASTER end
f1.fx = {{name="VST3: ValhallaShimmer (Valhalla DSP, LLC)", on=true}, {name="VST3: Pro-Q 3 (FabFilter)", on=false}}
a.fx = {{name="VST: ValhallaShimmer (Valhalla DSP, LLC)", on=false, off=true}}
u.fx = {{name="VST3: ValhallaShimmer (Valhalla DSP, LLC)", on=true}}
u.recfx = {{name="JS: ReaEQ shimmer test", on=true}}
function reaper.GetTrackNumSends(tr, cat) return 0 end
function reaper.DeleteTrack(tr) for i,x in ipairs(T) do if x==tr then table.remove(T, i) break end end end
function reaper.InsertTrackAtIndex(i) table.insert(T, i+1, {name="", mute=0, items={}}) end
function reaper.SetMediaTrackInfo_Value(tr, k, v) if k=="B_MUTE" then tr.mute=v elseif k=="D_VOL" then tr.vol=v elseif k=="I_FOLDERDEPTH" then tr.depth=v end end
function reaper.PreventUIRefresh() end
function reaper.file_exists(p) return FILES[p] ~= nil end
function reaper.PCM_Source_CreateFromFile(p) return {file=p, len=FILES[p] or 0} end
function reaper.PCM_Source_Destroy(s) end
function reaper.GetMediaSourceLength(s) return s.len, false end
function reaper.AddMediaItemToTrack(tr) local x={pos=0,len=0,mute=0,tr=tr,guid=newguid()}; tr.items[#tr.items+1]=x; return x end
function reaper.AddTakeToMediaItem(x) x.take={name=""}; return x.take end
function reaper.SetMediaItemTake_Source(tk, s) tk.src=s end
function reaper.SetMediaItemTakeInfo_Value(tk, k, v) tk[k]=v end
function reaper.GetSetMediaItemTakeInfo_String(tk, k, v, set) if set then tk.name=v end return true, tk.name end
function reaper.SetMediaItemInfo_Value(x, k, v) if k=="D_POSITION" then x.pos=v elseif k=="D_LENGTH" then x.len=v elseif k=="D_SNAPOFFSET" then x.snap=v elseif k=="D_FADEINLEN" then x.fin=v end end
function reaper.GetItemStateChunk(x) return true, string.format("<ITEM\nPOSITION %.6f\nLENGTH %.6f\nSNAPOFFS %.6f\nFADEIN %.6f\nIGUID %s\nNAME %s\nFILE %s\nGUID %s\n>", x.pos, x.len, x.snap or 0, x.fin or 0, x.guid, x.take.name, x.take.src.file, x.guid) end
function reaper.SetItemStateChunk(x, c)
  x.pos = tonumber(c:match("POSITION (%S+)")); x.len = tonumber(c:match("LENGTH (%S+)")); x.snap = tonumber(c:match("SNAPOFFS (%S+)")); x.fin = tonumber(c:match("FADEIN (%S+)"))
  x.take = {name=c:match("NAME ([^\n]*)"), src={file=c:match("FILE ([^\n]*)")}}
  local g = c:match("\nGUID (%S+)"); if g then x.guid = g end
  return true end
function reaper.GetTakeName(t) return t.name end
function reaper.GetMediaItemTake_Source(t) return t.src end
function reaper.GetMediaSourceParent(s) return nil end
function reaper.GetMediaSourceFileName(s, b) return s.file end
function reaper.CountProjectMarkers() local m,r=0,0; for _,x in ipairs(MK) do if x[1] then r=r+1 else m=m+1 end end; return #MK, m, r end
function reaper.EnumProjectMarkers3(_, i) local x=MK[i+1]; return i, x[1], x[2], x[3], x[4], x[5], 0 end
function reaper.OnPlayButton() st.play=1; st.pos=st.cur end
function reaper.OnStopButton() st.play=0 end
function reaper.OnPauseButton() st.play=2 end
function reaper.SetEditCurPos(p) st.cur=p; st.pos=p end
function reaper.TimeMap_curFrameRate() return 24.0, false end
function reaper.ColorToNative(r,g,b) return r | (g<<8) | (b<<16) end
UNDO = 0
SAVED = 0
function reaper.Undo_BeginBlock() end
function reaper.Undo_EndBlock(d) UNDO = UNDO + 1 end
function reaper.UpdateArrange() end
function reaper.Main_SaveProject(_, force_as) st.dirty = 0; SAVED = SAVED + 1 end
function reaper.SetProjectMarkerByIndex2(_, i, isrgn, pos, rend, num, name, col, fl) local x=MK[i+1]; x[1]=isrgn; x[2]=pos; x[3]=rend; x[4]=name; x[5]=num; return true end
function reaper.AddProjectMarker2(_, isrgn, pos, rend, name, want, col) MK[#MK+1] = {isrgn, pos, rend, name, 900+#MK}; LASTCOL = col; return 900+#MK-1 end
function ADVANCE(dt) if st.play==1 then st.pos = st.pos + dt end end
function SET_DIRTY(d) st.dirty = d end
function SET_PLAY(p) st.play = p end
function SET_PATH(p) st.path = p end
TS = {0, 0}
function reaper.GetSet_LoopTimeRange2(_, set, loop, s, e, auto) if set then TS = {s, e} end return TS[1], TS[2] end
function SET_TS(s, e) TS = {s, e} end
function reaper.DeleteTrackMediaItem(tr, it) for i,x in ipairs(tr.items) do if x==it then table.remove(tr.items, i) return true end end return false end
'''

L = lupa.LuaRuntime()
L.execute(MOCK)
L.execute(f'dofile("{BR}/iqala_reaper_bridge.lua")')
g = L.globals()
stop = threading.Event()
def pump():  # simulates REAPER's defer loop at ~50 Hz, time runs 100x faster
    while not stop.is_set():
        g.ADVANCE(2.0); g.DEFERRED(); time.sleep(0.02)
threading.Thread(target=pump, daemon=True).start()

env = dict(os.environ, IQALA_REAPER_BRIDGE_DIR=f"{home}/.iqala_reaper_bridge")
p = subprocess.Popen([sys.executable, "-I", f"{BR}/server.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
n = 0
def rpc(method, params=None, notify=False):
    global n
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if not notify:
        n += 1; msg["id"] = n
    p.stdin.write(json.dumps(msg) + "\n"); p.stdin.flush()
    if notify: return None
    while True:  # skip server notifications (e.g. tools/list_changed after re-exec)
        r = json.loads(p.stdout.readline())
        if "id" in r: return r
def tool(_tool, **a):
    r = rpc("tools/call", {"name": _tool, "arguments": a})["result"]
    txt = r["content"][0]["text"]
    return r["isError"], (txt if r["isError"] else json.loads(txt))

fails = []
def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label); cond or fails.append(label)

r = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
check(r["result"]["serverInfo"]["name"] == "iqala-reaper-bridge", "initialize")
rpc("notifications/initialized", notify=True)
check(len(rpc("tools/list")["result"]["tools"]) == 22, "tools/list = 22")

e, s = tool("reaper_status"); check(not e and s["tracks"] == 5 and s["items"] == 3 and s["regions"] == 5, f"status {s}")
e, t = tool("reaper_list_tracks")
check(t[3]["muted_effective"] and not t[3]["muted"] and t[3]["parent"] == "UNUSED", "effective mute via parent folder")
check(t[4]["name"] == "", "unnamed track reported empty, not 'Track N'")
e, it = tool("reaper_list_items", start="12:00", end="1:10:00")
check(it["matched"] == 2 and it["items"][0]["source"] == "demo_pad_cue_v4.wav", "items: muted excluded, timecode, source basename")
check(it["items"][1]["take"] == 'quote"and\\slash', "JSON escaping")
e, it2 = tool("reaper_list_items", include_muted=True); check(it2["matched"] == 3, "include_muted")
e, it3 = tool("reaper_list_items", track_contains="pad"); check(it3["matched"] == 1, "track filter")
e, m = tool("reaper_list_markers"); check(m[1]["kind"] == "region" and m[1]["end_tc"] == "0:21:10.55", "markers/regions")
e, s = tool("reaper_seek", marker="no music"); check(abs(s["edit_cursor_s"] - 4098.63) < 1e-3 and not s["playing"], "seek by marker name")
e, s = tool("reaper_seek", position="1:08:18.63", play=True); check(s["playing"], "seek + play")
e, s = tool("reaper_transport", action="stop"); check(not s["playing"], "transport stop")
e, s = tool("reaper_play_range", start="13:00", end=790); check(s["playing"] and s["auto_stop_at_s"] == 790, "play_range starts")
time.sleep(0.6); e, s = tool("reaper_status"); check(not s["playing"] and s["auto_stop_at_s"] is None, "play_range auto-stops")
e, msg = tool("reaper_play_range", start=0, end=700); check(e and "600" in msg, "bound: range > 600 s refused")
e, msg = tool("reaper_seek", position="abc"); check(e, "bad timecode refused")
e, msg = tool("reaper_transport", action="record"); check(e, "record not allowed")
e, msg = tool("reaper_seek", position=1, marker="x"); check(e, "seek needs exactly one target")

e, s = tool("reaper_status"); check(s["frame_rate"] == 24.0, "status frame_rate")
e, r = tool("reaper_add_marker", position="01:08:37:04", name="BOOM soft", color="#FF8C00")
check(not e and r["created"] and abs(r["start_s"] - (4117 + 4/24)) < 1e-3, f"add_marker via SMPTE {r}")
check(g.LASTCOL == (0xFF | (0x8C << 8)) | 0x1000000 and g.UNDO == 1, "colour native + one undo step")
e, r = tool("reaper_add_marker", position=4117.1667, name="BOOM soft"); check(not e and not r["created"] and g.UNDO == 1, "idempotent: no duplicate")
e, m = tool("reaper_list_markers"); check(any(x["name"] == "BOOM soft" for x in m), "new marker listed")
e, msg = tool("reaper_add_marker", position=1, name=""); check(e, "empty name refused")
e, msg = tool("reaper_add_marker", position=1, name="x", color="red"); check(e, "bad colour refused")
e, msg = tool("reaper_add_marker", position="01:00:00:24", name="x"); check(e and "SMPTE" in msg, "frame >= fps refused")
e, s = tool("reaper_seek", position="00:13:00:12"); check(abs(s["edit_cursor_s"] - 780.5) < 1e-3, "SMPTE in seek")

e, r = tool("reaper_save"); check(not e and not r["saved"] and r["already_clean"] and g.SAVED == 0, "save idempotent when clean")
g.SET_DIRTY(1)
e, r = tool("reaper_save"); check(not e and r["saved"] and not r["unsaved_changes"] and g.SAVED == 1, "save clears dirty")
e, r = tool("reaper_save", force=True); check(not e and r["saved"] and g.SAVED == 2, "save force writes when clean")
g.SET_PLAY(4)
e, msg = tool("reaper_save"); check(e and "recording" in msg, "save refused while recording")
g.SET_PLAY(0); g.SET_PATH("")
e, msg = tool("reaper_save"); check(e and "no file path" in msg, "save refused for untitled project")
g.SET_PATH("/Users/x/Films/DEMO/DEMO.RPP")

# v1.12: add_region
u0 = g.UNDO
e, msg = tool("reaper_add_region", name="deep boom"); check(e and "no time selection" in msg and g.UNDO == u0, "add_region: refused without time selection")
g.SET_TS(149.9168, 154.2131)
e, r = tool("reaper_add_region", name="deep boom"); check(not e and r["created"] and r["from_selection"] and abs(r["start_s"] - 149.9168) < 1e-6 and abs(r["end_s"] - 154.2131) < 1e-6 and g.UNDO == u0 + 1 and g.LASTCOL == 0, f"add_region: from time selection, one undo {r}")
e, r = tool("reaper_add_region", name="deep boom"); check(not e and not r["created"] and g.UNDO == u0 + 1, "add_region: idempotent, no duplicate")
e, r = tool("reaper_add_region", name="deep boom 2", start="0:00:53.71", end=59.0055, color="#FF8C00"); check(not e and r["created"] and not r["from_selection"] and abs(r["start_s"] - 53.71) < 1e-6 and g.LASTCOL == (0xFF | (0x8C << 8)) | 0x1000000 and g.UNDO == u0 + 2, f"add_region: explicit range + colour {r}")
e, msg = tool("reaper_add_region", name="x", start=10); check(e and "both" in msg and g.UNDO == u0 + 2, "add_region: start without end refused")
e, msg = tool("reaper_add_region", name="x", start=10, end=5); check(e and "start < end" in msg, "add_region: start >= end refused")
e, msg = tool("reaper_add_region", name="  "); check(e, "add_region: empty name refused")
e, msg = tool("reaper_add_region", name="x", color="red"); check(e, "add_region: bad colour refused")
e, m = tool("reaper_list_markers", kind="region", name_contains="deep boom"); check(not e and len(m) == 2, f"add_region: both listed as regions {m}")
g.SET_TS(0, 0)

# v1.10: rename_region
u0 = g.UNDO
e, r = tool("reaper_rename_region", number=10, expect_name="", new_name="Scene 12"); check(not e and r["renamed"] and r["old_name"] == "" and r["name"] == "Scene 12" and abs(r["start_s"] - 3377.35) < 1e-6 and g.UNDO == u0 + 1, f"rename_region: unnamed region renamed, one undo {r}")
e, r = tool("reaper_rename_region", number=10, expect_name="", new_name="Scene 12"); check(not e and not r["renamed"] and g.UNDO == u0 + 1, "rename_region: idempotent, no empty undo")
e, msg = tool("reaper_rename_region", number=10, expect_name="WRONG", new_name="x"); check(e and "named" in msg and g.UNDO == u0 + 1, "rename_region: name guard refuses")
e, msg = tool("reaper_rename_region", number=99, expect_name="", new_name="x"); check(e and "not found" in msg, "rename_region: missing number refused")
e, msg = tool("reaper_rename_region", number=6, expect_name="dup a", new_name="x"); check(e and "not unique" in msg, "rename_region: duplicate number refused")
e, msg = tool("reaper_rename_region", number=3, expect_name="soft hit", new_name="x"); check(e and "not found" in msg, "rename_region: marker 3 is not a region")
e, r = tool("reaper_rename_region", kind="marker", number=3, expect_name="soft hit", new_name="soft hit / boom"); check(not e and r["renamed"] and r["end_s"] is None, f"rename_region: marker by kind {r}")
e, msg = tool("reaper_rename_region", number=10, expect_name="Scene 12", new_name="  "); check(e, "rename_region: empty new_name refused")
e, m = tool("reaper_list_markers"); check(not e and any(x["number"] == 10 and x["name"] == "Scene 12" and abs(x["end_s"] - 3393.74) < 1e-6 for x in m), "rename_region: position and end kept")

# v1.11: render refused while "offline when application is not active" is on (audio items would render silent)
e, msg = tool("reaper_render_range_to_wav", start=10, end=20); check(e and "offline" in msg and "Turn that option off" in msg, f"render: refused while offlineinact=1 ({msg})")
g.CONFIG["offlineinact"] = None
e, msg = tool("reaper_render_range_to_wav", start=10, end=20); check(e and "cannot read config var offlineinact" in msg, "render: refused when the pref cannot be read")
g.CONFIG["offlineinact"] = "0"
e, msg = tool("reaper_render_range_to_wav", start=10, end=20); check(not (e and "offlineinact" in str(msg)) and "Turn that option off" not in str(msg), "render: offline guard passes when the option is off")

# v1.9: list_fx (tracks before edits: 1 STRINGS BUS folder, 2 PAD in folder, 3 UNUSED, 4 Old Take, 5 unnamed)
e, r = tool("reaper_list_fx", fx_contains="SHIMMER")
check(not e and r["matched"] == 4 and [x["track_index"] for x in r["fx"]] == [1, 2, 5, 5], f"list_fx: shimmer on tracks 1,2,5 incl. input FX {r}")
x = r["fx"][0] if not e else {}
check(x.get("is_folder") and x.get("fx_index") == 1 and x.get("enabled") and not x.get("offline"), "list_fx: folder flag, 1-based slot, enabled")
check(not e and r["fx"][1]["parent"] == "STRINGS BUS" and not r["fx"][1]["enabled"] and r["fx"][1]["offline"], "list_fx: parent, bypassed, offline")
check(not e and r["fx"][3]["input_fx"] and r["fx"][3]["fx_index"] == 1 and r["fx"][3]["track"] == "", "list_fx: input FX slot 1, unnamed track")
e, r = tool("reaper_list_fx", fx_contains="shimmer", outside_folders=True)
check(not e and [x["track_index"] for x in r["fx"]] == [1, 5, 5], f"list_fx: outside_folders drops track in folder {r}")
e, r = tool("reaper_list_fx", include_master=True, limit=2)
check(not e and r["fx"][0]["track_index"] == 0 and r["fx"][0]["track"] == "MASTER" and r["returned"] == 2 and r["truncated"] and r["matched"] == 6, f"list_fx: master + limit {r}")
e, r = tool("reaper_list_fx", track_contains="pad"); check(not e and r["matched"] == 1, "list_fx: track filter")

# v1.7: move items, rename / delete track (tracks: 1 STRINGS BUS (folder), 2 PAD, 3 UNUSED, 4 Old Take, 5 unnamed)
u0 = g.UNDO
e, msg = tool("reaper_rename_track", track=2, expect_name="WRONG", new_name="x"); check(e and "named" in msg, "rename: name guard refuses")
e, msg = tool("reaper_move_items", track=2, expect_name="PAD Cue 3", guids=["bad"]); check(e and "GUID" in msg, "move: bad GUID format refused")
e, msg = tool("reaper_move_items", track=2, expect_name="PAD Cue 3", guids=["{00000003-0000-0000-0000-000000000000}", "{0000FFFF-0000-0000-0000-000000000000}"])
check(e and "no item" in msg and g.UNDO == u0, "move: unknown GUID refused, nothing moved")
e, msg = tool("reaper_delete_track", track=2, expect_name="PAD Cue 3"); check(e and "items" in msg, "delete: track with items refused")
e, msg = tool("reaper_delete_track", track=1, expect_name="STRINGS BUS"); check(e and "folder" in msg, "delete: folder track refused")
e, msg = tool("reaper_delete_track", track=9, expect_name=""); check(e and "range" in msg, "delete: index out of range refused")
e, r = tool("reaper_move_items", track=2, expect_name="PAD Cue 3", guids=["{00000003-0000-0000-0000-000000000000}"])
mv = r["items"][0] if not e else {}
check(not e and mv.get("moved") and mv["from_track"] == 5 and mv["to_track"] == 2 and abs(mv["start_s"] - 4098.6) < 1e-3 and g.UNDO == u0 + 1, f"move: item to track 2, time unchanged, one undo {r}")
e, t = tool("reaper_list_tracks"); check(t[1]["items"] == 2 and t[4]["items"] == 0, "move: counts updated")
e, r = tool("reaper_rename_track", track=2, expect_name="PAD Cue 3", new_name="PAD (merged)"); check(not e and r["name"] == "PAD (merged)" and g.UNDO == u0 + 2, "rename: one undo")
e, msg = tool("reaper_rename_track", track=2, expect_name="PAD (merged)", new_name=" "); check(e, "rename: empty new_name refused")
e, r = tool("reaper_delete_track", track=5, expect_name=""); check(not e and r["deleted"] and r["tracks"] == 4 and g.UNDO == u0 + 3, f"delete: empty track removed {r}")
e, s = tool("reaper_status"); check(s["tracks"] == 4 and s["items"] == 3, "status after v1.7 edits")

# v1.8: add_track_with_item, copy_items
u0 = g.UNDO
e, r = tool("reaper_add_track_with_item", track_name="SFX BOOM", file="/snd/boom.wav", align_at="1:08:37.167", align_offset_s=0.0598, fade_in_s=0.097, track_volume_db=-12)
check(not e and r["created"] and r["track"] == 1 and abs(r["start_s"] - (4117.167 - 0.0598)) < 1e-4 and abs(r["snap_s"] - 4117.167) < 1e-4 and g.UNDO == u0 + 1, f"add_track: aligned on hit, top, one undo {r}")
boom = r.get("guid")
e, t = tool("reaper_list_tracks"); check(t[0]["name"] == "SFX BOOM" and t[0]["items"] == 1 and t[0]["folder_depth"] == 0 and len(t) == 5, "add_track: new track at index 0, outside folders")
e, r = tool("reaper_add_track_with_item", track_name="SFX BOOM", file="/snd/boom.wav", position=1); check(not e and not r["created"] and g.UNDO == u0 + 1, "add_track: idempotent by name")
e, r = tool("reaper_add_track_with_item", track_name="REL", file="SFX/rel.wav", position=10, length_s=2); check(not e and r["created"] and r["file"].endswith("/DEMO/SFX/rel.wav") and abs(r["end_s"] - 12) < 1e-6, "add_track: relative path + length")
n0 = len(tool("reaper_list_tracks")[1])
e, msg = tool("reaper_add_track_with_item", track_name="X", file="/snd/missing.wav", position=1); check(e and "not found" in msg, "add_track: missing file refused")
e, msg = tool("reaper_add_track_with_item", track_name="X", file="/snd/boom.txt", position=1); check(e and "audio" in msg, "add_track: non-audio refused")
e, msg = tool("reaper_add_track_with_item", track_name="X", file="/snd/boom.wav", position=1, align_at=2); check(e and "exactly one" in msg, "add_track: position xor align_at")
e, msg = tool("reaper_add_track_with_item", track_name="X", file="/snd/boom.wav", align_at=10, align_offset_s=9); check(e and "inside" in msg, "add_track: align offset outside file refused")
e, msg = tool("reaper_add_track_with_item", track_name="X", file="/snd/boom.wav", position=1, take_offset_s=1, length_s=6); check(e and "past the end" in msg, "add_track: length past end refused")
check(len(tool("reaper_list_tracks")[1]) == n0, "add_track: refusals add no track")
u1 = g.UNDO
e, r = tool("reaper_copy_items", guid=boom, times=["0:43:58.57", 100], anchor="snap")
c = r["copies"] if not e else []
check(not e and len(c) == 2 and all(x["created"] for x in c) and abs(c[0]["start_s"] - (2638.57 - 0.0598)) < 1e-4 and c[0]["guid"] != boom and g.UNDO == u1 + 1, f"copy: snap lands on time, new GUIDs, one undo {r}")
e, r = tool("reaper_copy_items", guid=boom, times=["0:43:58.57"], anchor="snap"); check(not e and not r["copies"][0]["created"] and g.UNDO == u1 + 1, "copy: idempotent per time, no empty undo step")
e, r = tool("reaper_copy_items", guid=boom, times=[2638.57 + 0.03], anchor="snap"); check(not e and not r["copies"][0]["created"] and g.UNDO == u1 + 1, "copy: within 1 frame (30 ms) counts as same")
e, r = tool("reaper_copy_items", guid=boom, times=[2638.57 + 0.05], anchor="snap"); check(not e and r["copies"][0]["created"] and g.UNDO == u1 + 2, "copy: beyond 1 frame (50 ms) is a new copy")
e, r = tool("reaper_copy_items", guid=boom, times=[50], track=5, expect_name="UNUSED"); check(not e and r["track"] == 5 and r["copies"][0]["created"], "copy: to guarded target track")
e, msg = tool("reaper_copy_items", guid=boom, times=[50], track=5, expect_name="WRONG"); check(e and "named" in msg, "copy: target name guard")
e, msg = tool("reaper_copy_items", guid=boom, times=[0.01], anchor="snap"); check(e and "before 0" in msg, "copy: negative start refused")
e, msg = tool("reaper_copy_items", guid=boom, times=[1], track=3); check(e and "together" in msg, "copy: track without expect_name refused")
e, t = tool("reaper_list_tracks"); check(t[1]["name"] == "SFX BOOM" and t[1]["items"] == 4, "copy: source track now has 4 items")

# v1.13: delete_items
u0 = g.UNDO
e, r = tool("reaper_add_track_with_item", track_name="DEL ME", file="/snd/boom.wav", position=500, take_name="del me"); dg = r.get("guid")
n_items = tool("reaper_status")[1]["items"]; u0 = g.UNDO
e, msg = tool("reaper_delete_items", guids=[dg], expect_take="other"); check(e and "nothing deleted" in msg and g.UNDO == u0, "delete_items: take-name guard refuses")
e, msg = tool("reaper_delete_items", guids=[dg, "{0000FFFF-0000-0000-0000-000000000000}"], expect_take="del me"); check(e and "no item" in msg and g.UNDO == u0 and tool("reaper_status")[1]["items"] == n_items, "delete_items: unknown GUID refused, nothing deleted")
e, msg = tool("reaper_delete_items", guids=["bad"], expect_take="del me"); check(e and "GUID" in msg, "delete_items: bad GUID format refused")
e, msg = tool("reaper_delete_items", guids=[dg], expect_take=""); check(e and "expect_take" in msg, "delete_items: empty expect_take refused")
e, r = tool("reaper_delete_items", guids=[dg], expect_take="del me"); check(not e and r["items"][0]["deleted"] and r["items"][0]["track_name"] == "DEL ME" and abs(r["items"][0]["start_s"] - 500) < 1e-6 and g.UNDO == u0 + 1 and tool("reaper_status")[1]["items"] == n_items - 1, f"delete_items: deleted, one undo {r}")
e, msg = tool("reaper_delete_items", guids=[dg], expect_take="del me"); check(e and "no item" in msg, "delete_items: second call finds nothing")
e, r = tool("reaper_delete_track", track=1, expect_name="DEL ME"); check(not e and r["deleted"], "delete_items: emptied track can be deleted")

e, r = tool("reaper_reload_bridge"); check(not e and r["reloading"], f"reload accepted {r}")
time.sleep(0.2)
e, s = tool("reaper_status"); check(not e and s["bridge_version"] == "1.13", "bridge answers after reload (Lua reloaded, server re-exec'd)")
check(len(rpc("tools/list")["result"]["tools"]) == 22, "tools/list after server re-exec")

stop.set(); time.sleep(0.1)
e, msg = tool("reaper_status"); check(e and "No answer from REAPER" in msg, f"timeout message when bridge not running")
p.stdin.close(); p.wait()
print("\nFAILED:" if fails else "\nALL PASS", fails or "")
