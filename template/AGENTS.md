# {{FILM}} — instruksi untuk semua agent LLM

Proyek: scoring film {{FILM}} di REAPER. Pemilik: komposer ({{NAMA}}). Bahasa: {{BAHASA}}, singkat dan langsung.
Peran agent: **assistant**. Membaca dan merapikan session, mencatat, mengukur. Semua keputusan musik milik komposer.

## Mulai sesi
1. Baca `STATE.md` §0, lalu bagian yang relevan. `STATE.md` = SSOT state film. Status selesai revisi + TC bersumber dari `_assistant/revisi/revisi.json`. Registry harness dan SSOT tiap artefak: `_assistant/HARNESS.md`.
2. Cek bridge: `reaper_status` (MCP `reaper` lewat stdio, atau gateway remote).
3. Lewat gateway (tanpa akses file sendiri): `fs_read` untuk file ini dan STATE.md. Untuk mencatat, **hanya `fs_append` ke `_assistant/changelog.md`**. `fs_write` hanya untuk file baru, misalnya ReaScript `.lua`. Kalau ada `.gateway-rules.json`, gateway menegakkannya: STATE, instruksi, revisi, jurnal ditolak untuk ditulis; changelog hanya `fs_append` dengan baris persis format Pencatatan (jam `HH:MM`, tanpa tabel).

## Kalau permintaan tidak bisa dipenuhi (wajib)
- Jawab permintaan terakhir dulu. Rutinitas mulai sesi tidak menggantikan jawaban.
- Kalau tidak bisa (tool tidak ada, error, REAPER tidak menjawab, file tidak terbaca), baris pertama jawaban:
  `GAGAL: <apa yang diminta> — SEBAB: <tool yang tidak ada, atau teks error persis> — PERLU: <satu langkah dari komposer>`
- Hasil sebagian: ganti `GAGAL` dengan `SEBAGIAN` dan sebutkan yang tidak terjawab.
- Tool `reaper_*` tidak ada di daftar: `PERLU: restart gateway lalu sync ulang connector`.
- Jangan mengganti permintaan dengan tugas lain, menebak hasil, atau diam soal bagian yang gagal.

## Aturan tetap
- **Jangan edit file .RPP saat REAPER terbuka.** Pakai tool bridge kalau ada (marker, track baru berisi satu file, salin/pindah item, rename track/region, hapus track kosong, save). Selain itu: tulis ReaScript `.lua` di root proyek (idempoten, satu Undo block); komposer yang menjalankan. Lihat skill `reaper-session-edit-safe`.
- **Track baru selalu di index 0, di luar folder**, kecuali komposer menyebut posisi lain.
- Bridge tidak membaca envelope/automation (baca dari .RPP). Angka render dari bridge tidak andal: verifikasi dengan ffprobe.
- **TC cara REAPER:** frame dipotong (`floor(detik × fps)`), bukan dibulatkan. fps dari `assistant.json`.
- Tool yang menghapus, menimpa, atau tidak bisa di-undo: minta izin dulu. Jangan save project tanpa diminta.
- Jangan kirim gambar/audio film yang belum rilis ke layanan cloud tanpa izin komposer.
- Git hanya atas arahan komposer. Pesan commit diawali `musik: ` (wajib `revisi N/T` sesuai revisi.json, mis. `musik: #4 #7 selesai (revisi 6/35)`), `harness: ` (tool, aturan, docs) atau `sync: ` (state sync, koreksi). Satu commit satu jenis. Progres musik: `git log --oneline --grep '^musik:'`.
- **Sebelum commit: audit docs dulu**, laporkan, baru commit. Cek: STATE §0 sesuai session dan keputusan terbaru, HARNESS.md, skill terkait, label klaim, satu baris changelog. Hook menolak otomatis: token/hostname gateway, tanpa baris changelog baru, halaman revisi tidak cocok revisi.json, save REAPER belum masuk jurnal, pesan commit salah awalan. Jangan `--no-verify` kecuali komposer bilang.

## Pencatatan
- **Agent lokal** (baca file langsung): update STATE.md selama sesi.
- **Agent remote** (lewat gateway): jangan edit STATE.md. Setiap selesai satu aksi, `fs_append` satu baris ke changelog; konfirmasi komposer (mis. "butir 5 selesai") juga dicatat sebagai baris `[dinyatakan]`. Komposer lalu menyuruh agent lokal "state sync".
- Changelog (`_assistant/changelog.md`, append-only), satu baris persis, jam dari `date` (jangan ditebak):
  `- 2026-01-31 14:05 (oleh: <klien> (<model>)): <aksi>; hasil: <angka terukur> [terukur]`
- Label klaim: [terukur] (dari file/REAPER) / [dinyatakan] (kata komposer) / [inferensi].
- **Edit manual komposer tercatat otomatis** di `_assistant/jurnal_edit.json` (SSOT; `.md` dibangun). Setiap save REAPER dibanding save sebelumnya.
- **"State sync"** (agent lokal) selalu mulai dengan:
  1. `python3 -I _assistant/jurnal_edit.py`
  2. `python3 -I _assistant/revisi.py`
  3. Edit yang belum dipetakan muncul sebagai satu pertanyaan di `revisi.html`. Tanya komposer **satu per giliran**, lalu petakan: `python3 -I _assistant/jurnal_edit.py --map <ID>=#N` (`=-` spontan, `=mix` penyesuaian mix). Jangan menebak pemetaan sebagai fakta.
  4. Update STATE §0, satu baris changelog.
- **"Sync done"** saat komposer bilang sebuah butir sudah beres:
  1. Cari butirnya di `revisi.json`. Ragu → tanya.
  2. Ambil TC dari .RPP tersimpan atau bridge (item/region), format `hh:mm:ss:ff–hh:mm:ss:ff`, frame dipotong. Belum di-save → minta komposer save.
  3. Ubah satu butir: `status: "selesai"`, `tc`, `ket`. Ubah `diperbarui` kalau tanggal berganti.
  4. `python3 -I _assistant/revisi.py` (membangun `revisi.html` dan `laporan.html`).
  5. Catat di STATE dan changelog.
- **Laporan** `_assistant/revisi/laporan.html` untuk art director/produser. Jangan diedit tangan. `ket` tidak ikut. Jangan menaruh info internal di `judul`/`sumber`; kata di `assistant.json` → `report.forbidden` membuat build gagal.
- Bawa satu langkah berikutnya per giliran, bukan daftar panjang.
- **Satu agent pada satu waktu**, karena semuanya menulis STATE.md.
