# Berkontribusi

Terima kasih atas bantuan Anda. Koreksi, bab baru, dan terjemahan sangat diterima, dalam bahasa Indonesia
atau bahasa Inggris. English: [CONTRIBUTING.md](CONTRIBUTING.md).

Untuk perbaikan kecil (salah ketik, tautan rusak), sunting berkas langsung di GitHub dan buka pull request.
Untuk perubahan yang lebih besar, buka issue terlebih dahulu agar pekerjaan yang sama tidak dikerjakan dua kali.

## Persiapan

```bash
git clone https://github.com/osgeoid/sentinel1-ship-detection.git
cd sentinel1-ship-detection
conda env create -f environment.yml
conda activate s1-ships
python tools/site.py preview
```

Anda juga memerlukan [Quarto](https://quarto.org/docs/get-started/) 1.11 atau lebih baru di PATH. `preview`
membuka situs di peramban dan memuatnya ulang setiap kali Anda menyimpan berkas.

## Menulis atau mengubah sebuah bab

- Mulai bab baru sebagai `id/NN-nama.ipynb` (`en/` untuk bahasa Inggris, `.qmd` untuk halaman tanpa kode), lalu
  tambahkan slug, judul, dan ringkasannya ke `tutorial.yml`.
- Ikuti susunan dan gaya penulisan bab yang sudah ada, misalnya Bab 5: front matter dengan `glance`, tujuan
  pembelajaran, bagian bernomor, "Lihat dulu sebelum lanjut" setelah keluaran, checkpoint di akhir,
  pemecahan masalah, dan bagian selanjutnya.
- **Ukur atau kutip.** Setiap angka dan fakta berasal dari keluaran sel di bab yang sama atau dari baris
  `ledger.md`, dirujuk dalam teks sebagai "ledger L1". Tambahkan barisnya dulu, baru kalimatnya.
- Beri setiap gambar teks alternatif: baris `#| fig-alt: "..."` di awal sel yang menggambarnya.
- Sebelum melakukan commit notebook, mulai ulang kernel dan jalankan semua sel, agar keluaran yang
  tersimpan lengkap dan berurutan. Jangan masukkan data besar ke repositori; `inputs/` hanya berisi berkas kecil.

## Menerjemahkan sebuah bab

1. `python tools/translations.py` menampilkan setiap bab, bahasa sumbernya, dan status terjemahannya:
   current (mutakhir), stale (usang), unstamped (belum di-stamp), atau missing (belum ada).
2. Untuk memulai terjemahan yang belum ada: `python tools/translations.py start id/NN-nama`. Perintah ini
   menyalin bab sumber sebagai titik awal.
3. Terjemahkan teks dan komentar yang menjelaskan suatu langkah; biarkan kode, angka, nama file, dan
   perintah apa adanya. Tambahkan judul dalam bahasa lainnya ke `tutorial.yml`.
4. Setelah selesai, catat versi sumber yang Anda terjemahkan: `python tools/translations.py stamp id/NN-nama`.

Untuk memperbaiki kalimat dalam terjemahan yang sudah ada, sunting langsung babnya di `id/`. Untuk memutakhirkan terjemahan
yang usang, bandingkan sumber dengan versi sebelumnya (`git log -p` pada file sumber menampilkan perubahannya; mulai dari
perubahan setelah stamp terakhir), perbarui terjemahannya, lalu stamp kembali.

## Sebelum membuka pull request

```bash
python tools/site.py render
```

Perintah ini menyiapkan halaman yang dibuat otomatis, memeriksa ukuran notebook, merender situs, dan
memeriksanya. Hasil akhirnya harus `check_site: ok`. Pemeriksaan yang sama berjalan di GitHub untuk setiap
pull request.

## Berkas yang tidak perlu Anda sunting

`tools/prepare.py` menulis berkas-berkas berikut sebelum setiap render, dan berkas-berkas itu tidak di-commit:
`_nav.yml`, `_translation-status.json`, `en/_chapters.md`, `id/_chapters.md`, `en/untranslated/`,
`id/untranslated/`, `en/sources.qmd`, `id/sources.qmd`. Sunting `tutorial.yml` dan `ledger.md` saja.
