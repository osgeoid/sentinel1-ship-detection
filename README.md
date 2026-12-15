# Ship detection with Sentinel-1

A tutorial by [OSGeo Indonesia](https://osgeo.id/) on finding ships in Sentinel-1 radar images with GDAL and Python,
and on running the same steps by themselves every day on GitHub Actions. It follows one box of sea in the Strait of
Malacca (100.25 to 101.15 E, 2.35 to 3.00 N), about 100 by 72 km off the coast of Riau, from a single radar image to a
map that updates itself. Bahasa Indonesia: [README.id.md](README.id.md).

**Read it at [osgeo.id/sentinel1-ship-detection](https://osgeo.id/sentinel1-ship-detection/)**, in English or Bahasa
Indonesia. **The map:** [English](https://osgeo.id/sentinel1-ship-detection/en/map/),
[Bahasa Indonesia](https://osgeo.id/sentinel1-ship-detection/id/map/): every scene since January 2025 (75 on
2026-12-10), its points, and the places that come back.

| | Chapter | Bab |
|---|---|---|
| 1 | [Finding and opening a Sentinel-1 scene](en/01-one-radar-image.ipynb) | [Mencari dan membuka citra Sentinel-1](id/01-one-radar-image.ipynb) |
| 2 | [Calibration and noise removal](en/02-backscatter.ipynb) | [Kalibrasi dan penghapusan derau](id/02-backscatter.ipynb) |
| 3 | [Georeferencing and land mask](en/03-on-the-map.ipynb) | [Georeferensi dan mask daratan](id/03-on-the-map.ipynb) |
| 4 | [Classic ship detection](en/04-finding-ships.ipynb) | [Deteksi kapal metode klasik](id/04-finding-ships.ipynb) |
| 5 | [Machine learning and the lower threshold](en/05-machine-learning.ipynb) | [Pembelajaran mesin dan ambang lebih rendah](id/05-machine-learning.ipynb) |
| 6 | [Accuracy assessment](en/06-how-good.ipynb) | [Penilaian akurasi](id/06-how-good.ipynb) |
| 7 | [Automated daily runs](en/07-every-day.ipynb) | [Pemrosesan otomatis harian](id/07-every-day.ipynb) |
| 8 | [Publishing the web map](en/08-web-map.ipynb) | [Menerbitkan peta web](id/08-web-map.ipynb) |
| 9 | [Monitoring and maintenance](en/09-keeping-it-running.ipynb) | [Pemantauan dan pemeliharaan](id/09-keeping-it-running.ipynb) |

## Who it is for

Readers who know some Python and have used a GIS. No experience with radar is needed: each step is explained from the
numbers in the product's own files. Chapters 1 to 6 run on your own computer. Chapters 7 to 9 run the same steps on
GitHub Actions, so to repeat them you need a GitHub repository of your own and S3 keys of the Copernicus Data Space
Ecosystem (Chapter 7).

## What it is, and is not

- **A tutorial, not a maritime surveillance service.** It is about processing radar images with free and open-source
  software, and about measuring how well a simple method works.
- **A point is a bright object on the sea, not an identified ship.** Most classic points were judged a compact bright
  target, such as a ship, but fixed structures, buoys, fish traps and other bright things also show up; how many are
  ships is not measured. The labels are marks made visually by two labellers following a written protocol, not ship
  positions.
- **One box, one satellite.** The method is tuned on this box and on Sentinel-1 IW images. Other seas, other weather
  and other sensors can behave differently; the way of checking is what carries over.
- **Small boats are often missed.** A boat a few metres long can be smaller than a pixel of the image.

What the methods find, measured on five test scenes against targets labelled visually in 500 random tiles of sea and
against blind judgements of each method's points (Chapters 5 and 6):

- **The classic detector** (a CFAR score above 80) finds 25 of the 36 labelled targets; 0.78 of its points are a target
  for both labellers.
- **The lower threshold** (the same score above 25, with the ghosts of bright ships dropped as for the classic)
  finds 34 of the 36; of its points that were judged, 0.70 are a target, 0.61 of those with no classic point near. On
  the map these are the pink points.
- **The shape score** ranks the points of the lower threshold: a forest on the score and 11 numbers for the shape of
  each object. In a test written down before any label was made, on 389 points nobody had labelled, it ranked targets
  better than the score alone (area under the curve 0.802 against 0.749), as the labellers judged them; against the
  detections of Global Fishing Watch it ranks worse than the score (ledger L97). On the map it sets how full each pink
  point is drawn.
- **Machine learning as a detector did not beat the score.** A random forest on 13 measurements, and an image model
  trained on the expert-labelled tiles of Global Fishing Watch, kept no better candidates than the score with a lower
  threshold.

## Running the chapters

1. **Create the Python environment:** `conda env create -f environment.yml`, then `conda activate s1-ships`. The
   chapters were run on Windows 11 with Python 3.14 and GDAL 3.12; the daily runs use Ubuntu on GitHub's runners.
2. **Edit [`config.yml`](config.yml):** the data folder and the scene.
3. **Open the notebooks in `en/` or `id/`** with that environment's kernel and run them in order. Each chapter opens
   with "At a glance" (what it builds, what it needs, how long it took) and ends with a checkpoint that stops with an
   error if its results are not what the chapter expects.

The notebooks are stored with the outputs of the author's run; running them replaces those outputs with yours.

The daily pipeline is one command: `python tools/run.py --work <folder>` searches for new scenes and writes their
points. It reads the sea box over S3, so it needs the keys `CDSE_S3_ACCESS_KEY` and `CDSE_S3_SECRET_KEY` in the
environment or in a `.env` file, which is never committed (see [`.env.example`](.env.example)).

## Data

| Data | Where it comes from | In the repository? | Chapter |
|---|---|---|---|
| Sentinel-1 IW GRD scenes | [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/): searching needs no account, downloading one scene (about 1.2 GB) needs a free one; the daily run reads only the sea box over S3 | no | 1, 7 |
| Land mask | [OpenStreetMap](https://www.openstreetmap.org/copyright), `inputs/land_osm.geojson` | yes | 3 |
| History of scenes and points | made by the runs: `inputs/history/` (every scene, its points, a small radar image, and the points of the lower threshold with their shape score) | yes | 7, 8 |
| Training table and image crops | made in Chapter 5: `inputs/ml/` | yes | 5 |
| Training tiles of Global Fishing Watch | published with Paolo et al. (2024), <https://doi.org/10.6084/m9.figshare.24309469>, 143 MB | no | 5 |
| Vessel detections of Global Fishing Watch | [Global Fishing Watch](https://globalfishingwatch.org/data-download/), free for non-commercial use (CC BY-NC 4.0), with an account | no | 6 |

The two downloads from Global Fishing Watch are needed by one section each, named at the start of its chapter.

## Where the numbers come from

Every number in the chapters comes from a cell output in the same chapter or from a row of [`ledger.md`](ledger.md),
published as the sources page of the website. Each row says how a fact was measured, or where and when it was read;
"L97" above is a row of that table. Rows are never deleted: a correction is a new row. The design decisions, the
alternatives rejected and the sources they rest on are in [`decisions.md`](decisions.md).

## Repository layout

| Path | What it holds |
|---|---|
| `en/`, `id/` | the chapters (executed notebooks) and the home pages, in English and Bahasa Indonesia |
| `tutorial.yml` | chapter titles, summaries and order in both languages; menus and chapter tables are built from it |
| `ledger.md`, `decisions.md` | the source ledger, and the design decisions |
| `config.yml`, `environment.yml` | the reader's settings (data folder, scene) and the conda environment |
| `tools/` | the pipeline (`run.py` runs steps 1 to 10 on a scene), the lower threshold (`low_detect.py`, and `low_scene.py`, step 10), the shape score and image crops (`image_model.py`), the scripts that measured each choice, the map builder (`webmap.py`) and the site tools (`site.py`, `prepare.py`, `check_site.py`) |
| `inputs/` | small data the runs and chapters use: the land mask, `history/` and `ml/` |
| `checks/` | the labels, the blind tests of each method's points, and the frozen settings every run checks |
| `map/` | the web map (MapLibre GL JS), one page in two languages |
| `.github/workflows/` | `ships.yml`, the scheduled run at 06:23 and 18:23 UTC that adds new scenes to the history; `pages.yml`, which renders the chapters, builds the map and publishes the site |
| `_quarto.yml`, `index.qmd`, `assets/` | the website, in the structure and style of [osgeo.id](https://osgeo.id/) |

The website is built by GitHub Actions with [Quarto](https://quarto.org/): the notebooks already hold their outputs,
so publishing runs no chapter. To build it yourself: `python tools/site.py render` (Quarto 1.11 or later and the same
environment; add `--outside <folder>` when the repository sits in a cloud-synced folder), or `python tools/site.py
preview` while writing.

## Contributing

Corrections, new chapters and translations are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Questions and
corrections: [issues](https://github.com/osgeoid/sentinel1-ship-detection/issues).

## Licence and citation

Code under the [Mozilla Public License 2.0](LICENSE); text and figures under [CC BY 4.0](LICENSE-CONTENT.md). To cite
the tutorial, use [CITATION.cff](CITATION.cff) ("Cite this repository" on GitHub).

Contains modified Copernicus Sentinel data 2025, 2026. Land data and basemap © OpenStreetMap contributors. Chapter 6
compares the points with vessel detections of Global Fishing Watch (CC BY-NC 4.0), which are not part of this
repository: Powered by Global Fishing Watch. Chapter 5 uses the training tiles published with Paolo et al. (2024),
which are not part of this repository either.

Maintained by Benny Istanto for OSGeo Indonesia.
