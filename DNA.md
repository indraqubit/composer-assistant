# DNA: Composer Assistant untuk REAPER

Dokumen ini ditulis untuk dibaca **agent AI**. Agent itu memasang composer assistant di komputer komposer, fase demi fase, memakai kode di repo ini.

**Untuk manusia:** clone repo ini, buka agent yang bisa menulis file dan menjalankan perintah (Claude Code, Gemini CLI, Cursor, atau LLM lokal dengan MCP), lalu ketik:
> Baca DNA.md di repo composer-assistant. Pasang composer assistant untuk film saya, fase demi fase. Tanya saya sebelum mengambil keputusan yang tidak tertulis di sini.

---

## 0. Instruksi untuk agent yang membaca file ini

1. Kerjakan **satu fase pada satu waktu** (§4). Lanjut hanya kalau semua cek fase itu lolos. Tunjukkan hasil cek ke komposer.
2. **Tanya satu pertanyaan per giliran** kalau perlu keputusan yang tidak tertulis di sini.
3. **Jangan pernah mengedit file `.RPP` saat REAPER terbuka.** REAPER menimpanya saat save, dan editmu hilang tanpa pesan.
4. Jangan menyimpan project REAPER, menghapus apa pun, memutar audio, atau commit/push tanpa izin komposer.
5. Laporkan apa adanya: cek gagal berarti gagal. Bedakan **[terukur]** (dari file/REAPER/perintah), **[dinyatakan]** (kata komposer), dan **[inferensi]**.
6. Komposer mungkin bukan programmer. Jelaskan setiap perintah yang harus ia jalankan dalam satu kalimat.
7. Jangan mengubah kode di `bridge/` dan `tools/` saat setup. Kalau ada yang tidak jalan, laporkan error persisnya.

---

## 1. Tujuan dan peran

> Composer assistant mengurangi beban mental komposer: membaca dan merapikan session REAPER lewat agent apa pun, sementara semua keputusan musik tetap di tangan komposer.

| Komposer | Assistant (agent) |
|---|---|
| memutuskan musik, mendengar, mengedit di REAPER | membaca session, mengukur, mencatat, merapikan dokumen |
| menjawab satu pertanyaan per giliran | bertanya satu hal per giliran, membawa satu langkah berikutnya |
| menyuruh commit | menyiapkan commit, mengaudit docs, lalu commit |

Masalah utama yang diselesaikan: **mencatat apa yang sudah diedit manual oleh komposer.** Setiap save REAPER dibandingkan dengan save sebelumnya secara otomatis, lalu assistant hanya bertanya "ini butir revisi nomor berapa?".

---

## 2. Yang dibangun

```
Agent lokal ──MCP stdio──▶ bridge/server.py ──file IPC──▶ bridge/iqala_reaper_bridge.lua (di dalam REAPER)
LLM web ──HTTPS + token──▶ bridge/remote/gateway.mjs (opsional) ──┘

Folder film/
├── MyFilm.RPP, Backups/*.rpp-bak     (REAPER, timestamp backup menyala)
├── AGENTS.md                         instruksi semua agent
├── STATE.md                          SSOT state film
├── assistant.json                    config: nama .RPP, fps, aturan laporan
├── .gitignore, .git/hooks/           pre-commit + commit-msg
└── _assistant/
    ├── HARNESS.md                    registry harness + daftar artefak (SSOT tiap artefak)
    ├── changelog.md                  riwayat append-only, satu baris per aksi
    ├── rpp_diff.py, jurnal_edit.py   jurnal edit: setiap save dibanding save sebelumnya
    ├── jurnal_edit.json (+ .md)      SSOT edit manual + pemetaan ke butir revisi
    ├── revisi.py, config.py          membangun halaman revisi + laporan
    └── revisi/revisi.json → revisi.html (komposer), laporan.html (art director/produser)
```

---

## 3. Kontrak inti (tidak boleh dilanggar)

