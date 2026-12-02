---
name: "reaper-session-edit-safe"
description: "Use before changing a REAPER session (add/move/rename tracks, copy/move items, markers, regions): bridge tools first, ReaScript when the project is open, guarded .RPP edit only when it is closed."
---

# REAPER session edits without losing work

Why: a file edit to an open project is silently overwritten the next time REAPER saves its in-memory copy. This happened three times on a real film before this rule existed.

## 0. Live bridge first

If `reaper_*` tools are present, REAPER is open and the bridge is running. Use them before reading the .RPP:

| Tool | Use for |
|---|---|
| `reaper_status` | which project is open, `unsaved_changes`, playhead, counts |
| `reaper_list_tracks` / `reaper_list_items` / `reaper_list_markers` | live state, including unsaved edits the file does not have yet |
| `reaper_seek`, `reaper_transport`, `reaper_play_range` (auto-stop) | let the composer hear a cue; it makes sound in the studio, so ask first |
| `reaper_get_selection`, `reaper_get_item_props` | what is selected; item GUID, fades, offsets, volume |
| `reaper_list_fx` | track FX: name, slot, bypassed/offline |
| `reaper_add_marker` | one marker (1 undo, idempotent) |
| `reaper_move_items`, `reaper_rename_track`, `reaper_delete_track` | move items by GUID (time unchanged); rename a track; delete an **empty, non-folder** track. Track = index + exact current name (`expect_name`). Ask first |
| `reaper_add_track_with_item`, `reaper_copy_items` | new track at index 0 with one audio file, idempotent by name; copy an item by GUID to several times, idempotent ±1 frame |
| `reaper_rename_region` | rename a region (or marker with `kind`) by number, guarded by exact current name (`""` if unnamed). Ask first |
| `reaper_save` | save the open project. Ask first |

Rules:
* The bridge edits only what these tools cover. Everything else (trims, fades, folders, FX, envelopes) goes through ReaScript (§3) or a guarded file edit (§2). Bridge edits are not saved until `reaper_save` or the composer saves.
* `unsaved_changes: true`: the file on disk is stale. Report from the bridge and remind the composer to save.
* Counts that changed between two calls were changed by the composer or by another agent through the gateway. Check `_assistant/changelog.md` first; otherwise it was the composer. Report the diff, never claim it.
* "No answer from REAPER": REAPER is closed or the Lua side is not running. Autostart runs it once; never run it a second time by hand (two instances race).

## 1. Pick the method

| Project in REAPER | Method |
|---|---|
| **Open** (default assumption) | ReaScript `.lua` in the project folder; the composer runs it (Actions > Show action list > Load ReaScript). One undo block. |
| **Closed**, composer confirmed | Guarded file edit (§2), then the composer reopens. |

If unsure, use ReaScript. After any change the composer may rearrange things: re-read before the next change; never rebuild from your last copy.

## 2. Guarded file edit (project closed only)
1. Build the edit from a fresh read of the file. Files are CRLF on Windows-made sessions: keep line endings.
2. `diff` old vs new: only the intended lines change.
3. Verify: `  <TRACK` count, `    <ITEM` count, bracket balance 0, file ends with `>`, folder balance (§4).
4. Write a backup next to it first (`<name>.RPP.bak-YYYYMMDD-<tag>`), then the edited file. If the file changed since step 1, start over.
5. Tell the composer what changed and to reopen.

## 3. ReaScript template (open project)

```lua
local function find_track(name)
  for i = 0, reaper.CountTracks(0) - 1 do
    local t = reaper.GetTrack(0, i); local _, n = reaper.GetTrackName(t)
    if n == name then return t, i end
  end
end
reaper.Undo_BeginBlock(); reaper.PreventUIRefresh(1)
-- new track at the top, outside folders (the default unless the composer says otherwise):
-- if not find_track("NAME") then reaper.InsertTrackAtIndex(0, true)
--   local t = reaper.GetTrack(0, 0); reaper.GetSetMediaTrackInfo_String(t, "P_NAME", "NAME", true) end
reaper.PreventUIRefresh(-1); reaper.UpdateArrange()
reaper.Undo_EndBlock("describe change", -1)
```

Absolute paths in scripts. Idempotent: look a track up by name before inserting.

## 4. RPP facts
* Track block `  <TRACK {GUID}` ... `  >` (2 spaces). Item `    <ITEM` ... `    >` (4). Source `      <SOURCE` ... `      >`. Count with exact indents; `strip()=='>'` mistakes the source close for the item close.
* Folders: `ISBUS a b`, the **second** field is the depth delta (+1 opens, -1/-2 closes). Sum over all tracks is 0 and never negative.
* Never delete or move folder parents. To declutter, hide in place (`SHOWINMIX` fields 1 and 4 = 0).
* Item: `POSITION`, `LENGTH` (timeline s), `SOFFS` (source offset), `SNAPOFFS`, `PLAYRATE rate preserve pitch`, `FADEIN/FADEOUT 1 len`, `IGUID` (item id).
* Track `VOLPAN v`: linear gain, dB = 20·log10(v). `MUTESOLO 1 0 0` = muted.
* Markers: `MARKER id pos name flag ...`; a region is a start line with flag 1 and an end line `MARKER id pos "" 1`. Marker and region ids can repeat.
* Relative `FILE "SFX/x.wav"` paths resolve from the project folder.

## 5. Report
Method used, exact changes (track names, positions as TC, frames truncated), counts before/after, backup name, and what the composer must do (run script / reopen / save).
