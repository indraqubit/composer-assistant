# REAPER bridge (MCP)

Membaca state session REAPER, mengendalikan transport, dan beberapa tulis yang sempit: masing-masing satu undo dan tidak menyimpan sendiri. Hapus item hanya by GUID + nama take persis. Tidak pernah mengubah FX. Tanpa port jaringan, tanpa dependensi: Python stdlib + satu ReaScript Lua.

```
agent ──MCP stdio──> server.py ──file──> ~/.iqala_reaper_bridge/req.txt ──> iqala_reaper_bridge.lua (di dalam REAPER)
                                <──file── ~/.iqala_reaper_bridge/resp.txt <──
```

LLM tanpa stdio (Gemini web, ChatGPT, LLM lokal): `remote/` (lihat `remote/README.md`).

## Tool (22, v1.13)
| Kelompok | Tool |
|---|---|
| Baca | `reaper_status`, `reaper_list_tracks`, `reaper_list_items`, `reaper_list_markers`, `reaper_get_selection`, `reaper_get_item_props`, `reaper_list_fx` |
| Kontrol | `reaper_transport`, `reaper_seek`, `reaper_play_range` (auto-stop, maks 600 s), `reaper_reload_bridge` |
| Tambah | `reaper_add_marker`, `reaper_add_region` (dari start..end atau time selection aktif; idempoten), `reaper_add_track_with_item` (track baru di index 0, satu file), `reaper_copy_items`, `reaper_render_range_to_wav` (angka render tidak andal: cek dengan ffprobe; ditolak selama Preferences > Media "Set media items offline when stopped and application is not active" aktif, karena render dari latar membuat item file audio hening) |
| Ubah (satu undo, minta izin) | `reaper_move_items` (by GUID), `reaper_rename_track`, `reaper_rename_region`, `reaper_delete_track` (hanya track kosong non-folder), `reaper_delete_items` (GUID + nama take persis), `reaper_save` |

Waktu di semua tool: detik, `h:mm:ss.ss`, atau SMPTE `hh:mm:ss:ff` pada frame rate project. Track untuk edit dipilih dengan index + nama persis (`expect_name`), supaya index yang bergeser tidak salah sasaran.

## Pasang
1. **REAPER, jalan otomatis:** buat atau tambah `__startup.lua` di folder Scripts REAPER (Options → Show REAPER resource path → `Scripts/`):
   ```lua
   dofile("/path/lengkap/ke/bridge/iqala_reaper_bridge.lua")
   ```
   Restart REAPER. Console menampilkan `IQALA REAPER bridge v1.13 running. IPC: ...`. Jangan menjalankannya lagi secara manual: dua instance saling berebut.
2. **Agent (MCP stdio):** daftarkan server `reaper`, perintah `python3 -I /path/lengkap/ke/bridge/server.py`. Contoh Claude Code, file `.mcp.json` di root proyek film:
   ```json
   {"mcpServers": {"reaper": {"command": "python3", "args": ["-I", "/path/lengkap/ke/bridge/server.py"]}}}
   ```
   Agent lain: lihat dokumentasi MCP agent itu; perintahnya sama.
3. Cek: minta agent memanggil `reaper_status`.

Butuh Python ≥ 3.8. Timeout satu request 5 s (`IQALA_REAPER_BRIDGE_TIMEOUT`). Folder IPC: `~/.iqala_reaper_bridge` di kedua sisi (sisi Python bisa diganti dengan `IQALA_REAPER_BRIDGE_DIR`, sisi Lua tidak).

## Kebijakan tool baru
Tambah tool kalau ada tugas berulang yang sekarang butuh ReaScript manual. Syarat: satu fungsi sempit, satu undo, idempoten bila bisa, validasi input, diuji di `tests/`, lalu `reaper_reload_bridge`. Tool yang menghapus, menimpa, atau tidak bisa di-undo tetap minta izin komposer setiap kali dipakai.

## Uji
`pip install lupa`, lalu `python3 tests/test_bridge.py`. Lua bridge asli dijalankan di atas API REAPER tiruan, dan `server.py` asli lewat stdio. Hasil yang diharapkan: baris terakhir `ALL PASS`. Teruji di REAPER asli (macOS).

## Batas
- Satu request pada satu waktu. Tidak ada record.
- Tidak membaca envelope/automation dan nilai parameter plugin (baca `.RPP` untuk envelope).
- Windows: belum diuji. Lua memakai variabel `HOME`, Python memakai `~` (`USERPROFILE`). Kalau `HOME` tidak di-set, Lua menulis ke folder kerja REAPER dan bridge tidak tersambung: set `HOME` = folder user, atau bandingkan path `IPC:` di console REAPER dengan `IQALA_REAPER_BRIDGE_DIR`.
