# Decisions, milestones and sources

The design of this tutorial: the milestones and their gates, the decisions taken and why, and the sources that facts
in the code and the text rest on. Measurements are in `ledger.md`, write-ups and audits of each gate in `checks/`.

**Older names.** Ledger rows up to L56, the write-ups and audits in `checks/`, and `tools/search_scenes.py` (frozen
for M2, so left as it is) refer to this content as `PLAN.md` ("PLAN D7", "milestone M4 of PLAN.md") and to the
sources as "claims G12" or "(S21)". `PLAN.md` is the author's working plan and is not in the repository; the
milestones, decisions and sources it held are here under the same numbers.

## Milestones and gates

| M | Work | Gate |
|---|---|---|
| M0 | Feasibility, all measured with scripts in `tools/`: CDSE account; search for the area; **D1** decided from counts of scenes per area; one COG scene opened by the GDAL SAFE driver (from a zip or the COG product: S11 says neither is documented); calibration output checked; time and disk for one scene on the reader's computer | one calibrated scene on disk, numbers in `ledger.md`. **Passed 2026-12-08** (ledger L1 to L11; D1 and D2 decided) |
| M1 | Steps 3 to 9 by hand on one scene | ship points that look right on the image, written up as a check. **Passed 2026-12-09** (`checks/M1.md`, ledger L12 to L27; the labels were accepted by the author without a review of each object). Audited the same day (`checks/M1_audit.md`, L28): passed stands, the write-up was corrected, the code fixed with the counts unchanged (L29) |
| M2 | Steps on three to five scenes; thresholds fixed and written down (**frozen 2026-12-09**: `checks/M2_frozen.json`, five scenes chosen by rule, ledger L31; **run 2026-12-09**, write-up `checks/M2.md`, audited the same day, `checks/M2_audit.md`, M2.md corrected (L38). **Passed 2026-12-09** by the author (L41): recall 0.69 to 0.80 on 30 to 36 labelled targets, precision 0.78 to 0.88 by AI labellers, 0.17 near the threshold, 18 % of points at recurring places) | the same settings give sensible results on every scene |
| M3 | Workflow with manual start (`workflow_dispatch`) on the runner, repository private at the time (L42; public since 2026-12-09, L55); one script `tools/run.py` for steps 1 to 9; points at recurring places flagged by a rule fixed beforehand (D7) | one run from search to stored points, with the flag; time and disk measured on the runner. **Passed 2026-12-09** by the author (L48): run 48260163905, 134 points equal to the local run; scene named by id and points kept as a 30-day artifact (`checks/M3.md`, audit `checks/M3_audit.md`, L46, L47); open items for M4 in the audit |
| M4 | Schedule, state between runs (**D5**), stop when nothing is new | two weeks of daily runs without help. **In progress**: schedule live from 2026-12-09 18:23 UTC (L53) |
| M5 | Web map on GitHub Pages | site under 1 GB, map updated after a new scene. **In progress** (L54 to L57) |
| M6 | Chapters in English, with outputs | `check_site: ok` |
| M7 | Indonesian, with the `i18n` tools of `gdal-oneliners`; review | both languages complete |
| M8 | Public copy in `osgeoid`, card on osgeo.id | site online |

## Decisions taken

- **D1 Area: Strait of Malacca** (decided 2026-12-08). Since Sentinel-1A stopped, it has more passes than the Natuna
  Sea (26 against 18 from 30 June to 8 December 2026), images from both directions (Natuna only descending), and shorter
  gaps (12 days at most against 17) (ledger L1). Rejected: Natuna Sea, which had more passes while Sentinel-1A flew
  (L2) but fewer now. The balance follows the satellites, so `tools/search_scenes.py` is run again whenever the
  satellites change. Natuna stays in "Parked" as a second area. Box edges set in M0 with `tools/choose_box.py`
  (ledger L10); run it again if the satellites or their scene positions change.

