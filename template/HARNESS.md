# Composer Assistant — HARNESS (SSOT)
Diperbarui: {{TANGGAL}} · Pemilik: {{NAMA}}

## North star
> Composer assistant yang mengurangi beban mental komposer: membaca dan merapikan session REAPER lewat agent apa pun, sementara semua keputusan musik tetap di tangan komposer.

Ukuran: sebuah perubahan harness layak dibuat kalau membuat komposer lebih sedikit mengingat, mencari, atau mengerjakan manual, tanpa mengambil keputusan musik darinya.

## Aturan file ini
- Satu-satunya registry harness: komponen, lokasi, versi, rujukan. Detail di dokumen masing-masing.
- **SSOT:** setiap artefak punya satu sumber kebenaran. Turunan tidak diedit tangan; fakta yang sama tidak diketik di dua tempat. Salinan yang terpaksa ada dicek mesin (hook) atau ditandai "salinan, belum dicek".

## Registry komponen
| Lapisan | Komponen | Versi / status | Lokasi |
|---|---|---|---|
| Tool | bridge REAPER (Lua di REAPER + MCP stdio `server.py`, IPC file) | v{{VERSI_BRIDGE}} | `{{PATH_BRIDGE}}` |
| Akses | gateway HTTP + `fs_*` untuk LLM web (opsional) | {{status}} | `{{PATH_BRIDGE}}/remote/` |
| Instruksi agent | `AGENTS.md`; skill di `.claude/skills/` (atau folder skill agent lain) | aktif | root |
| State | `STATE.md` + `_assistant/changelog.md` | aktif | root, `_assistant/` |
| Jurnal edit | `rpp_diff.py` + `jurnal_edit.py` → `jurnal_edit.json` | aktif | `_assistant/` |
| Revisi | `revisi.json` → `revisi.py` → `revisi.html` + `laporan.html` | aktif | `_assistant/`, `_assistant/revisi/` |
| Penjaga commit | `pre-commit` (token/hostname, changelog, revisi, jurnal) + `commit-msg` (awalan) | aktif | `.git/hooks/` |
| Orkestrasi | sesi utama memutuskan dan menulis; script dulu; subagent hanya untuk bacaan besar | aktif | skill `composer-model-routing` |

## Artefak
| Artefak | Lokasi | Untuk | SSOT | Cara update |
|---|---|---|---|---|
| Halaman revisi | `_assistant/revisi/revisi.html` | komposer | `revisi.json` + `jurnal_edit.json` | `revisi.py` |
| Laporan progres | `_assistant/revisi/laporan.html` | art director / produser | `revisi.json` | `revisi.py` (gagal kalau kata terlarang lolos) |
| `revisi.json` | `_assistant/revisi/` | data | sendiri (TC dari .RPP/bridge) | "sync done" |
| Jurnal edit | `_assistant/jurnal_edit.json` (+ `.md` turunan) | data | sendiri untuk pemetaan; perubahan = turunan Backups/.RPP | `jurnal_edit.py` |
| `STATE.md`, `AGENTS.md`, changelog | root, `_assistant/` | agent + komposer | sendiri | tangan (agent lokal) |

## Alur kerja
1. Agent membaca `AGENTS.md` lalu `STATE.md` §0.
2. Kerja di REAPER lewat tool bridge; edit lain lewat ReaScript yang dijalankan komposer.
3. Satu agent pada satu waktu. Agent remote hanya menambah baris changelog; agent lokal "state sync".
4. Sebelum commit: audit docs + hook. Commit/push hanya atas arahan komposer.

## Terbuka
1. (daftar perbaikan harness, urut)