| # | Aturan | Alasan |
|---|---|---|
| 1 | `.RPP` tidak diedit saat REAPER terbuka; pakai tool bridge atau ReaScript yang dijalankan komposer | REAPER menimpa file saat save |
| 2 | Setiap tool tulis = satu undo, tidak menyimpan sendiri; track dipilih dengan index + nama persis | komposer bisa membatalkan; index yang bergeser tidak salah sasaran |
| 3 | Track baru di index 0, di luar folder, kecuali komposer bilang lain | mudah ditemukan, struktur folder aman |
| 4 | TC cara REAPER: frame dipotong (`floor(detik × fps)`) | sama persis dengan yang komposer lihat di layar |
| 5 | Satu sumber kebenaran (SSOT) per fakta; turunan dibangun skrip, tidak diedit tangan | tidak ada dua versi yang berbeda |
| 6 | Changelog append-only, jam dari `date`, kolom "oleh" | jejak siapa melakukan apa, kapan |
| 7 | Satu agent pada satu waktu | semuanya menulis STATE.md yang sama |
| 8 | Pemetaan edit ke butir revisi hanya dari jawaban komposer | tebakan bukan fakta |
| 9 | Laporan untuk orang luar tidak memuat info internal; build gagal kalau kata terlarang lolos | laporan aman diteruskan |
| 10 | Picture/audio film yang belum rilis tidak dikirim ke layanan cloud tanpa izin | film belum rilis |

---

## 4. Fase pemasangan

Notasi: `REPO` = folder clone repo ini (lokasi tetap, di luar folder film, berlaku untuk semua film). `FILM` = folder proyek film.

### Fase 1: kenali komputer dan film
Tanya komposer, satu per giliran, dan catat jawabannya:
1. Folder proyek film (`FILM`) dan nama file `.RPP`.
2. Frame rate film (lihat REAPER: Project Settings → Video → Frame rate).
3. Nama yang dipakai untuk komposer, dan bahasa kerja.
4. Agent yang akan dipakai (Claude Code, Gemini CLI, Cursor, LLM lokal), dan apakah LLM di browser juga perlu ikut (butuh gateway, fase 7).

Cek sendiri: `python3 --version` (≥ 3.8), `git --version`, OS.

**Cek lolos:** semua jawaban tercatat; Python ≥ 3.8 dan git ada [terukur].

### Fase 2: bridge REAPER
1. Kalau `pip install lupa` diizinkan komposer: jalankan `python3 REPO/bridge/tests/test_bridge.py`. Ini tes dengan REAPER tiruan, tidak menyentuh REAPER asli.
2. Autostart di REAPER: tulis atau tambah baris ini di `<resource path REAPER>/Scripts/__startup.lua`. Resource path: menu Options → Show REAPER resource path; di macOS biasanya `~/Library/Application Support/REAPER`.
   ```lua
   dofile("REPO/bridge/iqala_reaper_bridge.lua")   -- path lengkap
   ```
   Kalau `__startup.lua` sudah ada, **tambahkan** barisnya, jangan menimpa file.
3. Minta komposer restart REAPER dan membuka `.RPP` film.
4. Daftarkan server MCP `reaper` di agent: perintah `python3 -I REPO/bridge/server.py`. Claude Code: `FILM/.mcp.json` (lihat `bridge/README.md`). Agent lain: cara mendaftarkan MCP stdio di agent itu. Minta komposer restart agent kalau perlu.

**Cek lolos:**
- Tes tiruan: baris terakhir `ALL PASS` [terukur] (dilewati kalau komposer tidak mengizinkan instal `lupa`; catat sebagai dilewati).
- `reaper_status` mengembalikan path `.RPP` film dan `bridge_version` 1.11 [terukur].

