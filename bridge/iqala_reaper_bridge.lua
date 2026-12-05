-- IQALA REAPER bridge (Lua side). Runs inside REAPER as a ReaScript.
-- Reads session state and drives transport. Project edits, each one undo step, never saved by
-- themselves: add_marker (idempotent), add_region (idempotent; range or time selection), move_items (by GUID), rename_track, delete_track (empty,
-- non-folder only; tracks guarded by index + exact name), add_track_with_item (new track at index 0,
-- idempotent by name), copy_items (by GUID, idempotent per time), rename_region (region or marker,
-- guarded by number + exact name). render_range writes a WAV file and changes
-- the project's render settings only for the duration of the render (restored afterwards).
-- delete_items removes items only by GUID + exact take name. It never changes FX.
-- IPC: ~/.iqala_reaper_bridge/req.txt  ->  ~/.iqala_reaper_bridge/resp.txt
-- Request format (text): line 1 = id, line 2 = command, then key=value lines.
-- Response: one JSON object {id, ok, result | error}.

local DIR = (os.getenv("HOME") or ".") .. "/.iqala_reaper_bridge"
local REQ, RESP, RESP_TMP = DIR .. "/req.txt", DIR .. "/resp.txt", DIR .. "/resp.tmp"
local MAX_ITEMS = 1000
local VERSION = "1.13"
local stop_at = nil -- auto-stop position for play_range (seconds)
local SELF = (debug.getinfo(1, "S").source or ""):match("^@(.+)$") -- this file, for reload
local reload_pending = false

os.execute('mkdir -p "' .. DIR .. '"')

---------------------------------------------------------------- JSON encode
local ARRAY = {}
local NULL = setmetatable({}, { __tostring = function() return "null" end })
local function arr(t) return setmetatable(t or {}, ARRAY) end

local function esc(s)
  s = s:gsub('[%c"\\]', function(c)
    if c == '"' then return '\\"' elseif c == "\\" then return "\\\\"
    elseif c == "\n" then return "\\n" elseif c == "\r" then return "\\r"
    elseif c == "\t" then return "\\t" end
    return string.format("\\u%04x", c:byte())
  end)
  return '"' .. s .. '"'
end