- **D2 Read the sea box in place over S3** (decided 2026-12-08). For the scene of 2026-12-07 it moved 277 MB in 136
  requests (23 % of the zip) and took 99 s for VV and VH with calibration, against about 105 s to download the 1,185 MB
  zip and 53 s to calibrate the box from it; both ways gave the same pixels (ledger L4, L11). Rejected for the workflow:
  downloading the whole scene, which moves four times the data. Cost of the choice: S3 keys are a second pair of
  secrets, and they expire on a date chosen when they are made (S21), so chapter 8 must cover renewing them. The
  download stays for the chapters, with the account login. Measured on a GitHub runner in M3 (L46, L47).

- **D3 Land mask: OpenStreetMap land polygons** (decided 2026-12-09). Against the coast in the radar image of
  2026-12-07, the OSM coastline lies a median of 10 m from the radar coast, with the middle half from -32 to +50 m; Natural
  Earth 1:10m lies a median of 32 m away, with the middle half from -355 to +555 m, and misses the pier at the river mouth
  (ledger L13). The clip for the box is 73 KB and kept in the repository (L15), so no run downloads the 930 MB source.
  Rejected: Natural Earth (public domain, but too coarse for a coast that ships pass close to). Cost of the choice: the
  ODbL (L14) asks for the credit "© OpenStreetMap contributors" and keeps the clip, and any changed version of it, under
  the ODbL; `inputs/README.md` says so. Buffer 800 m for now (L17, L25), to be checked in M2.

- **D4 Software on the runner: conda** (decided 2026-12-09, L50). In M3 both ways gave the same points; set-up took
  19 s with micromamba against 63 s for the GDAL container, which needs scipy from apt at each run (one run each,
  `checks/M3.md`). The conda job pins Python, GDAL, numpy and scipy, the same versions as the author's computer; the
  packages below them are not pinned. Rejected: the official GDAL container (slower set-up, scipy unpinned).

- **D5 History on main, as CSV** (decided 2026-12-09, L50). The history is two text files committed to `main` by the
  workflow: `inputs/history/scenes.csv` (every scene processed, with its pass direction and point count, also when it
  has no points) and `inputs/history/points.csv` (the points). As CSV the six scenes of M1 and M2 are 63 KB against
  188 KB as GeoPackage, about 160 bytes a point; at about 60 scenes and 4,000 to 5,000 points a year that is under
  1 MB a year, and each commit adds only new lines. Rejected: a GitHub Release file (no growth of the repository, but
  one more place to explain), a data branch, the Actions cache (removed after 7 days unused, G7) and artifacts (at most
  90 days, G8). Cost: the workflow needs `contents: write`, and the author pulls before working.

- **Schedule: twice a day** (decided 2026-12-09, L50), at 06:23 and 18:23 UTC (13:23 and 01:23 WIB). Scenes are in the
  catalogue 3.3 to 5.6 h after acquisition (L49): an ascending scene (about 11:33 UTC) by about 17:10 UTC, a descending
  one (about 23:03 UTC) by about 04:40 UTC. Each run processes every scene newer than the newest in the history, at
  most three per run. A run with nothing new took 28 s of job time (L49). Rejected: once a day (an ascending scene
  would wait about 19 h).

- **D7 Fixed structures.** A target seen at the same place in many scenes is probably a platform, light or buoy, and it
  would add to every daily ship count. On M2, 61 of 346 points lay at 23 places seen on 2 or more of the 5 scenes; both
  crop labellers called 35 of 56 of them a target (0.63), against 216 of 267 other points (0.81; 23 crops not matched
  to a point by position); 4 of the 25 targets found in the M2 tiles lie within 250 m of a point of another scene
  (M2 audit A7; `tools/recurring.py`, ledger L40). Plan, to be fixed before the result is seen, as for M2:
  - build the history from many scenes of the period, not five: with five, a place seen twice can be two ships in a
    lane or at anchor;
  - a point is `recurring` when its place (150 m) has points in at least a set share of the scenes; the share is
    written down before it is applied;
  - points stay in the output with the flag; ship counts are given with and without them, and M2's precision and
    recall are reported again without them, next to the frozen result;
  - recurring places are compared with a source outside the radar, such as OpenStreetMap sea marks (whether these
    cover the box is not yet checked), to tell fixed objects from anchored ships.
  **Rule for M3** (written 2026-12-09, before it was applied; but after the counts of L40 were seen, L42): the history is
  the points of the six scenes already processed (M1 and M2), by the frozen pipeline, kept then in
  `inputs/history_points.gpkg` (moved to CSV in L51). A point of a new scene is `recurring` when the scenes with a point
  within 150 m of it, the new scene included, number at least 3 and at least half of the scenes of the history plus the
  new one (with 6 + 1 scenes: at least 4). The point keeps its place in the output, with the fields `recurring` and
  `recur_scenes`.
  **Rule for M4** (written 2026-12-09 before any M4 run, after the M3 audit found that the M3 rule mixed pass
  directions, `checks/M3_audit.md` A1; ledger L50): the pass direction of a scene is the catalogue's `sat:orbit_state`
  (ascending or descending). For a new scene, W is the newest 10 scenes of the history with the same pass direction
  that were acquired before it, scenes without points included. A point of the new scene is `recurring` when, among the
  scenes of W and the new scene, those with a point within 150 m of it number at least 3 and at least half of
  |W| + 1, rounded up. The point keeps its place in the output, with the fields `recurring` and `recur_scenes`.

