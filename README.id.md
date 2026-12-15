# Deteksi kapal dengan Sentinel-1

Tutorial dari [OSGeo Indonesia](https://osgeo.id/) tentang menemukan kapal pada citra radar Sentinel-1 dengan GDAL dan
Python, dan tentang menjalankan langkah yang sama dengan sendirinya setiap hari di GitHub Actions. Tutorial ini
mengikuti satu kotak laut di Selat Malaka (100,25 sampai 101,15 BT, 2,35 sampai 3,00 LU), sekitar 100 kali 72 km di
lepas pantai Riau, dari satu citra radar sampai peta yang memperbarui dirinya sendiri. English: [README.md](README.md).

**Baca di [osgeo.id/sentinel1-ship-detection](https://osgeo.id/sentinel1-ship-detection/)**, dalam bahasa Inggris
atau bahasa Indonesia. **Petanya:** [bahasa Indonesia](https://osgeo.id/sentinel1-ship-detection/id/map/),
[bahasa Inggris](https://osgeo.id/sentinel1-ship-detection/en/map/): setiap citra sejak Januari 2025 (75 citra pada
2026-12-10), titik-titiknya, dan tempat-tempat yang muncul berulang.

| | Bab | Chapter |
|---|---|---|
| 1 | [Mencari dan membuka citra Sentinel-1](id/01-one-radar-image.ipynb) | [Finding and opening a Sentinel-1 scene](en/01-one-radar-image.ipynb) |
| 2 | [Kalibrasi dan penghapusan derau](id/02-backscatter.ipynb) | [Calibration and noise removal](en/02-backscatter.ipynb) |
| 3 | [Georeferensi dan mask daratan](id/03-on-the-map.ipynb) | [Georeferencing and land mask](en/03-on-the-map.ipynb) |
| 4 | [Deteksi kapal metode klasik](id/04-finding-ships.ipynb) | [Classic ship detection](en/04-finding-ships.ipynb) |
| 5 | [Pembelajaran mesin dan ambang lebih rendah](id/05-machine-learning.ipynb) | [Machine learning and the lower threshold](en/05-machine-learning.ipynb) |
| 6 | [Penilaian akurasi](id/06-how-good.ipynb) | [Accuracy assessment](en/06-how-good.ipynb) |
| 7 | [Pemrosesan otomatis harian](id/07-every-day.ipynb) | [Automated daily runs](en/07-every-day.ipynb) |
| 8 | [Menerbitkan peta web](id/08-web-map.ipynb) | [Publishing the web map](en/08-web-map.ipynb) |
| 9 | [Pemantauan dan pemeliharaan](id/09-keeping-it-running.ipynb) | [Monitoring and maintenance](en/09-keeping-it-running.ipynb) |

## Untuk siapa

Pembaca yang sedikit mengenal Python dan pernah memakai SIG. Pengalaman dengan radar tidak diperlukan: setiap langkah
dijelaskan dari angka-angka di dalam berkas produk itu sendiri. Bab 1 sampai 6 berjalan di komputer Anda sendiri. Bab 7
sampai 9 menjalankan langkah yang sama di GitHub Actions, jadi untuk mengulanginya Anda memerlukan repositori GitHub
sendiri dan kunci S3 dari Copernicus Data Space Ecosystem (Bab 7).

## Cakupan dan batasannya

- **Sebuah tutorial, bukan layanan pengawasan maritim.** Isinya tentang mengolah citra radar dengan perangkat lunak
  bebas dan sumber terbuka, dan tentang mengukur seberapa baik sebuah metode sederhana bekerja.
- **Sebuah titik adalah objek terang di laut, bukan kapal yang sudah dikenali.** Sebagian besar titik klasik dinilai
  sebagai target terang yang ringkas, seperti kapal, tetapi bangunan tetap, pelampung, perangkap ikan, dan benda terang
  lain juga muncul; berapa yang benar-benar kapal tidak diukur. Labelnya adalah tanda yang dibuat secara visual oleh
  dua pelabel mengikuti protokol tertulis, bukan posisi kapal.
- **Satu kotak, satu satelit.** Metodenya disesuaikan pada kotak ini dan pada citra Sentinel-1 IW. Laut lain, cuaca
  lain, dan sensor lain bisa berperilaku berbeda; yang bisa dibawa ke tempat lain adalah cara memeriksanya.
- **Perahu kecil sering terlewat.** Perahu sepanjang beberapa meter bisa lebih kecil dari satu piksel citra.

Yang ditemukan metode-metode itu, diukur pada lima citra uji terhadap target yang ditandai secara visual di 500 petak
laut acak dan terhadap penilaian buta atas titik-titik setiap metode (Bab 5 dan 6):

- **Detektor klasik** (skor CFAR di atas 80) menemukan 25 dari 36 target berlabel; 0,78 dari titik-titiknya adalah
  target menurut kedua pelabel.
- **Ambang lebih rendah** (skor yang sama di atas 25, dengan bayangan palsu dari kapal terang dibuang seperti pada
  metode klasik) menemukan 34 dari 36; dari titik-titiknya yang dinilai, 0,70 adalah target, dan 0,61 dari yang tidak
  memiliki titik klasik di dekatnya. Di peta, inilah titik-titik merah muda.
- **Skor bentuk** mengurutkan titik-titik ambang lebih rendah: sebuah forest pada skor dan 11 angka untuk bentuk setiap
  objek. Dalam uji yang dituliskan sebelum satu label pun dibuat, pada 389 titik yang belum pernah dilabeli siapa pun,
  skor ini mengurutkan target lebih baik daripada skor saja (luas di bawah kurva 0,802 dibandingkan 0,749), menurut
  penilaian para pelabel; terhadap deteksi Global Fishing Watch, urutannya lebih buruk daripada skor (ledger L97). Di
  peta, skor ini menentukan seberapa penuh setiap titik merah muda digambar.
- **Pembelajaran mesin sebagai detektor tidak mengalahkan skor.** Sebuah random forest pada 13 ukuran, dan sebuah model
  citra yang dilatih pada petak berlabel pakar dari Global Fishing Watch, tidak mempertahankan kandidat yang lebih baik
  daripada skor dengan ambang lebih rendah.

## Menjalankan bab-bab

1. **Buat environment Python:** `conda env create -f environment.yml`, lalu `conda activate s1-ships`. Bab-bab ini
   dijalankan di Windows 11 dengan Python 3.14 dan GDAL 3.12; eksekusi harian memakai Ubuntu pada runner GitHub.
2. **Sunting [`config.yml`](config.yml):** folder data dan citra yang dipakai.
3. **Buka notebook di `id/` atau `en/`** dengan kernel environment tersebut dan jalankan berurutan. Setiap bab dibuka
   dengan "Sekilas" (apa yang dibuat, apa yang dibutuhkan, berapa lama waktunya) dan diakhiri checkpoint yang berhenti
   dengan galat bila hasilnya tidak sesuai harapan bab itu.

Notebook disimpan bersama keluaran dari eksekusi penulis; menjalankannya akan mengganti keluaran itu dengan hasil Anda.

Pipeline harian cukup satu perintah: `python tools/run.py --work <folder>` mencari citra baru dan menulis
titik-titiknya. Perintah ini membaca kotak laut lewat S3, jadi memerlukan kunci `CDSE_S3_ACCESS_KEY` dan
`CDSE_S3_SECRET_KEY` di environment atau di berkas `.env`, yang tidak pernah di-commit (lihat
[`.env.example`](.env.example)).

## Data

| Data | Asalnya | Ada di repositori? | Bab |
|---|---|---|---|
| Citra Sentinel-1 IW GRD | [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/): mencari tidak memerlukan akun, mengunduh satu citra (sekitar 1,2 GB) memerlukan akun gratis; eksekusi harian hanya membaca kotak laut lewat S3 | tidak | 1, 7 |
| Mask daratan | [OpenStreetMap](https://www.openstreetmap.org/copyright), `inputs/land_osm.geojson` | ya | 3 |
| Riwayat citra dan titik | dibuat oleh eksekusi: `inputs/history/` (setiap citra, titik-titiknya, gambar radar kecil, dan titik-titik ambang lebih rendah dengan skor bentuknya) | ya | 7, 8 |
| Tabel latih dan potongan citra | dibuat di Bab 5: `inputs/ml/` | ya | 5 |
| Petak latih Global Fishing Watch | diterbitkan bersama Paolo dkk. (2024), <https://doi.org/10.6084/m9.figshare.24309469>, 143 MB | tidak | 5 |
| Deteksi kapal Global Fishing Watch | [Global Fishing Watch](https://globalfishingwatch.org/data-download/), gratis untuk penggunaan nonkomersial (CC BY-NC 4.0), dengan akun | tidak | 6 |

Kedua unduhan dari Global Fishing Watch masing-masing hanya dibutuhkan oleh satu bagian, yang disebut di awal babnya.

## Asal angka-angka

Setiap angka dalam bab berasal dari keluaran sel di bab yang sama atau dari satu baris [`ledger.md`](ledger.md), yang
diterbitkan sebagai halaman sumber di situs. Setiap baris menjelaskan bagaimana sebuah fakta diukur, atau di mana dan
kapan dibaca; "L97" di atas adalah salah satu baris tabel itu. Baris tidak pernah dihapus: koreksi menjadi baris baru.
Keputusan rancangan, alternatif yang ditolak, dan sumber yang menjadi dasarnya ada di [`decisions.md`](decisions.md).
Kedua berkas itu berbahasa Inggris.

## Susunan repositori

| Jalur | Isinya |
|---|---|
| `en/`, `id/` | bab-bab (notebook yang sudah dieksekusi) dan halaman beranda, dalam bahasa Inggris dan bahasa Indonesia |
| `tutorial.yml` | judul, ringkasan, dan urutan bab dalam kedua bahasa; menu dan tabel bab dibangun darinya |
| `ledger.md`, `decisions.md` | daftar sumber, dan keputusan rancangan |
| `config.yml`, `environment.yml` | pengaturan pembaca (folder data, citra) dan environment conda |
| `tools/` | pipeline (`run.py` menjalankan langkah 1 sampai 10 pada satu citra), ambang lebih rendah (`low_detect.py`, dan `low_scene.py`, langkah 10), skor bentuk dan potongan citra (`image_model.py`), skrip yang mengukur setiap pilihan, pembuat peta (`webmap.py`), dan alat situs (`site.py`, `prepare.py`, `check_site.py`) |
| `inputs/` | data kecil yang dipakai eksekusi dan bab-bab: mask daratan, `history/`, dan `ml/` |
| `checks/` | label, uji buta atas titik-titik setiap metode, dan pengaturan beku yang diperiksa setiap eksekusi |
| `map/` | peta web (MapLibre GL JS), satu halaman dalam dua bahasa |
| `.github/workflows/` | `ships.yml`, eksekusi terjadwal pukul 06.23 dan 18.23 UTC yang menambahkan citra baru ke riwayat; `pages.yml`, yang merender bab-bab, membangun peta, dan menerbitkan situs |
| `_quarto.yml`, `index.qmd`, `assets/` | situs web, dengan struktur dan gaya [osgeo.id](https://osgeo.id/) |

Situs dibangun oleh GitHub Actions dengan [Quarto](https://quarto.org/): notebook sudah menyimpan keluarannya, jadi
penerbitan tidak menjalankan bab apa pun. Untuk membangunnya sendiri: `python tools/site.py render` (Quarto 1.11 atau
lebih baru dan environment yang sama; tambahkan `--outside <folder>` bila repositori berada di folder yang disinkronkan
ke cloud), atau `python tools/site.py preview` selama menulis.

## Berkontribusi

Koreksi, bab baru, dan terjemahan sangat diterima: lihat [CONTRIBUTING.id.md](CONTRIBUTING.id.md). Pertanyaan dan
koreksi: [issues](https://github.com/osgeoid/sentinel1-ship-detection/issues).

## Lisensi dan sitasi

Kode berlisensi [Mozilla Public License 2.0](LICENSE); teks dan gambar berlisensi [CC BY 4.0](LICENSE-CONTENT.md).
Untuk mengutip tutorial ini, gunakan [CITATION.cff](CITATION.cff) ("Cite this repository" di GitHub).

Contains modified Copernicus Sentinel data 2025, 2026. Data daratan dan peta dasar © kontributor OpenStreetMap. Bab 6
membandingkan titik-titik dengan deteksi kapal Global Fishing Watch (CC BY-NC 4.0), yang bukan bagian dari repositori
ini: Powered by Global Fishing Watch. Bab 5 memakai petak latih yang diterbitkan bersama Paolo dkk. (2024), yang juga
bukan bagian dari repositori ini.

Dikelola oleh Benny Istanto untuk OSGeo Indonesia.