### Fase 3: dokumen proyek
1. Salin dari `REPO/template/` ke `FILM/`: `AGENTS.md`, `STATE.md`, `assistant.json`, `gitignore` → `.gitignore`, `_assistant/changelog.md`, `_assistant/revisi/revisi.json`; `HARNESS.md` → `FILM/_assistant/HARNESS.md`. Jangan menimpa file yang sudah ada: kalau ada, tanya.
2. Salin `REPO/tools/*.py` ke `FILM/_assistant/`.
3. Salin `REPO/template/skills/*` ke folder skill agent (Claude Code: `FILM/.claude/skills/`). Agent tanpa sistem skill: biarkan di `REPO/template/skills/`, sebutkan path-nya di `AGENTS.md`.
4. Isi `assistant.json`: `rpp`, `fps`. Isi semua `{{...}}` di AGENTS, STATE, HARNESS:
   | Placeholder | Sumber |
   |---|---|
   | `{{FILM}}`, `{{RPP}}`, `{{FPS}}`, `{{NAMA}}`, `{{BAHASA}}` | jawaban fase 1 |
   | `{{TANGGAL}}` | `date +%Y-%m-%d` |
   | `{{VERSI_BRIDGE}}` | `bridge_version` dari `reaper_status`, atau `local VERSION` di `bridge/iqala_reaper_bridge.lua` |
   | `{{PATH_BRIDGE}}` | path lengkap `REPO/bridge` |
   | `{{ya/tidak}}`, `{{status}}` (gateway) | jawaban fase 1 no. 4: "tidak" / "tidak dipakai", atau "ya" / "belum diuji" sampai fase 7 lolos |
5. `revisi.json` berisi contoh rekaan. Biarkan dulu; diganti di fase 6.
6. Tambah satu baris changelog: setup dokumen proyek.

**Cek lolos:**
- `grep -rn "{{" FILM/AGENTS.md FILM/STATE.md FILM/_assistant/HARNESS.md` kosong [terukur].
- `python3 -I FILM/_assistant/revisi.py` menulis `revisi.html` dan `laporan.html` tanpa error [terukur].

### Fase 4: jurnal edit
1. Minta komposer menyalakan backup bertanggal di REAPER: Preferences → Project → Backups: centang *Keep multiple versions*, *Timestamp backup*, folder `Backups` (relatif ke folder project). Ini langkah manual.
2. Minta komposer save sekali, lalu jalankan `python3 -I FILM/_assistant/jurnal_edit.py`. Run pertama ini menjadikan backup terbaru sebagai titik awal; edit sebelum titik ini tidak masuk jurnal.
3. Minta komposer membuat satu edit kecil (mis. menggeser satu item) lalu save. Jalankan `jurnal_edit.py` lagi.
4. Tunjukkan `FILM/_assistant/jurnal_edit.md` ke komposer: edit kecil tadi harus muncul dengan TC dan nama track. Edit uji ini bukan butir revisi: petakan sebagai spontan, `jurnal_edit.py --map <ID>=-`. Jangan memetakan ke `#N` sebelum daftar revisi asli ada (fase 6): nomor di `revisi.json` contoh bukan nomor film.

**Cek lolos:**
- `Backups/<nama>-YYYY-MM-DD_HHMMSS.rpp-bak` ada [terukur].
- Jurnal memuat edit yang dibuat komposer, dengan TC yang cocok dengan layar REAPER [terukur + dinyatakan komposer].
- `jurnal_edit.py --check` mencetak `jurnal: ok` [terukur].

### Fase 5: git dan penjaga commit
1. `git init` di `FILM` kalau belum ada repo (tanya dulu). Pakai `.gitignore` dari template: hanya teks yang masuk git, media dan backup tidak.
2. Pasang hook:
   ```
   ln -s REPO/hooks/pre-commit.sh FILM/.git/hooks/pre-commit
   ln -s REPO/hooks/commit-msg.sh FILM/.git/hooks/commit-msg
   ```
   (path lengkap). Kalau hook sudah ada, tanya dulu sebelum mengganti.
3. Dengan izin komposer: commit pertama `harness: setup composer assistant` beserta satu baris changelog. `.mcp.json` sengaja tidak masuk git (berisi path lokal).
4. Uji penolakan **sesudah** commit pertama (sebelumnya, seluruh changelog dihitung baris baru): ubah satu file teks, coba commit tanpa baris changelog baru → harus ditolak. Tambah baris changelog, coba pesan tanpa awalan → harus ditolak. Lalu batalkan uji (`git restore --staged .` dan `git checkout -- .`), jangan sampai ada commit uji.

**Cek lolos:**
- Commit pertama lolos `pre-commit: checks passed` [terukur].
- Kedua uji penolakan ditolak dengan pesan hook [terukur]; `git log` hanya berisi commit pertama.
- `git status` tidak memuat file audio/video [terukur].