- **D8 Which radar images the map keeps.** Decided 2026-12-09 (L55): every scene at 80 m, WebP, committed next to the
  history (`inputs/history/images.csv`, `images/`), 96 to 203 KB each; at about 60 scenes a year (not measured over a
  year) roughly 12 MB a year. Rejected: only the newest image (no image to go back to), every scene at 40 m as release
  files (0.4 to 1 MB each, a second place to keep in step).
- **D9 How the site is published** (decided 2026-12-09, L57). GitHub Pages, which on GitHub Free needs a public
  repository (source G12); the repository is public since 2026-12-09 (L55). The site is laid out for the tutorial:
  `en/` and `id/` hold the chapters, the map is `en/map/` and `id/map/` (one page in two languages), and its data is
  `data/` at the root, shared by both. The chapters are a Quarto website made from the OSGeo Indonesia tutorial
  template (`tutorial-template`: `_quarto.yml`, `tutorial.yml`, `assets/`, `tools/site.py` and the tools it calls);
  `python tools/site.py render` renders them, adds the map with `tools/webmap.py --site` (called `tools/site.py`
  before 2026-12-09, L65) and checks the result. The workflow `pages` (`.github/workflows/pages.yml`) runs it and
  deploys after every run of `ships`, on a push to the site or to what builds it, or by hand. A
  push by the bot starts no workflow (G13), which is why `pages` follows `ships` instead of the bot's commit. It is a
  workflow of its own so that a failure there cannot stop a run. All links are relative, so the site keeps working
  when the repository moves to another owner (M8).

- **D10 A second detector with machine learning** (decided by the author 2026-12-09). The tutorial and the map offer two
  methods: **Classic**, the CFAR-type detector of D7 and pipeline step 8, and **Machine learning**: the same detector run
  with a lower threshold as a prescreener, then a classifier (random forest or logistic regression, scikit-learn) that
  keeps or drops each candidate from a few measurements of it (brightness in VV and VH, their ratio, size, elongation,
  contrast with the sea around it, whether something was at the same place in an earlier scene), trained on objects
  labelled by eye (M1, M2, and more labelled for it). This prescreener-and-discriminator design is the usual one in the
  SAR ship-detection literature (to be read and cited in the chapter). Evaluated on scenes it was not trained on, with
  intervals. Later, as a comparison only: the pretrained Sentinel-1 vessel model of Ai2 (`allenai/rslearn_projects`),
  whose code and weights are said to be Apache-2.0 and its labels CC BY 4.0 (to be checked in its licence files before
  any download); it needs PyTorch, a 1.26 GB checkpoint and an earlier scene of the same track, and its time on a CPU
  runner is unknown. Rejected for training: xView3-SAR (no licence found, no scenes in Southeast Asia), LS-SSDD-v1.0
  (non-commercial, 8-bit JPEG). The learned detector joins the scheduled run only after the M4 gate, so the two weeks of
  M4 run unchanged code. Notes: `temp/ml-research.md` (local).

## Decisions open

