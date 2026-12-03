# remote/ — MCP gateway HTTP untuk LLM mana saja

Membuka bridge REAPER (`../server.py`) dan, kalau diminta, file I/O proyek, sebagai server MCP HTTP. Klien yang dituju: LLM yang tidak bisa menjalankan stdio lokal sendiri, seperti Gemini web, ChatGPT connector, claude.ai, atau LLM lokal (LM Studio, mcphost + Ollama).

```
klien LLM ──HTTPS (Tailscale Funnel) atau 127.0.0.1──> gateway.mjs ──stdio──> server.py ──file──> REAPER (Lua)
                                                        └── fs-tools.mjs (dikurung di --root)
```

Agent CLI yang bisa stdio (Claude Code, Gemini CLI, Cursor) tidak perlu gateway ini. Mereka langsung memakai `server.py`.

## Jalankan
Butuh Node ≥ 18. Untuk akses publik, juga butuh Tailscale yang sudah login dengan Funnel diizinkan di tailnet.

```
node gateway.mjs --root ~/Films/MyFilm            # publik lewat Funnel, dengan fs_*
node gateway.mjs --root ~/Films/MyFilm --local    # hanya 127.0.0.1, untuk LLM lokal
node gateway.mjs --rotate-token                     # token baru, URL lama mati
```

| Flag | Fungsi |
|---|---|
| `--root <dir>` | menyalakan `fs_*` yang dikurung di folder ini. Tanpa flag ini, hanya tool REAPER yang aktif |
| `--local` | tanpa Funnel, hanya loopback |
| `--port N` | port awal (default 9595, naik otomatis kalau terpakai) |
| `--rotate-token` | ganti token |

Jalankan di jendela Terminal tersendiri karena proses ini berjalan terus. Ctrl+C mematikan gateway dan Funnel. URL MCP `…/mcp/<token>` dicetak dan otomatis disalin ke clipboard. Health check: `http://127.0.0.1:<port>/health`.

## Sambungkan klien
- **Gemini web:** Connectors → + Custom → tempel URL. Setelah jumlah tool berubah, sync ulang (atau hapus lalu tambah lagi).
- **ChatGPT:** Settings → Connectors (developer mode) → tambah server MCP dengan URL tersebut.
- **LLM lokal:** pakai `--local`, lalu arahkan klien MCP ke `http://127.0.0.1:<port>/mcp/<token>`. Transport yang didukung: Streamable HTTP (`/mcp`) dan SSE lama (`/sse`).
- Kalimat pertama ke agent: "fs_read AGENTS.md dan STATE.md dulu."

Teruji: Gemini web. Klien lain belum dites.

## Tools (25)
**REAPER (19, dari server.py).** Annotations memberi tahu klien tool mana yang boleh jalan otomatis dan mana yang perlu ditanyakan dulu:
- baca: `reaper_status`, `reaper_list_tracks`, `reaper_list_items`, `reaper_list_markers`, `reaper_get_selection`, `reaper_get_item_props`, `reaper_list_fx` (FX per track: nama, bypass, offline; filter nama FX / di luar folder)
- kontrol: `reaper_transport`, `reaper_seek`, `reaper_play_range`, `reaper_reload_bridge`
- tambah: `reaper_add_marker`, `reaper_render_range_to_wav`, `reaper_add_track_with_item` (track baru di index 0 berisi satu file audio, idempoten by nama), `reaper_copy_items` (salin item by GUID ke beberapa waktu, idempoten ±1 frame) (angka render tidak andal, jadi verifikasi dengan ffprobe)
- destruktif (satu undo, tidak menyimpan kecuali `reaper_save`): `reaper_save`, `reaper_move_items` (by GUID, posisi waktu tetap), `reaper_rename_track`, `reaper_rename_region` (region/marker by nomor + nama persis), `reaper_delete_track` (hanya track kosong, bukan folder). Track dipilih dengan index + `expect_name` persis, supaya index yang bergeser tidak salah sasaran
- setelah tool baru: restart gateway, lalu sync ulang connector di klien

**File (5, hanya dengan `--root`):**
| Tool | Fungsi |
|---|---|
| `fs_list` | isi satu folder (tidak rekursif, maks 500) |
| `fs_read` | file teks dengan nomor baris, `offset`/`limit` (maks 2000 baris) |
| `fs_edit` | ganti satu teks yang persis sama (harus muncul tepat 1×), backup dulu |
| `fs_append` | tambah teks di akhir file (untuk changelog) |
| `fs_write` | buat file baru atau timpa file (maks 2 MB), backup kalau file sudah ada |

## Pengaman
- **Token** 32+ hex di path URL, disimpan di `~/.iqala-reaper-remote/token` (0600). Jangan di-commit atau dibagikan. Kalau bocor, jalankan `--rotate-token`.
- **Jail:** semua path di-resolve dengan `realpath`, dan path di luar `--root` ditolak, termasuk lewat `..` atau symlink.
- **Tulis** hanya untuk `.md .lua .txt .json .csv`. `.RPP` dan file media ditolak; untuk mengubah project, pakai ReaScript yang dijalankan manusia.
- **Aturan per proyek (opsional):** `<root>/.gateway-rules.json`, dibaca saat start (ubah → restart gateway). `readonly`: daftar path (akhiran `/` = folder) yang ditolak untuk `fs_edit`/`fs_write`/`fs_append`. `append_only`: `{ path: regex }`, hanya `fs_append`, setiap baris harus cocok regex. Perbandingan path tanpa beda huruf besar/kecil (volume macOS). File aturan itu sendiri selalu hanya-baca dari remote. Contoh: `template/gateway-rules.json`.
- **Backup** sebelum edit atau timpa: `<root>/_assistant/remote-backup/<path__file>.<ISO-stamp>`.
- Tidak ada shell, ffmpeg, atau hapus file dari remote.
- Hanya satu agent pada satu waktu, karena semua agent menulis STATE.md yang sama.

## File
| File | Isi |
|---|---|
| `gateway.mjs` | entry: flag, token, Funnel, HTTP |
| `reaper-registry.mjs` | daftar tool + annotations, adaptor handshake (`initialize`) untuk server.py |
| `fs-tools.mjs` | tool file + jail + backup |
| `vendor/` | auth, server, tunnel, stdio-client dari carol `amplifier/` (lihat `vendor/SOURCE.txt`), jangan diedit |