local function enc(v)
  local t = type(v)
  if v == nil or v == NULL then return "null"
  elseif t == "boolean" then return v and "true" or "false"
  elseif t == "number" then
    if v ~= v or v == math.huge or v == -math.huge then return "null" end
    if math.type and math.type(v) == "integer" then return tostring(v) end
    return string.format("%.4f", v)
  elseif t == "string" then return esc(v)
  elseif t == "table" then
    local out = {}
    if getmetatable(v) == ARRAY then
      for i = 1, #v do out[i] = enc(v[i]) end
      return "[" .. table.concat(out, ",") .. "]"
    end
    local keys = {}
    for k in pairs(v) do keys[#keys + 1] = k end
    table.sort(keys) -- deterministic key order
    for i, k in ipairs(keys) do out[i] = esc(tostring(k)) .. ":" .. enc(v[k]) end
    return "{" .. table.concat(out, ",") .. "}"
  end
  return "null"
end

---------------------------------------------------------------- helpers
local function tc(x)
  local h = math.floor(x / 3600); local m = math.floor((x % 3600) / 60)
  return string.format("%d:%02d:%05.2f", h, m, x % 60)
end

local function track_name(tr)
  local _, name = reaper.GetTrackName(tr)
  -- REAPER returns "Track N" for unnamed tracks; report those as empty
  local _, raw = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
  if raw == "" then return "" end
  return name
end

local function eff_mute(tr)
  local t = tr
  while t do
    if reaper.GetMediaTrackInfo_Value(t, "B_MUTE") == 1 then return true end
    t = reaper.GetParentTrack(t)
  end
  return false
end

local function item_row(tr, ti, it)
  local take = reaper.GetActiveTake(it)
  local tname, src = "", ""
  if take then
    tname = reaper.GetTakeName(take) or ""
    local s = reaper.GetMediaItemTake_Source(take)
    if s then
      local p = reaper.GetMediaSourceParent(s)
      while p do s = p; p = reaper.GetMediaSourceParent(s) end
      src = (reaper.GetMediaSourceFileName(s, "") or ""):match("[^/\\]*$")
    end
  end
  local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
  local len = reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
  return {
    track_index = ti, track = track_name(tr), take = tname, source = src,
    start_s = pos, end_s = pos + len, start_tc = tc(pos), end_tc = tc(pos + len),
    muted = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1,
    track_muted = eff_mute(tr),
  }
end

---------------------------------------------------------------- commands
local CMD = {}

function CMD.status()
  local _, path = reaper.EnumProjects(-1, "")
  local ps = reaper.GetPlayState()
  local n_items = 0
  for i = 0, reaper.CountTracks(0) - 1 do n_items = n_items + reaper.CountTrackMediaItems(reaper.GetTrack(0, i)) end
  local _, n_mark, n_rgn = reaper.CountProjectMarkers(0)
  local playpos = (ps & 1 == 1) and reaper.GetPlayPosition() or reaper.GetCursorPosition()
  return {
    bridge_version = VERSION, project = path, unsaved_changes = reaper.IsProjectDirty(0) == 1,
    playing = ps & 1 == 1, paused = ps & 2 == 2, recording = ps & 4 == 4,
    position_s = playpos, position_tc = tc(playpos),
    edit_cursor_s = reaper.GetCursorPosition(), tempo_bpm = reaper.Master_GetTempo(),
    tracks = reaper.CountTracks(0), items = n_items, markers = n_mark, regions = n_rgn,
    auto_stop_at_s = stop_at or NULL,
    frame_rate = (reaper.TimeMap_curFrameRate(0)),
  }
end

function CMD.tracks()
  local out = arr()
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local n, nm = reaper.CountTrackMediaItems(tr), 0
    for j = 0, n - 1 do
      if reaper.GetMediaItemInfo_Value(reaper.GetTrackMediaItem(tr, j), "B_MUTE") == 1 then nm = nm + 1 end
    end
    local parent = reaper.GetParentTrack(tr)
    out[#out + 1] = {
      index = i + 1, name = track_name(tr), parent = parent and track_name(parent) or "",
      folder_depth = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_FOLDERDEPTH")),
      muted = reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1, muted_effective = eff_mute(tr), solo = reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0,
      items = n, muted_items = nm,
    }
  end
  return out
end

function CMD.items(a)
  local t0, t1 = tonumber(a.start_s) or 0, tonumber(a.end_s) or math.huge
  local filt = (a.track_contains or ""):lower()
  local incl_muted = a.include_muted == "1"
  local limit = math.min(tonumber(a.limit) or 300, MAX_ITEMS)
  local out, total = arr(), 0
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if filt == "" or track_name(tr):lower():find(filt, 1, true) then
      local tm = eff_mute(tr)
      for j = 0, reaper.CountTrackMediaItems(tr) - 1 do
        local it = reaper.GetTrackMediaItem(tr, j)
        local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
        local e = pos + reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
        local m = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1 or tm
        if e > t0 and pos < t1 and (incl_muted or not m) then
          total = total + 1
          if #out < limit then out[#out + 1] = item_row(tr, i + 1, it) end
        end
      end
    end
  end
  return { items = out, returned = #out, matched = total, truncated = total > #out }
end

function CMD.markers()
  local out = arr()
  local _, nm, nr = reaper.CountProjectMarkers(0)
  for i = 0, nm + nr - 1 do
    local _, isrgn, pos, rend, name, idx = reaper.EnumProjectMarkers3(0, i)
    out[#out + 1] = {
      kind = isrgn and "region" or "marker", number = idx, name = name,
      start_s = pos, start_tc = tc(pos), end_s = isrgn and rend or NULL, end_tc = isrgn and tc(rend) or NULL,
    }
  end
  return out
end

function CMD.transport(a)
  local act = a.action
  stop_at = nil
  if act == "play" then reaper.OnPlayButton()
  elseif act == "stop" then reaper.OnStopButton()
  elseif act == "pause" then reaper.OnPauseButton()
  else error("action must be play, stop or pause") end
  return CMD.status()
end

function CMD.seek(a)
  local p = tonumber(a.position_s)
  if not p or p < 0 then error("position_s must be a number >= 0") end
  stop_at = nil
  reaper.SetEditCurPos(p, true, true)
  if a.play == "1" and reaper.GetPlayState() & 1 == 0 then reaper.OnPlayButton() end
  return CMD.status()
end

function CMD.play_range(a)
  local s, e = tonumber(a.start_s), tonumber(a.end_s)
  if not s or not e or e <= s then error("need start_s < end_s") end
  if e - s > 600 then error("range longer than 600 s") end
  reaper.OnStopButton()
  reaper.SetEditCurPos(s, true, true)
  reaper.OnPlayButton()
  stop_at = e
  return CMD.status()
end

-- Reload this script from disk (picks up new commands without restarting REAPER).
function CMD.reload()
  if not SELF then error("script path unknown; run the bridge from a file") end
  local f = io.open(SELF, "r"); if not f then error("cannot read " .. SELF) end
  local code = f:read("*a"); f:close()
  local ok, err = load(code, "@" .. SELF)
  if not ok then error("new bridge file does not compile: " .. tostring(err)) end
  reload_pending = true
  return { reloading = true, from_version = VERSION, path = SELF }
end

-- Narrow write: add one marker. Idempotent on (name, position within 1 ms).
function CMD.add_marker(a)
  local p = tonumber(a.position_s)
  if not p or p < 0 then error("position_s must be a number >= 0") end
  local name = a.name or ""
  if name == "" or #name > 128 then error("name must be 1..128 characters") end
  local col = 0
  if a.color and a.color ~= "" then
    local r, g, b = a.color:match("^#?(%x%x)(%x%x)(%x%x)$")
    if not r then error("color must be #RRGGBB") end
    col = reaper.ColorToNative(tonumber(r, 16), tonumber(g, 16), tonumber(b, 16)) | 0x1000000
  end
  local _, nm, nr = reaper.CountProjectMarkers(0)
  for i = 0, nm + nr - 1 do
    local _, isrgn, pos, _, n, idx = reaper.EnumProjectMarkers3(0, i)
    if not isrgn and n == name and math.abs(pos - p) < 0.001 then
      return { created = false, number = idx, name = name, start_s = pos, start_tc = tc(pos),
               unsaved_changes = reaper.IsProjectDirty(0) == 1 }
    end
  end
  reaper.Undo_BeginBlock()
  local idx = reaper.AddProjectMarker2(0, false, p, 0, name, -1, col)
  reaper.UpdateArrange()
  reaper.Undo_EndBlock("IQALA bridge: add marker " .. name, -1)
  if idx < 0 then error("AddProjectMarker2 failed") end
  return { created = true, number = idx, name = name, start_s = p, start_tc = tc(p),
           unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end


-- Narrow write: add one region from start_s..end_s, or from the current time selection when both
-- are absent. Idempotent on (name, start and end within 1 ms). One undo step; never saves.
function CMD.add_region(a)
  local name = a.name or ""
  if name == "" or #name > 128 then error("name must be 1..128 characters") end
  local col = 0
  if a.color and a.color ~= "" then
    local r, g, b = a.color:match("^#?(%x%x)(%x%x)(%x%x)$")
    if not r then error("color must be #RRGGBB") end
    col = reaper.ColorToNative(tonumber(r, 16), tonumber(g, 16), tonumber(b, 16)) | 0x1000000
  end
  local from_selection = a.start_s == nil and a.end_s == nil
  local s, e = tonumber(a.start_s), tonumber(a.end_s)
  if from_selection then
    s, e = reaper.GetSet_LoopTimeRange2(0, false, false, 0, 0, false)
  end
  if not s or not e or s < 0 or e <= s then
    error(from_selection and "no time selection (start and end omitted)" or "need 0 <= start_s < end_s")
  end
  local existing = nil
  local _, nm, nr = reaper.CountProjectMarkers(0)
  for i = 0, nm + nr - 1 do
    local _, isrgn, pos, rend, n, idx = reaper.EnumProjectMarkers3(0, i)
    if existing == nil and isrgn and n == name and math.abs(pos - s) < 0.001 and math.abs(rend - e) < 0.001 then
      existing = idx
    end
  end
  local created = existing == nil
  local number = existing
  if created then
    reaper.Undo_BeginBlock()
    number = reaper.AddProjectMarker2(0, true, s, e, name, -1, col)
    reaper.UpdateArrange()
    reaper.Undo_EndBlock("IQALA bridge: add region " .. name, -1)
    if number < 0 then error("AddProjectMarker2 failed") end
  end
  return { created = created, number = number, name = name, from_selection = from_selection,
           start_s = s, start_tc = tc(s), end_s = e, end_tc = tc(e), length_s = e - s,
           unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end


-- Rename one region or marker, guarded by kind + number + exact current name (may be empty).
-- Position, length, colour and number are kept. One undo step; no-op if the name is already new_name.
function CMD.rename_region(a)
  local kind = a.kind or "region"
  if kind ~= "region" and kind ~= "marker" then error("kind must be region or marker") end
  local want = tonumber(a.number)
  if not want then error("number must be an integer") end
  local expect, new = a.expect_name or "", a.new_name or ""
  if new == "" or #new > 128 then error("new_name must be 1..128 characters") end
  local isr = kind == "region"
  local hits = {}
  local _, nm, nr = reaper.CountProjectMarkers(0)
  for i = 0, nm + nr - 1 do
    local _, isrgn, pos, rend, name, idx, color = reaper.EnumProjectMarkers3(0, i)
    if isrgn == isr and idx == want then hits[#hits + 1] = { i = i, pos = pos, rend = rend, name = name, color = color } end
  end
  if #hits == 0 then error(kind .. " " .. want .. " not found") end
  if #hits > 1 then error(kind .. " number " .. want .. " is not unique (" .. #hits .. " found); renumber in REAPER first") end
  local h = hits[1]
  local res = { kind = kind, number = want, start_s = h.pos, start_tc = tc(h.pos),
                end_s = isr and h.rend or NULL, end_tc = isr and tc(h.rend) or NULL }
  if h.name == new then
    res.renamed = false; res.name = new
  else
    if h.name ~= expect then error(kind .. " " .. want .. " is named '" .. h.name .. "', not '" .. expect .. "'") end
    reaper.Undo_BeginBlock()
    local ok = reaper.SetProjectMarkerByIndex2(0, h.i, isr, h.pos, isr and h.rend or 0, want, new, h.color, 0)
    reaper.UpdateArrange()
    reaper.Undo_EndBlock("IQALA bridge: rename " .. kind .. " " .. want, -1)
    if ok == false then error("SetProjectMarkerByIndex2 failed") end
    res.renamed = true; res.old_name = h.name; res.name = new
  end
  res.unsaved_changes = reaper.IsProjectDirty(0) == 1
  return res
end

-- Narrow write: save active project to its existing .RPP path (no Save As dialog).
function CMD.save(a)
  if reaper.GetPlayState() & 4 == 4 then error("REAPER is recording; refusing to save") end
  local _, path = reaper.EnumProjects(-1, "")
  if not path or path == "" then error("unsaved project has no file path; save manually first") end
  local was_dirty = reaper.IsProjectDirty(0) == 1
  local force = a.force == "1"
  if not was_dirty and not force then
    return { saved = false, already_clean = true, project = path, unsaved_changes = false }
  end
  reaper.Main_SaveProject(0, false)
  local dirty_after = reaper.IsProjectDirty(0) == 1
  if dirty_after then error("Main_SaveProject did not clear unsaved_changes") end
  return { saved = true, already_clean = false, project = path, unsaved_changes = false }
end

---------------------------------------------------------------- v1.2: selection, item props, render
local function db(v) if not v or v <= 0 then return NULL end return 20 * math.log(v, 10) end

local function item_props(tr, ti, it)
  local r = item_row(tr, ti, it)
  local _, guid = reaper.GetSetMediaItemInfo_String(it, "GUID", "", false)
  local g = function(k) return reaper.GetMediaItemInfo_Value(it, k) end
  r.guid = guid
  r.selected = g("B_UISEL") == 1
  r.locked = g("C_LOCK") & 1 == 1
  r.loop_source = g("B_LOOPSRC") == 1
  r.item_vol_db = db(g("D_VOL"))
  r.fade_in_s = g("D_FADEINLEN"); r.fade_in_auto_s = g("D_FADEINLEN_AUTO"); r.fade_in_shape = math.floor(g("C_FADEINSHAPE"))
  r.fade_out_s = g("D_FADEOUTLEN"); r.fade_out_auto_s = g("D_FADEOUTLEN_AUTO"); r.fade_out_shape = math.floor(g("C_FADEOUTSHAPE"))
  r.snap_offset_s = g("D_SNAPOFFSET")
  local take = reaper.GetActiveTake(it)
  if take then
    local t = function(k) return reaper.GetMediaItemTakeInfo_Value(take, k) end
    r.take_vol_db = db(math.abs(t("D_VOL"))); r.take_polarity_flipped = t("D_VOL") < 0
    r.take_pan = t("D_PAN"); r.take_start_offset_s = t("D_STARTOFFS")
    r.playrate = t("D_PLAYRATE"); r.pitch_semitones = t("D_PITCH")
    r.takes = reaper.CountTakes(it)
    r.take_fx = reaper.TakeFX_GetCount(take)
  end
  return r
end

local function track_num(tr) return math.floor(reaper.GetMediaTrackInfo_Value(tr, "IP_TRACKNUMBER")) end

function CMD.selection(a)
  local limit = math.min(tonumber(a.limit) or 200, MAX_ITEMS)
  local ts, te = reaper.GetSet_LoopTimeRange2(0, false, false, 0, 0, false)
  local n = reaper.CountSelectedMediaItems(0)
  local items = arr()
  for i = 0, math.min(n, limit) - 1 do
    local it = reaper.GetSelectedMediaItem(0, i)
    local tr = reaper.GetMediaItem_Track(it)
    items[#items + 1] = item_row(tr, track_num(tr), it)
  end
  local tracks = arr()
  for i = 0, reaper.CountSelectedTracks(0) - 1 do
    local tr = reaper.GetSelectedTrack(0, i)
    tracks[#tracks + 1] = { index = track_num(tr), name = track_name(tr) }
  end
  local cur = reaper.GetCursorPosition()
  local _, rgn = reaper.GetLastMarkerAndCurRegion(0, cur)
  local region = NULL
  if rgn >= 0 then
    local _, _, rs, re_, rn, ridx = reaper.EnumProjectMarkers3(0, rgn)
    region = { number = ridx, name = rn, start_s = rs, end_s = re_, start_tc = tc(rs), end_tc = tc(re_) }
  end
  return {
    time_selection = (te > ts) and { start_s = ts, end_s = te, start_tc = tc(ts), end_tc = tc(te), length_s = te - ts } or NULL,
    edit_cursor_s = cur, edit_cursor_tc = tc(cur), region_at_cursor = region,
    selected_items = items, selected_item_count = n, truncated = n > #items,
    selected_tracks = tracks,
  }
end

function CMD.item_props(a)
  local limit = math.min(tonumber(a.limit) or 100, MAX_ITEMS)
  local out, total = arr(), 0
  if a.selected == "1" then
    local n = reaper.CountSelectedMediaItems(0)
    for i = 0, n - 1 do
      local it = reaper.GetSelectedMediaItem(0, i)
      total = total + 1
      if #out < limit then local tr = reaper.GetMediaItem_Track(it); out[#out + 1] = item_props(tr, track_num(tr), it) end
    end
  else
    local t0, t1 = tonumber(a.start_s) or 0, tonumber(a.end_s) or math.huge
    local filt = (a.track_contains or ""):lower()
    local incl_muted = a.include_muted == "1"
    for i = 0, reaper.CountTracks(0) - 1 do
      local tr = reaper.GetTrack(0, i)
      if filt == "" or track_name(tr):lower():find(filt, 1, true) then
        local tm = eff_mute(tr)
        for j = 0, reaper.CountTrackMediaItems(tr) - 1 do
          local it = reaper.GetTrackMediaItem(tr, j)
          local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
          local e = pos + reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
          local m = reaper.GetMediaItemInfo_Value(it, "B_MUTE") == 1 or tm
          if e > t0 and pos < t1 and (incl_muted or not m) then
            total = total + 1
            if #out < limit then out[#out + 1] = item_props(tr, i + 1, it) end
          end
        end
      end
    end
  end
  return { items = out, returned = #out, matched = total, truncated = total > #out }
end

-- v1.9: list track FX (read-only). Filters: track name, FX name, tracks outside any folder.
-- Input (record) FX are included with input_fx = true. Master track is index 0 when include_master.
local function fx_rows(tr, ti, out, filt_fx, limit, total)
  local function add(idx, is_input)
    local _, nm = reaper.TrackFX_GetFXName(tr, idx, "")
    if filt_fx == "" or nm:lower():find(filt_fx, 1, true) then
      total = total + 1
      if #out < limit then
        local parent = reaper.GetParentTrack(tr)
        out[#out + 1] = {
          track_index = ti, track = ti == 0 and "MASTER" or track_name(tr),
          parent = parent and track_name(parent) or "",
          is_folder = ti > 0 and reaper.GetMediaTrackInfo_Value(tr, "I_FOLDERDEPTH") == 1,
          track_muted = ti > 0 and eff_mute(tr) or false,
          fx_index = (is_input and idx - 0x1000000 or idx) + 1, input_fx = is_input, name = nm,
          enabled = reaper.TrackFX_GetEnabled(tr, idx), offline = reaper.TrackFX_GetOffline(tr, idx),
        }
      end
    end
  end
  for i = 0, reaper.TrackFX_GetCount(tr) - 1 do add(i, false) end
  for i = 0, reaper.TrackFX_GetRecCount(tr) - 1 do add(0x1000000 + i, true) end
  return total
end

function CMD.list_fx(a)
  local limit = math.min(tonumber(a.limit) or 500, MAX_ITEMS)
  local filt_tr, filt_fx = (a.track_contains or ""):lower(), (a.fx_contains or ""):lower()
  local outside = a.outside_folders == "1"
  local out, total = arr(), 0
  if a.include_master == "1" and filt_tr == "" and not outside then
    total = fx_rows(reaper.GetMasterTrack(0), 0, out, filt_fx, limit, total)
  end
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if (filt_tr == "" or track_name(tr):lower():find(filt_tr, 1, true))
        and (not outside or reaper.GetParentTrack(tr) == nil) then
      total = fx_rows(tr, i + 1, out, filt_fx, limit, total)
    end
  end
  return { fx = out, returned = #out, matched = total, truncated = total > #out }
end

-- Render the master mix of [start_s, end_s] to a WAV. Project render settings are saved first
-- and restored afterwards, even if the render fails. Normalize, dither and tail are off so
-- levels measured from the file match the session.
local RENDER_NUM = { "RENDER_BOUNDSFLAG", "RENDER_STARTPOS", "RENDER_ENDPOS", "RENDER_SETTINGS",
  "RENDER_SRATE", "RENDER_CHANNELS", "RENDER_ADDTOPROJ", "RENDER_TAILFLAG", "RENDER_NORMALIZE", "RENDER_DITHER" }
local RENDER_STR = { "RENDER_FILE", "RENDER_PATTERN", "RENDER_FORMAT", "RENDER_FORMAT2" }
local WAV24 = "ZXZhdxgAAA==" -- WAV, 24-bit PCM

-- v1.4: mixer state that changes what a master render contains
local function mix_state()
  local solo, muted = {}, 0
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if reaper.GetMediaTrackInfo_Value(tr, "I_SOLO") > 0 then
      local _, n = reaper.GetTrackName(tr); solo[#solo + 1] = { index = i + 1, name = n }
    end
    if reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") == 1 then muted = muted + 1 end
  end
  return solo, muted
end

-- v1.11: Preferences > Media "Set media items offline when stopped and application is not active"
-- (config var offlineinact, on by default). The bridge renders while REAPER is in the background,
-- so audio files go offline and their items render SILENT (only MIDI and video audio remain).
-- Found 2026-12-04 on a feature-film session: bridge renders had silent holes until the option was turned off.
local function offline_when_inactive()
  if not reaper.get_config_var_string then return nil end
  local ok, v = reaper.get_config_var_string("offlineinact")
  if not ok then return nil end
  return tonumber(v) ~= 0
end

function CMD.render_range(a)
  local s, e = tonumber(a.start_s), tonumber(a.end_s)
  if not s or not e or e <= s then error("need start_s < end_s") end
  if e - s > 600 then error("range longer than 600 s") end
  if reaper.GetPlayState() & 4 == 4 then error("REAPER is recording; refusing to render") end
  local off = offline_when_inactive()
  if off ~= false then
    error((off and "Preferences > Media 'Set media items offline when stopped and application is not active' is ON"
      or "cannot read config var offlineinact (REAPER too old?)")
      .. ": a background render would drop all audio-file items. Turn that option off, then render again.")
  end
  local srate = math.floor(tonumber(a.srate) or 48000)
  local ch = math.floor(tonumber(a.channels) or 2)
  if ch ~= 1 and ch ~= 2 then error("channels must be 1 or 2") end
  -- v1.3: default = <project folder>/_assistant/renders; relative dir is relative to the project folder
  local _, projfn = reaper.EnumProjects(-1, "")
  local projdir = (projfn or ""):match("^(.*)[/\\][^/\\]*$")
  local dir = a.dir
  if dir and dir:find("%.%.") then error("folder must not contain ..") end
  if dir and not dir:match("^/") then
    if not projdir then error("relative folder needs a saved project") end
    dir = projdir .. "/" .. dir
  end
  dir = dir or (projdir and (projdir .. "/_assistant/renders")) or (DIR .. "/renders")
  local name = (a.name or ""):gsub("[^%w%-_]", "_")
  if name == "" then name = string.format("r_%07.2f_%07.2f", s, e):gsub("%.", "p") end
  name = name .. "_" .. os.date("%H%M%S")
  os.execute('mkdir -p "' .. dir .. '"')
  local was_dirty = reaper.IsProjectDirty(0) == 1
  local saved_n, saved_s = {}, {}
  for _, k in ipairs(RENDER_NUM) do saved_n[k] = reaper.GetSetProjectInfo(0, k, 0, false) end
  for _, k in ipairs(RENDER_STR) do local _, v = reaper.GetSetProjectInfo_String(0, k, "", false); saved_s[k] = v end
  -- v1.3: optional master FX bypass for the render only (restored afterwards)
  local master, fx_saved = reaper.GetMasterTrack(0), nil
  if a.master_fx == "bypass" then
    fx_saved = {}
    for i = 0, reaper.TrackFX_GetCount(master) - 1 do
      fx_saved[i] = reaper.TrackFX_GetEnabled(master, i)
      reaper.TrackFX_SetEnabled(master, i, false)
    end
  elseif a.master_fx and a.master_fx ~= "on" then error("master_fx must be on or bypass") end
  local solo_at_render, muted_at_render = mix_state()
  local used = nil
  local _, active_proj = reaper.EnumProjects(-1, "")
  local n_open = 0; while reaper.EnumProjects(n_open, "") do n_open = n_open + 1 end
  local t_start = reaper.time_precise()
  local ok, err = pcall(function()
    local set = function(k, v) reaper.GetSetProjectInfo(0, k, v, true) end
    set("RENDER_BOUNDSFLAG", 0); set("RENDER_STARTPOS", s); set("RENDER_ENDPOS", e)
    set("RENDER_SETTINGS", 0); set("RENDER_SRATE", srate); set("RENDER_CHANNELS", ch)
    set("RENDER_ADDTOPROJ", 0); set("RENDER_TAILFLAG", 0); set("RENDER_NORMALIZE", 0); set("RENDER_DITHER", 0)
    reaper.GetSetProjectInfo_String(0, "RENDER_FILE", dir, true)
    reaper.GetSetProjectInfo_String(0, "RENDER_PATTERN", name, true)
    reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT", WAV24, true)
    reaper.GetSetProjectInfo_String(0, "RENDER_FORMAT2", "", true)
    -- v1.5: read back what REAPER will actually use, right before rendering
    used = {}
    for _, k in ipairs(RENDER_NUM) do used[k] = reaper.GetSetProjectInfo(0, k, 0, false) end
    for _, k in ipairs(RENDER_STR) do if k ~= "RENDER_FORMAT" then local _, v = reaper.GetSetProjectInfo_String(0, k, "", false); used[k] = v end end
    reaper.Main_OnCommand(42230, 0) -- Render project, most recent settings, auto-close dialog
  end)
  for _, k in ipairs(RENDER_NUM) do reaper.GetSetProjectInfo(0, k, saved_n[k], true) end
  for _, k in ipairs(RENDER_STR) do reaper.GetSetProjectInfo_String(0, k, saved_s[k], true) end
  if fx_saved then for i, en in pairs(fx_saved) do reaper.TrackFX_SetEnabled(master, i, en) end end
  if not ok then error("render failed: " .. tostring(err)) end
  local path = dir .. "/" .. name .. ".wav"
  local f = io.open(path, "rb")
  if not f then error("render produced no file at " .. path) end
  local size = f:seek("end"); f:close()
  return { path = path, bytes = size, start_s = s, end_s = e, start_tc = tc(s), end_tc = tc(e),
           length_s = e - s, srate = srate, channels = ch, bits = 24,
           render_seconds = reaper.time_precise() - t_start,
           render_settings_restored = true, master_fx = a.master_fx or "on",
           soloed_tracks = solo_at_render, muted_track_count = muted_at_render,
           diag = { active_project = active_proj, open_projects = n_open, used = used,
                    original = (function() local o = {} for k, v in pairs(saved_n) do o[k] = v end
                                for k, v in pairs(saved_s) do if k ~= "RENDER_FORMAT" and k ~= "RENDER_FORMAT2" then o[k] = v end end return o end)() },
           warning = (#solo_at_render > 0) and "SOLO active during render: output is NOT the full mix" or nil,
           unsaved_changes = reaper.IsProjectDirty(0) == 1, was_unsaved_before = was_dirty }
end

---------------------------------------------------------------- v1.7: move item, rename / delete track
-- Tracks are addressed by 1-based index plus the exact current name (guard against shifted indices).
-- Items are addressed by GUID (from item_props). Each command is one undo step; nothing is saved.
local function guarded_track(index, expect)
  local i = math.floor(tonumber(index) or 0)
  if i < 1 or i > reaper.CountTracks(0) then error("track index out of range: " .. tostring(index)) end
  local tr = reaper.GetTrack(0, i - 1)
  local nm = track_name(tr)
  if nm ~= (expect or "") then error(string.format("track %d is named %q, not %q; re-list tracks", i, nm, expect or "")) end
  return tr, i
end

local function find_item(guid)
  for i = 0, reaper.CountMediaItems(0) - 1 do
    local it = reaper.GetMediaItem(0, i)
    local _, g = reaper.GetSetMediaItemInfo_String(it, "GUID", "", false)
    if g == guid then return it end
  end
  error("no item with GUID " .. tostring(guid))
end

function CMD.move_items(a)
  local dst, di = guarded_track(a.track, a.expect_name)
  local guids = {}
  for g in (a.guids or ""):gmatch("[^,]+") do guids[#guids + 1] = g end
  if #guids == 0 then error("no item GUIDs given") end
  local items = {}
  for k, g in ipairs(guids) do items[k] = find_item(g) end -- resolve all before changing anything
  local out = arr()
  reaper.Undo_BeginBlock()
  for k, it in ipairs(items) do
    local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
    local from = track_num(reaper.GetMediaItem_Track(it))
    local moved = reaper.MoveMediaItemToTrack(it, dst)
    out[#out + 1] = { guid = guids[k], moved = moved, from_track = from, to_track = di,
                      start_s = reaper.GetMediaItemInfo_Value(it, "D_POSITION"), start_before_s = pos }
  end
  reaper.UpdateArrange()
  reaper.Undo_EndBlock("IQALA bridge: move items to track " .. di, -1)
  return { items = out, unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

-- Delete media items by GUID, guarded by the exact active-take name every item must carry.
-- All GUIDs are resolved and checked before anything is deleted; one undo step; never saves.
function CMD.delete_items(a)
  local want = a.expect_take or ""
  if want == "" then error("expect_take must be the exact take name") end
  local guids = {}
  for g in (a.guids or ""):gmatch("[^,]+") do guids[#guids + 1] = g end
  if #guids == 0 then error("no item GUIDs given") end
  local items = {}
  for k, g in ipairs(guids) do
    local it = find_item(g)
    local tk = reaper.GetActiveTake(it)
    local nm = tk and reaper.GetTakeName(tk) or ""
    if nm ~= want then error(string.format("item %s has take %q, not %q; nothing deleted", g, nm, want)) end
    items[k] = it
  end
  local out = arr()
  reaper.Undo_BeginBlock()
  for k, it in ipairs(items) do
    local tr = reaper.GetMediaItem_Track(it)
    local pos = reaper.GetMediaItemInfo_Value(it, "D_POSITION")
    local len = reaper.GetMediaItemInfo_Value(it, "D_LENGTH")
    out[#out + 1] = { guid = guids[k], track = track_num(tr), track_name = track_name(tr), take = want,
                      start_s = pos, start_tc = tc(pos), end_s = pos + len, end_tc = tc(pos + len),
                      deleted = reaper.DeleteTrackMediaItem(tr, it) }
  end
  reaper.UpdateArrange()
  reaper.Undo_EndBlock("IQALA bridge: delete " .. #items .. " item(s)", -1)
  return { items = out, unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

function CMD.rename_track(a)
  local tr, i = guarded_track(a.track, a.expect_name)
  local new = a.new_name or ""
  if new == "" or #new > 128 then error("new_name must be 1..128 characters") end
  reaper.Undo_BeginBlock()
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", new, true)
  reaper.Undo_EndBlock("IQALA bridge: rename track " .. i, -1)
  return { index = i, old_name = a.expect_name, name = track_name(tr), unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

-- Deletes only an empty, non-folder track (no items, folder depth 0), so no media or folder structure is lost.
function CMD.delete_track(a)
  local tr, i = guarded_track(a.track, a.expect_name)
  local n = reaper.CountTrackMediaItems(tr)
  if n > 0 then error(string.format("track %d still has %d items; move them first", i, n)) end
  local depth = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_FOLDERDEPTH"))
  if depth ~= 0 then error(string.format("track %d has folder depth %d (folder start/end); fix folders in REAPER", i, depth)) end
  local fx = reaper.TrackFX_GetCount(tr)
  local sends = reaper.GetTrackNumSends(tr, 0) + reaper.GetTrackNumSends(tr, -1)
  reaper.Undo_BeginBlock()
  reaper.DeleteTrack(tr)
  reaper.UpdateArrange()
  reaper.Undo_EndBlock("IQALA bridge: delete track " .. i, -1)
  return { deleted = true, index = i, name = a.expect_name, fx_removed = fx, sends_receives_removed = sends,
           tracks = reaper.CountTracks(0), unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

---------------------------------------------------------------- v1.8: add track with item, copy items
local AUDIO_EXT = { wav = true, aif = true, aiff = true, mp3 = true, flac = true, ogg = true }

local function find_track_by_name(name)
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if track_name(tr) == name then return tr, i + 1 end
  end
  return nil, nil
end

-- New track at index 0 (outside folders) holding one audio file. Idempotent: an existing track with
-- this name is never changed. Alignment: align_offset_s (time inside the file) lands on align_at_s,
-- and the snap offset is set there. Built fully before any change, so a bad file changes nothing.
function CMD.add_track_with_item(a)
  local name = a.track_name or ""
  if name == "" or #name > 128 then error("track_name must be 1..128 characters") end
  local existing, ei = find_track_by_name(name)
  if existing then
    return { created = false, reason = "track exists; nothing changed", track = ei, items = reaper.CountTrackMediaItems(existing) }
  end
  local path = a.file or ""
  if not path:match("^/") then
    local _, projfn = reaper.EnumProjects(-1, "")
    local projdir = (projfn or ""):match("^(.*)[/\\][^/\\]*$")
    if not projdir then error("relative file needs a saved project") end
    path = projdir .. "/" .. path
  end
  local ext = (path:match("%.([%w]+)$") or ""):lower()
  if not AUDIO_EXT[ext] then error("file must be audio (wav aif aiff mp3 flac ogg): " .. path) end
  if not reaper.file_exists(path) then error("file not found: " .. path) end
  local src = reaper.PCM_Source_CreateFromFile(path)
  local srclen = src and reaper.GetMediaSourceLength(src) or 0
  if srclen <= 0 then
    if src then reaper.PCM_Source_Destroy(src) end
    error("REAPER cannot read this file: " .. path)
  end
  local offs = tonumber(a.take_offset_s) or 0
  local len = tonumber(a.length_s) or (srclen - offs)
  local snap = 0
  local pos = tonumber(a.position_s)
  if a.align_at_s then
    local at, ao = tonumber(a.align_at_s), tonumber(a.align_offset_s) or 0
    snap = ao - offs
    pos = at - snap
    if snap < 0 or snap > len then error("align_offset_s must lie inside the used part of the file") end
  end
  local problem = (not pos and "give position or align_at") or (pos < 0 and "item would start before 0")
    or ((offs < 0 or offs >= srclen) and "take_offset_s outside the file")
    or ((len <= 0 or offs + len > srclen + 1e-6) and "length_s runs past the end of the file")
  if problem then reaper.PCM_Source_Destroy(src); error(problem) end
  reaper.Undo_BeginBlock()
  reaper.PreventUIRefresh(1)
  reaper.InsertTrackAtIndex(0, true)
  local tr = reaper.GetTrack(0, 0)
  reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", name, true)
  reaper.SetMediaTrackInfo_Value(tr, "I_FOLDERDEPTH", 0)
  reaper.SetMediaTrackInfo_Value(tr, "D_VOL", 10 ^ ((tonumber(a.track_volume_db) or 0) / 20))
  reaper.SetMediaTrackInfo_Value(tr, "B_MUTE", a.mute_track == "1" and 1 or 0)
  local it = reaper.AddMediaItemToTrack(tr)
  local tk = reaper.AddTakeToMediaItem(it)
  reaper.SetMediaItemTake_Source(tk, src)
  reaper.SetMediaItemTakeInfo_Value(tk, "D_STARTOFFS", offs)
  reaper.GetSetMediaItemTakeInfo_String(tk, "P_NAME", a.take_name or path:match("[^/\\]+$"), true)
  reaper.SetMediaItemInfo_Value(it, "D_POSITION", pos)
  reaper.SetMediaItemInfo_Value(it, "D_LENGTH", len)
  reaper.SetMediaItemInfo_Value(it, "D_SNAPOFFSET", snap)
  reaper.SetMediaItemInfo_Value(it, "D_FADEINLEN", tonumber(a.fade_in_s) or 0)
  reaper.SetMediaItemInfo_Value(it, "D_FADEOUTLEN", tonumber(a.fade_out_s) or 0)
  reaper.PreventUIRefresh(-1)
  reaper.UpdateArrange()
  reaper.Undo_EndBlock("IQALA bridge: add track " .. name, -1)
  local _, guid = reaper.GetSetMediaItemInfo_String(it, "GUID", "", false)
  return { created = true, track = 1, track_name = name, guid = guid, file = path,
           start_s = pos, start_tc = tc(pos), end_s = pos + len, snap_s = pos + snap, snap_tc = tc(pos + snap),
           source_length_s = srclen, unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

-- Copy one item (by GUID) to one or more times, on its own track or a guarded target track.
-- anchor=start: the copy starts at the time; anchor=snap: the copy's snap point lands there.
-- Idempotent per time: skipped if the target track already has an item from the same source within
-- ±1 frame of the project frame rate (timecodes written with 2 decimals still match).
local function item_source(it)
  local tk = reaper.GetActiveTake(it)
  local s = tk and reaper.GetMediaItemTake_Source(tk)
  if not s then return "" end
  local p = reaper.GetMediaSourceParent(s)
  while p do s = p; p = reaper.GetMediaSourceParent(s) end
  return reaper.GetMediaSourceFileName(s, "") or ""
end

function CMD.copy_items(a)
  local src_it = find_item(a.guid)
  local dst = reaper.GetMediaItem_Track(src_it)
  if a.track then dst = guarded_track(a.track, a.expect_name) end
  local times = {}
  for t in (a.times_s or ""):gmatch("[^,]+") do
    local v = tonumber(t)
    if not v then error("bad time " .. t) end
    times[#times + 1] = v
  end
  if #times == 0 then error("no times given") end
  local snap = reaper.GetMediaItemInfo_Value(src_it, "D_SNAPOFFSET")
  local shift = (a.anchor == "snap") and snap or 0
  for _, t in ipairs(times) do if t - shift < 0 then error("a copy would start before 0") end end
  local srcfile = item_source(src_it)
  local _, chunk = reaper.GetItemStateChunk(src_it, "", false)
  chunk = chunk:gsub("\n%s*IGUID [^\n]*", ""):gsub("\n%s*GUID [^\n]*", "")
  local fps = reaper.TimeMap_curFrameRate(0)
  local tol = 1 / ((fps and fps > 0) and fps or 24)
  local out, todo = arr(), {}
  for k, t in ipairs(times) do -- plan first: which times already hold this source
    local pos = t - shift
    for j = 0, reaper.CountTrackMediaItems(dst) - 1 do
      local x = reaper.GetTrackMediaItem(dst, j)
      if math.abs(reaper.GetMediaItemInfo_Value(x, "D_POSITION") - pos) < tol and item_source(x) == srcfile then
        local _, g = reaper.GetSetMediaItemInfo_String(x, "GUID", "", false)
        out[k] = { created = false, guid = g, start_s = pos, start_tc = tc(pos), reason = "same source already there (±1 frame)" }
      end
    end
    if not out[k] then todo[#todo + 1] = k end
  end
  if #todo > 0 then
    reaper.Undo_BeginBlock()
    reaper.PreventUIRefresh(1)
    for _, k in ipairs(todo) do
      local pos = times[k] - shift
      local it = reaper.AddMediaItemToTrack(dst)
      reaper.SetItemStateChunk(it, chunk, false)
      reaper.SetMediaItemInfo_Value(it, "D_POSITION", pos)
      reaper.SetMediaItemInfo_Value(it, "B_UISEL", 0)
      local _, g = reaper.GetSetMediaItemInfo_String(it, "GUID", "", false)
      out[k] = { created = true, guid = g, start_s = pos, start_tc = tc(pos), snap_tc = tc(pos + snap) }
    end
    reaper.PreventUIRefresh(-1)
    reaper.UpdateArrange()
    reaper.Undo_EndBlock("IQALA bridge: copy item x" .. #todo, -1)
  end
  return { copies = out, track = track_num(dst), track_name = track_name(dst), unsaved_changes = reaper.IsProjectDirty(0) == 1 }
end

---------------------------------------------------------------- IPC loop
local function read_file(p)
  local f = io.open(p, "r"); if not f then return nil end
  local s = f:read("*a"); f:close(); return s
end

local function handle(txt)
  local lines = {}
  for ln in (txt .. "\n"):gmatch("(.-)\n") do lines[#lines + 1] = ln end
  local id, cmd, args = lines[1] or "", lines[2] or "", {}
  for k = 3, #lines do
    local key, val = lines[k]:match("^([%w_]+)=(.*)$")
    if key then args[key] = val end
  end
  local fn = CMD[cmd]
  local ok, res
  if fn then ok, res = pcall(fn, args) else ok, res = false, "unknown command: " .. cmd end
  local body = ok and { id = id, ok = true, result = res } or { id = id, ok = false, error = tostring(res) }
  local f = io.open(RESP_TMP, "w"); f:write(enc(body)); f:close()
  os.rename(RESP_TMP, RESP)
end

local function loop()
  if stop_at then
    if reaper.GetPlayState() & 1 == 0 then stop_at = nil
    elseif reaper.GetPlayPosition() >= stop_at then reaper.OnStopButton(); stop_at = nil end
  end
  local txt = read_file(REQ)
  if txt then os.remove(REQ); handle(txt) end
  if reload_pending then dofile(SELF) return end -- new copy starts its own loop
  reaper.defer(loop)
end

reaper.ShowConsoleMsg("IQALA REAPER bridge v" .. VERSION .. " running. IPC: " .. DIR .. "\n")
loop()