- **D6 Comparison.** There is no open list of ship positions (AIS) for these seas. Global Fishing Watch has Sentinel-1
  detections, but needs an account and allows only non-commercial use (S16). Its caveats: industrial vessels, most under 15 m
  missed, nothing within 1 km of shore; whether single positions can be downloaded is not yet checked (M1 audit B8).
  Possible use: the author compares once and reports the numbers, without publishing their data. Otherwise the checks are visual and by consistency between scenes.
  **Done 2026-12-09 (L82):** the author downloaded the monthly SAR vessel detection CSVs (June to November 2026). Chapter 6,
  section 9 reads the reader's own download (`gfw` in `config.yml` or `GFW_DATA`) and prints only counts; no GFW rows
  are in the repository. A December file would add the scenes of 2026-12-01 onward.

- **D11 Ring sums in 64-bit** (open, found 2026-12-09, L72). `detect.ring_stats` loses the ring variance to float32
  cancellation when a very bright pixel lies in the guard square. On the five M2 scenes it changed no object count and
  made some objects a few pixels larger. Fix after the M4 gate (cast to float64 in `ring_stats`), then re-freeze with
  new fingerprints, rerun `tools/check_precision.py` and compare the history of points before and after.

## Sources

Facts that the decisions and the code rest on, each read in a primary source or measured; the date is when it was
read. A row marked b corrects or widens the row with the same number. "ledger Ln" means a measurement in `ledger.md`.

