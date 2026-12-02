# composer-assistant

[Bahasa Indonesia](#bahasa-indonesia) · [English](#english)

## Bahasa Indonesia

Composer assistant untuk scoring film di REAPER. Agent AI membaca dan merapikan session, mencatat setiap edit manual komposer secara otomatis, dan menjaga daftar revisi serta laporan progres. Semua keputusan musik tetap di tangan komposer.

### Cara pakai
1. Clone repo ini ke lokasi tetap, di luar folder film.
2. Buka agent yang bisa menulis file dan menjalankan perintah (Claude Code, Gemini CLI, Cursor, atau LLM lokal dengan MCP).
3. Ketik:
   > Baca DNA.md di repo composer-assistant. Pasang composer assistant untuk film saya, fase demi fase. Tanya saya sebelum mengambil keputusan yang tidak tertulis di sini.

### Isi
| Folder | Isi |
|---|---|
| [`DNA.md`](DNA.md) | dokumen untuk agent: peran, kontrak, 7 fase pemasangan dengan cek lolos tiap fase |
| `bridge/` | bridge REAPER: Lua di dalam REAPER + server MCP (Python stdlib), 20 tool; `remote/` gateway HTTP opsional untuk LLM di browser |
| `tools/` | jurnal edit (`rpp_diff.py`, `jurnal_edit.py`) dan halaman revisi + laporan (`revisi.py`) |
| `hooks/` | pre-commit dan commit-msg untuk repo film |
| `template/` | AGENTS, STATE, HARNESS, config, contoh revisi, dua skill |

### Kebutuhan
REAPER, Python 3.8+, git, dan satu agent AI. Gateway: Node.js 18+ dan Tailscale. Tes bridge: `pip install lupa`.

### Status
Diturunkan dari composer assistant yang dipakai untuk satu film panjang di macOS (Claude Code + Gemini web lewat gateway). Windows, Linux, dan agent lain belum diuji. Cetak biru bridge tanpa kode: [reaper-llm-dna](https://github.com/indraqubit/reaper-llm-dna).

## English

A composer assistant for film scoring in REAPER. AI agents read and tidy the session, log every manual edit the composer makes automatically, and keep the revision list and progress report. Every music decision stays with the composer.

### How to use
1. Clone this repo to a fixed place, outside your film folder.
2. Open an agent that can write files and run commands (Claude Code, Gemini CLI, Cursor, or a local LLM with MCP).
3. Type:
   > Read DNA.md in the composer-assistant repo. Set up the composer assistant for my film, phase by phase. Ask me before any decision that is not written there.

`DNA.md` and the templates are in Indonesian; agents read it fine and can translate the templates into your working language during setup (phase 3).

### Contents
`DNA.md` (setup guide for agents, 7 phases with exit checks), `bridge/` (REAPER Lua + MCP server, optional HTTP gateway), `tools/` (edit journal, revision page and report), `hooks/`, `template/`.

### Status
Derived from a composer assistant used on one feature film on macOS (Claude Code, and Gemini web through the gateway). Windows, Linux and other agents are untested.

## License / Lisensi
MIT, see [`LICENSE`](LICENSE). `bridge/remote/vendor/` is copied from [jrengmusic/carol](https://github.com/jrengmusic/carol) under its MIT license (`bridge/remote/vendor/LICENSE`).