### Fase 6: daftar revisi
1. Minta komposer memberi catatan revisi (dari sutradara, produser, dirinya sendiri). Ubah jadi butir di `revisi.json`: `no`, `judul` (bahasa yang aman dibaca orang luar), `sumber`, `status` (`bisa` / `bahan` / `lock` / `selesai`), `tc`, `ket` (catatan internal, tidak ikut laporan).
2. Butir yang sudah selesai: ambil TC dari bridge atau `.RPP` tersimpan (frame dipotong). Tanya komposer satu per giliran.
3. Sesuaikan `assistant.json` → `report.forbidden` dengan kata yang tidak boleh sampai ke orang luar (nama tool, kode internal, nama plugin).
4. Kalau jurnal sudah punya pemetaan `#N`, cek ulang terhadap nomor butir yang baru dan petakan ulang dengan `--map`.
5. Setiap kali `revisi.json` diubah, jalankan `python3 -I FILM/_assistant/revisi.py` dulu (`--check` gagal sampai halaman dibangun ulang). Tunjukkan `revisi.html` dan `laporan.html`.

**Cek lolos:**
- `revisi.py --check` mencetak `revisi: ok` [terukur].
- Komposer menyatakan daftar dan laporan benar [dinyatakan].
- Commit `musik: ... (revisi N/T)` lolos hook commit-msg [terukur].

### Fase 7 (opsional): gateway untuk LLM di browser
Butuh Node.js ≥ 18. Untuk akses dari internet: Tailscale yang sudah login, dengan Funnel diizinkan di tailnet (langkah manual komposer).
1. Salin `REPO/template/gateway-rules.json` → `FILM/.gateway-rules.json` (LLM web hanya-baca untuk STATE/instruksi/revisi/jurnal; changelog hanya tambah baris berformat). Tanpa file ini, LLM web bisa menimpa STATE walau dilarang di prompt.
2. `node REPO/bridge/remote/gateway.mjs --root FILM` (atau `--local` untuk LLM lokal saja). Biarkan jendela Terminal terbuka.
3. URL MCP tercetak dan disalin ke clipboard. **URL berisi token: jangan ditulis di file proyek, chat publik, atau commit.**
4. Komposer menambahkan URL itu sebagai connector MCP di LLM web.

**Cek lolos:**
- `curl http://127.0.0.1:<port>/health` menjawab [terukur].
- LLM web memanggil `reaper_status` dan `fs_read AGENTS.md` dengan benar [dinyatakan komposer].
- LLM web mencoba `fs_edit` STATE.md → ditolak `read-only from remote`; `fs_append` baris changelog berformat → diterima [terukur].

---

## 5. Kerja harian (setelah terpasang)

Semua ada di `AGENTS.md` film. Ringkasnya:
- **"State sync":** `jurnal_edit.py` → `revisi.py` → tanya satu edit yang belum dipetakan → `--map` → update STATE §0 + changelog.
- **"Sync done"** (komposer bilang butir beres): cari butir → TC dari bridge/.RPP → `status: selesai` + `tc` → `revisi.py` → STATE + changelog.
- **Commit:** audit docs, lalu commit dengan awalan `musik:` (wajib `revisi N/T`), `harness:`, atau `sync:`. Progres: `git log --oneline --grep '^musik:'`.
- **Agent remote** (lewat gateway) tidak mengedit STATE; hanya `fs_append` satu baris changelog. Agent lokal menyinkronkan.

---

## 6. Batas dan status

- Teruji di macOS dengan Claude Code dan Gemini web (lewat gateway), pada satu film panjang. Agent lain, Windows, dan Linux belum diuji.
- Jurnal tidak membaca nilai parameter plugin (biner) dan edit yang belum di-save.
- Bridge tidak membaca envelope; `rpp_diff.py` hanya melihat jumlah titik automation yang berubah, bukan nilainya.
- Angka render dari bridge tidak andal untuk pengukuran; verifikasi dengan ffprobe.
- Cetak biru bridge tanpa kode, untuk yang ingin membangun ulang dari nol: [reaper-llm-dna](https://github.com/indraqubit/reaper-llm-dna).