| # | Fact | Source |
|---|---|---|
| G1 | Standard runner `ubuntu-latest` for public repositories: 4 CPU, 16 GB RAM, 14 GB SSD | https://docs.github.com/en/actions/reference/runners/github-hosted-runners |
| G2 | A job can run up to 6 hours; a workflow run up to 35 days, then it is cancelled | https://docs.github.com/en/actions/reference/limits |
| G3 | Standard GitHub-hosted runners are free in public repositories; larger runners are not | https://docs.github.com/en/billing/concepts/product-billing/github-actions ; https://docs.github.com/en/billing/reference/actions-runner-pricing |
| G4 | Schedule: shortest interval 5 minutes; runs can be delayed at high load, and queued jobs may be dropped; the start of every hour is a high-load time; UTC by default, a `timezone:` key with an IANA name exists; runs on the latest commit of the default branch | https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows ; https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax |
| G5 | In a public repository, scheduled workflows are disabled when no repository activity has occurred in 60 days. **Not confirmed:** what counts as activity (not defined on the page). Re-enable: "Enable workflow" button or `gh workflow enable` | https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows |
| G6 | Pages: published site at most 1 GB; soft bandwidth limit 100 GB per month; the 10 builds per hour limit does not apply to a custom Actions workflow; a deployment times out after 10 minutes; the artifact tar must be under 10 GB; the job needs `pages: write` and `id-token: write` | https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits ; https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages |
| G7 | Cache: 10 GB per repository by default; entries not accessed in over 7 days are removed | https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching |
| G8 | Logs and artifacts are kept 90 days by default; public repositories can set 1 to 90 days. **Not confirmed:** whether the per-plan artifact storage quota applies to public repositories | https://docs.github.com/en/actions/how-tos/manage-workflow-runs/remove-workflow-artifacts ; https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository |
| G9 | Secrets are read through the `secrets` context; they are not passed to the runner when a workflow is triggered from a forked repository; avoid `pull_request_target` if not necessary | https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets ; https://docs.github.com/en/actions/reference/security/secure-use |
| G10 | Releases: each file under 2 GiB; no limit on the total size of a release, nor on bandwidth | https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases |
| G11 | GitHub blocks files larger than 100 MiB; repositories ideally under 1 GB, under 5 GB strongly recommended | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github |
| S1 | Sentinel-1C launched 5 December 2024, fully operational since early May 2025 | https://sentiwiki.copernicus.eu/web/s1-mission |
| S2 | Sentinel-1D launched 4 November 2025; data open since 17 April 2026; commissioning ended (ESA, 1 May 2026) | https://www.esa.int/Applications/Observing_the_Earth/Copernicus/Sentinel-1/Sentinel-1D_reaches_orbit_on_Ariane_6 ; https://dataspace.copernicus.eu/node/3176 ; https://www.esa.int/ESA_Multimedia/Images/2026/05/Celebrating_Sentinel-1D_s_end_of_commissioning |
| S3 | Sentinel-1A operational duties ended 29 June 2026 | https://www.esa.int/Applications/Observing_the_Earth/Copernicus/Sentinel-1/Time_to_say_goodbye_to_Sentinel-1A |
| S4 | 12-day repeat cycle for one satellite; 6-day exact repeat with two | https://sentiwiki.copernicus.eu/web/s1-mission |
| S5 | Observation scenario: over land and coastal areas IW; over seas IW or EW; open ocean mainly WV. Maps not read | https://sentiwiki.copernicus.eu/web/s1-mission ; https://sentinels.copernicus.eu/copernicus/sentinel-1/observation-scenario |
| S6 | **Measured** (anonymous CDSE search, IW_GRDH, 2026-08-01 to 2026-12-08): Natuna Sea point (107.5 E, 4.0 N) 15 scenes, mean gap about 8.6 days; Strait of Malacca point (100.8 E, 2.8 N) 21 scenes, about 6 days, ascending and descending; Jakarta 15. All 1SDV, all Sentinel-1D, none Sentinel-1C. Script not kept: repeat in M0 with a script in `tools/` | subagent query, 2026-12-08 |
| S7 | CDSE: search without login works (STAC `https://stac.dataspace.copernicus.eu/v1/`, collection `sentinel-1-grd`; OData catalogue); download needs a token ("only authorized users are allowed to download"), tested: HTTP 401 without one. Token: client_id `cdse-public`, grant_type password. S3 endpoint `https://eodata.dataspace.copernicus.eu/` with keys from the S3 key manager. Not found: a page saying registration is free | https://documentation.dataspace.copernicus.eu/APIs/OData.html ; https://documentation.dataspace.copernicus.eu/APIs/Token.html ; https://documentation.dataspace.copernicus.eu/APIs/S3.html |
| S8 | CDSE free quotas: 4 concurrent connections, 20 MB/s each, 12 TB per rolling 30 days, 2000 S3 requests per minute, 50,000 direct COG HTTP requests per month | https://documentation.dataspace.copernicus.eu/Quotas.html |
| S9 | Terms: "ensure fair use"; no multiple accounts to get round limits; scripted download neither forbidden nor explicitly allowed | https://dataspace.copernicus.eu/terms-and-conditions |
| S10 | Product `IW_GRDH_1S-COG`, lossless ZSTD, for data acquired after 1 January 2022 (announced 6 June 2023). **Measured:** SAFE zip about 2.01 GB, COG about 0.93 to 1.03 GB per scene | https://documentation.dataspace.copernicus.eu/Data/Others/Sentinel1_COG.html ; https://dataspace.copernicus.eu/node/517 |
| S11 | GDAL SAFE driver: "Starting with GDAL 3.4, calibration is applied for SIGMA0, BETA0 and GAMMA" subdatasets (`SENTINEL1_CALIB:SIGMA0:...`); geolocation grid points become GCPs. Source code: DN^2/A^2, **no thermal noise removal**. Not documented, not tested: reading from a zip, and the COG variant | https://gdal.org/en/stable/drivers/raster/safe.html ; frmts/safe/safedataset.cpp |
| S12 | Licence: free, full and open access; credit "Copernicus Sentinel data [Year]", for processed output "Contains modified Copernicus Sentinel data [Year]" | https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice |
| S13 | Calibration: sigma0 = DN^2 / A^2 with A from `sigmaNought` of the calibration vectors (ESA-EOPG-CSCOP-TN-0002, Issue 1, 2015, section 4, page 7) | https://sentinels.copernicus.eu/documents/247904/685163/S1-Radiometric-Calibration-V1.0.pdf |
| S14 | Thermal noise removal: MPC-0392, Issue 1.1, 2017. **Only metadata seen; read the body before writing the chapter** | https://sentinel.esa.int/documents/247904/2142675/Thermal-Denoising-of-Products-Generated-by-Sentinel-1-IPF |
| S15 | CFAR in SNAP Object Detection: target, guard and background windows; flagged when target mean > background mean + t x background std, t from the false-alarm probability; land masked first; clusters too large or small dropped. Cites Crisp, DSTO-RR-0272 (2004), **not read** | https://step.esa.int/main/wp-content/help/versions/9.0.0/snap-toolboxes/org.esa.s1tbx.s1tbx.op.feature.extraction.ui/operators/ObjectDetection.html ; https://apps.dtic.mil/sti/pdfs/ADA426096.pdf |
| S16 | Global Fishing Watch, Sentinel-1 vessel detections 2017 to 5 days ago (released 31 May 2024): account and token needed, CC BY-NC 4.0, "Powered by Global Fishing Watch" | https://globalfishingwatch.org/platform-update/2024-may-data-download-portal-new-dataset-released-featuring-vessel-detections-from-sentinel-1-sar/ ; https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits |
| S6b | S6 repeated with `tools/search_scenes.py` (CDSE STAC, no login). Aug 1 to Dec 8 gives the same counts as S6: Natuna 15, Malacca 21. Correction to S6: Natuna is **descending only** (orbits 47, 120); Malacca has both (70 asc, 164 desc). Longer windows, Natuna vs Malacca: 2026-06-30 to 2026-12-08: 18 vs 26 passes, mean gap 9.2 vs 6.2 days, max 17 vs 12, all S1D. 2025-01-01 to 2026-06-29: 72 vs 49 passes, all S1A (plus 1 S1D), mean gap 7.5 vs 11.1. No S1C at either point in either window. One scene per pass at every point | ledger L1, L2 |
| S10b | S10 sizes widened: COG product 934 to 1185 MB per scene (Malacca scenes larger, 1087 to 1185) | ledger L3 |
| S17 | The STAC collection `sentinel-1-grd` lists items with ids ending `_COG`; assets `vv`, `vh` are COG files on `s3://eodata/...IW_GRDH_1S-COG/...`, `Product` is an OData zip download, plus `schema-noise-*` and `schema-calibration-*` XML assets. Product type property is `IW_GRDH_1S` (not `-COG`). Queryables: CQL2 filter and sortby supported | STAC response, 2026-12-08 |
| S7b | Download with the password login works (token from `cdse-public`, then OData `Products(<uuid>)/$value`). The catalogue `product_size` is NOT the zip size (9,256 bytes less for the 2026-12-07 scene): the script must use the server's Content-Length / Content-Range. Resuming past the end gives HTTP 416 | ledger L4; `tools/download_scene.py` |
| S11b | **Correction to S11.** Reading from a zip works (`/vsizip/{...}`), and the COG product opens. But GDAL 3.12.3 (and master on 2026-12-08) gives calibrated bands only for SLC; for GRD only UNCALIB AMPLITUDE (DN). So pipeline step 3 cannot be "calibrate with the SAFE driver". Consequence for PLAN: calibration and thermal noise removal both come from the XML tables, in one script: sigma0 = (DN^2 - noise) / A^2 (S13, S14) | ledger L5, L6 |
| S14b | MPC-0392 body now read (sections 1, 3 to 6). **URL correction:** `sentinel.esa.int` did not resolve on 2026-12-08; the same PDF (25 pages) is at `https://sentinels.copernicus.eu/documents/247904/2142675/Thermal-Denoising-of-Products-Generated-by-Sentinel-1-IPF`. Method: noise = range LUT x azimuth LUT per sub-swath block; DN^2 - noise, negatives to 0. Implemented in `tools/calibrate.py` | ledger L7 |
| S18 | This product (IPF 004.03, COGifier 001.00): calibration 27 vectors, every 40 px (634 points, last at 25296), lines 0 to 17461 (beyond the 16789 image lines); noise range 26 vectors, 637 points, lines every 672; noise azimuth 3 blocks (IW1 0-8525, IW2 8526-17335, IW3 17336-25296), each over all lines, LUT every 10 lines | XML of the 2026-12-07 scene |
| S19 | Calibration result checked (ledger L8): VH noise level over sea about -25 to -26 dB before removal, in the range of the IW VH NESZ curves of MPC-0392 figures 1 and 3 (about -22 to -30 dB); inter-swath step reduced from -0.73 to -0.14 dB. 14 % of VH pixels clipped to 0 (calm sea below the noise). Ships visible by eye as bright dots in the VH quicklook. Scene of orbit 164 is two thirds land (Sumatra) | ledger L8, L9 |
| S20 | Box 100.25 2.35 101.15 3.00 (W S E N), 100 x 72 km, inside all 26 scene outlines of 2026-06-30 to 2026-12-08, 4.1 % bright (VH > -22 dB) cells. Runner-up with less coast: 100.30 2.35 101.15 3.00, 95 x 72 km, 2.1 %. Not checked: whether the main shipping lane runs through the box (no source read yet; do not claim it in the text without one). Not checked: coverage before 2026-06-30 (Sentinel-1A had other slice positions) | ledger L10; `tools/choose_box.py` |
| S21 | S3 read in place works with keys from .env: GDAL `/vsis3/` with `AWS_S3_ENDPOINT=eodata.dataspace.copernicus.eu`, `AWS_VIRTUAL_HOSTING=FALSE`; the SAFE driver opens `.../X.SAFE/manifest.safe` over S3; the .SAFE path comes from the STAC asset `safe_manifest`. Box: 277 MB, 136 requests, 99 s for VV+VH incl. calibration; zip way: 1185 MB download (~105 s, L4) + 53 s. Identical pixels. CDSE S3 page: keys have an expiry date chosen when made; the secret is shown once | ledger L11; https://documentation.dataspace.copernicus.eu/APIs/S3.html (read 2026-12-08) |
| S22 | For M1: in the box, 42 % of VH pixels are 0 after noise removal (calm sea below the noise floor); VV 0.5 %. CFAR on VH must handle many zeros, or detection uses VV, or a sum. Decide in M1 | ledger L11 |
| G12 | GitHub Free for personal accounts includes "GitHub Pages in public repositories"; creating a site: if the account uses GitHub Free, "the repository must be public". Where a plan allows a private repository, the site is still "publicly available on the internet"; private publishing needs GitHub Enterprise Cloud (organization). Whether GitHub Pro may publish from a private repository is not stated plainly on the pages read | https://docs.github.com/en/get-started/learning-about-github/githubs-plans ; https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site ; https://docs.github.com/en/pages/getting-started-with-github-pages/changing-the-visibility-of-your-github-pages-site |
| G13 | Events caused by the repository's GITHUB_TOKEN "do not create workflow runs", except `workflow_dispatch` and `repository_dispatch`; so the bot's history commit does not start a push-triggered workflow. `workflow_run` chains at most three levels; whether it fires for a run started by GITHUB_TOKEN was not read verbatim | https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows |

## D12: what the machine learning detector keeps before it joins the daily run

Chapter 6 (ledger L78): the forest finds 34 of 36 labelled targets against 25 for the classic detector, but only 0.58
of its points are called a target by both blind labellers, against 0.78; its new points 0.45, and as low as 0.28 on
scenes with large bright patches of sea, which the random tiles hardly sampled (46 of 500 tiles with more than 10 %
bright sea). Options: keep p >= 0.5 and show both methods on the map as they are; raise the threshold; add training
examples from bright sea. Whatever is chosen must be fixed before it is tested, on scenes not used so far (the M4
runs), not on the crops of L78.

**Decided 2026-12-09 (author): show both as they are.** The forest stays as in L75 (p >= 0.5, trained on the whole
table); no threshold or training change. The map shows the two methods with a switch, and says what each costs: the
machine learning points find more of the labelled targets but fewer of them are targets (L78); each point shows its
`p_target`. Both methods are measured again on the M4 scenes, with nothing tuned on them. Rejected: raising the
threshold now (it would be chosen on the crops of L78), adding bright-sea examples now (a new training table and a
new blind test before the map can show anything).

**2026-12-09, map layer now (author, L86):** the machine learning points are shown before the end of the two weeks, as
a map layer only: `inputs/history/ml_points.csv`, made offline, the points with no classic point within 100 m in pink,
with the forest score in the popup. The daily run is unchanged; new scenes get machine learning points once the run
includes them.

## D13: the lower threshold replaces the random forest

**Decided 2026-12-10 (author): "Lower threshold instead".** The final audit (ledger L89) compared the forest with the
simplest alternative, the score alone. On the held-out tiles of Chapter 5, keeping per scene as many candidates as
the forest kept, the score found 35 of 36 targets (8 kept labelled nothing) against the forest's 34 (9); the score
ranks the tile candidates at least as well (AUC 0.985 against 0.968), and among the 525 new points judged blind it
ranks the answers better (0.763 against 0.689). Gradient boosting and logistic regression on the same 13
measurements did no better. Detections of Global Fishing Watch cannot supply the missing examples: on 20 scenes,
93 of some 72,000 candidates beyond 1 km from land with a score under 80 have a detection within 200 m, and no
detection cannot mean nothing, since its detector misses most vessels under 15 m.

What changes: the second layer of the map is the score of step 8 above 25 (`tools/low_detect.py`; objects grown down
to 10 and joined within 100 m, at most 600 m long), the points with no classic point within 100 m, in
`inputs/history/low_points.csv` (made offline by `temp/low_history.py`; it replaces `ml_points.csv`). The threshold
25 is the lowest of the score's curve in Chapter 5 whose kept candidates labelled nothing are no more than the
forest's 9: chosen on the labels of the five test scenes, so the M4 scenes are its first untouched test. Chapter 5
keeps the forest as the lesson (a model is compared with a baseline, and dropped when it does not beat it); Chapter 6
measures the lower threshold where its points were judged. The daily run is unchanged during M4; whether it adds the
lower threshold afterwards is open (settled on 2026-12-15, below). Rejected: another algorithm (none beat the score); training from Global Fishing
Watch (above); a new labelling round with bright-sea examples (possible later, and a new blind test with it).

**Added 2026-12-10 (author: "Add the GFW test").** The expert-labelled training tiles of Global Fishing Watch were
tested as training data in Chapter 5, section 10 (ledger L90): an image model trained on them learns their task
but fails the rule fixed before the test, and neither adding our labels nor weighing it with the score beats the
score. The decision stands. Further tests stay within NumPy, SciPy and scikit-learn (author: no PyTorch or
TensorFlow).

**Added 2026-12-10 (author: "Untouched test first", then "Yes, add both").** A forest on the score and 11 shape
numbers of each object (`image_model.shape_forest`) passed an untouched test fixed beforehand (ledger L91): on 389
new points of the lower threshold in 21 scenes never labelled, area under the curve 0.802 against 0.749 for the score,
difference +0.053 (95 % +0.023 to +0.083). It ranks; as a filter it is not clearly better. So the lower threshold stays
the second detector, and the shape score is added as a confidence: column `p_shape` of `inputs/history/low_points.csv`
(`temp/low_shape.py`; the five test scenes scored by a forest without their own labels), shown on the map as filled,
half filled or hollow pink points (0.75 and above, 0.5 to 0.75, under 0.5; bands set after the test), and taught in
Chapter 5, section 11. The daily run is unchanged during M4.

**Added 2026-12-10, after the audit of the backfills (`checks/final_audit/E_after_backfill.md`, ledger L97).** The
lower threshold now drops azimuth ghosts with the rule of step 9 (`tools/low_detect.py`); without it the ghost of a
bright ship removed from the classic points came back as a new point (910 of 7,062). On the 350 points of the
untouched test left, the bands give 0.87, 0.53 and 0.34. Against Global Fishing Watch detections the shape score ranks
worse than the score (0.558 against 0.669), so it is described as ranking the points as visual labellers judge them.
The decision stands.

**Added 2026-12-15 (author: "Can you make the runner have scikit-learn? So it can do the machine learning process by
them self, and no longer rely on my computer").** The daily run adds the lower threshold and its shape score, before
the end of M4: step 10 of `tools/run.py` (`tools/low_scene.py`), with scikit-learn 1.9.1 on the runner, the version
of the author's computer (D4). It is what `temp/low_history.py` and `temp/low_shape.py` did offline, for one scene: the
same detection, the ghost rule with the scene's own annotation, and the forest of the whole table of `inputs/ml`. On
2026-12-07 it gives the 126 committed rows exactly (ledger L100). Step 10 is extra, like the image (D8): if it fails,
the scene is added without these points, and `--low-only` adds them later. Nothing of the threshold or the forest is
chosen on the M4 scenes, so they stay the untouched test of z 25. Rejected: keeping the points offline until M4 ends
(the map would lack them for every new scene until someone runs them by hand).
