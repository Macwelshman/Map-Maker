# Map Maker Verification and Provider Expansion Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the open verification gates on the shipped app (live CS2 import, water simulation, clean-account and second-location checks), then widen automatic elevation coverage with the two WCS services already verified in the catalogue.

**Architecture:** The export engine, desktop app and catalogue are stable at 70 passing tests; this plan adds no restructuring. A new `wcs` adapter joins the existing regional download flow in `downloads.py`; manual verification gates produce evidence records that extend `docs/cardiff-acceptance.md`.

**Tech Stack:** Python 3.12, GDAL/OGR/PROJ via rasterio, NumPy, pytest (existing pins in `pyproject.toml`). No new dependencies.

**Spec:** `docs/superpowers/plans/2026-12-01-map-maker-cardiff.md` (the seven-stage plan; Stages 5–7 gates remain open) and `docs/cardiff-acceptance.md` (acceptance record).

## Global Constraints

- Keep all 70 existing tests passing at every task boundary. Run `.venv/bin/python -m pytest -q` from the project root.
- Elevation stays signed and in metres until encoding; a new provider must record its vertical datum, licence and attribution in `src/map_maker/elevation_catalogue.json` before it can serve automatic downloads.
- A failing or unexpectedly-formatted provider response must degrade to the existing global fallback with a recorded notice, never break an export.
- Automatic downloads use public, no-sign-in endpoints only. Do not add services that need registration or an API key.
- Regional cache folders are versioned (`downloads.detail_cache_folder`); a new provider set must bump the version so stale fallback caches are replaced, following the existing `regional-v3`/`regional-v4` pattern.
- Rebuild `dist/Map Maker.app` only after all code tasks pass, ad-hoc sign it, and smoke-test one export.

## Review Focus

- A WCS service that is up for capabilities but broken for GetCoverage (observed live on 4 December 2026 for both candidates) → the adapter must raise a typed error that `download_detail` records as a notice and falls back, pinned by a test in Task 2.
- Multipart WCS bodies whose binary part is itself an OWS exception report → the adapter must detect the exception instead of writing a corrupt raster, pinned in Task 2.
- A stale frame cache from the pre-WCS provider set silently hiding new coverage → `detail_cache_folder` version bump, pinned in Task 2.
- A live CS2 import that reveals a datum or scale defect the offline checks cannot see → Task 1 records build versions and landmark comparisons so any fix lands in the owning stage, per the Stage 5 gate.
- A clean-account machine missing Python runtime assumptions or cached attribution → Task 3 checklist verifies install, Cardiff open/save/reopen, and export parity with the CLI.

---

### Task 1: Run the live Cardiff import and close the Stage 5 gate (manual, on the Windows gaming PC)

**Files:**
- Modify: `docs/cardiff-acceptance.md` (append Stage 5 evidence)
- Modify: `docs/superpowers/plans/2026-12-01-map-maker-cardiff.md` (tick Stage 5 and Stage 6 game-simulation boxes)

**Interfaces:**
- Consumes: the existing game-test package `outputs/Cardiff-Game-Test/` (two 4096 × 4096 terrain PNGs, two guide PNGs, `Import-Test.md`, `CS2-Heightmap-Import.md`, manifest).
- Produces: recorded build versions, importer settings, landmark alignment notes and edge inspection; a verdict per the Stage 5 gate.

This task is manual. No code changes; do not proceed to Task 4 packaging claims until it is done or explicitly deferred.

- [ ] **Step 1: Transfer the package**

Copy `outputs/Cardiff-Game-Test/` to the Windows gaming PC. Do not regenerate it; the pair encodes min −16 m, span 1,024 m and is paired for import.

- [ ] **Step 2: Import terrain in a blank scratch map**

Follow `Import-Test.md`: Height Scale **1024** for this pair, Height Offset **0 m**, estuary at **+16.28 m**, Bay at **+20.25 m** absolute game coordinates. Load both PNGs as playable and world terrain.

- [ ] **Step 3: Load the guides**

Copy `Cardiff_Roads.png` and `Cardiff_Water.png` into the game's Overlays folder; in Image Overlay use centred placement at the default 14,336 m playable width, zero offset, zero rotation. Check each overlay individually.

- [ ] **Step 4: Record the checks**

Compare the Bay Barrage, the Clarence Road crossing of the Taff, the Penarth Road crossing of the Ely, and M4 J30, J32 and J33; inspect all four playable edges for steps or cliffs (the world hillshade notes 6.61 m and 6.02 m local departures at the north and west edges). Place test water sources and observe the deepened-bed variant for overtopping or dry channels. Screenshot each result.

- [ ] **Step 5: Write the evidence and gate verdict**

Append game build, mod version, importer settings, screenshots and the landmark/edge findings to `docs/cardiff-acceptance.md`. Mark the Stage 5 gate passed in the 2026-12-01 plan only if the evidence is recorded; if a frame or encoding defect appears, record it and fix it in the owning stage before any packaging claim. If the game is unavailable, leave the gate pending and say so in the acceptance record.

### Task 2: Add a WCS adapter for the Poland and Australia regional surveys

**Files:**
- Create: `src/map_maker/wcs.py`
- Modify: `src/map_maker/regional_rasters.py` (re-export `download_wcs` alongside `download_rasters`)
- Modify: `src/map_maker/downloads.py` (adapter tuple in `catalogue_providers`, branch in `download_detail`, version bump in `detail_cache_folder`)
- Modify: `src/map_maker/elevation_catalogue.json` (adapter, search bounds and attribution for `poland-gugik-nmt` and `australia-ga-lidar-5m`)
- Test: `tests/test_wcs.py`
- Modify: `tests/test_downloads.py` (extend the automatic-source set assertion and the cache-replacement parametrisation)

**Interfaces:**
- Consumes: `regional_rasters.intersects`, `regional_rasters.geographic_bounds`, `regional_rasters.write_mosaic`, `downloads.fetch`, the `MapFrame.grid(kind)` API from `frame.py`.
- Produces: `wcs_coverage(provider, bounds, fetch) -> tuple[np.ndarray, float]` in `map_maker.wcs` (metres, metres nodata, WGS84-ordered `bounds`); `download_wcs(key, provider, frame, directory, fetch, check_cancel, progress) -> dict` in `map_maker.wcs`, mirroring the `survey_playable` / `survey_world` / `survey_centre_covered` / `regional_attribution` / `error` metadata contract that `download_detail` already expects from `download_rasters`.

Both candidate services need re-verification first: on 4 December 2026, GUGiK's WCS returned HTTP 400 "Raster size out of range" for a tiny bbox and Geoscience Australia returned HTTP 404 with "Failed to get coverage data" inside a multipart body, although both answered GetCapabilities and their catalogue notes record earlier verified downloads. The adapter must treat either failure as the normal fallback path.

- [ ] **Step 1: Re-probe both services and record the result**

Run a GetCapabilities and one small GetCoverage against each endpoint (see Global Constraints for the no-registration rule). Note the response shapes in the task outcome: GUGiK coverage id `DTM_PL-KRON86-NH_TIFF` in EPSG:2180; Geoscience Australia coverage id `Coverage1` in EPSG:4326. If a service still fails, keep its catalogue entry as reference-only (no adapter key) and continue; do not guess new parameters beyond the documented ones.

- [ ] **Step 2: Write the failing multipart test**

Create `tests/test_wcs.py`. The test writes a 4 × 4 float32 GeoTIFF fixture with `rasterio` (nodata −9999, `from_origin` transform matching the requested bounds), wraps its bytes in a multipart body, and asserts exact equality:

```python
def test_wcs_coverage_parses_multipart_geotiff(tmp_path):
    from map_maker.wcs import wcs_coverage
    body = multipart_body(fixture_tiff(tmp_path, bounds=(151.2, -33.87, 151.23, -33.85)))
    values, nodata = wcs_coverage({"coverage": "Coverage1", "crs": "EPSG:4326"},
                                  (151.2, -33.87, 151.23, -33.85), lambda _: body)
    assert values.shape == (4, 4) and nodata == -9999
    np.testing.assert_array_equal(values, fixture_values)
```

with `fixture_tiff` and `fixture_values` defined in the same test module and `bounds` equal to the frame's requested rectangle.

- [ ] **Step 3: Write the failing error-path test**

In the same file, `test_wcs_coverage_raises_on_exception_body`: a body whose binary part starts with `<?xml` (an OWS `ExceptionReport`, as observed live) and a plain-HTTP-error path both raise `ValueError` carrying the server's exception text. Also `test_wcs_coverage_rejects_bounds_mismatch`: a valid-looking GeoTIFF whose transform does not match the requested bounds raises `ValueError`.

- [ ] **Step 4: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_wcs.py -v`
Expected: FAIL with `ModuleNotFoundError: map_maker.wcs`.

- [ ] **Step 5: Implement `wcs_coverage` and `download_wcs` in `src/map_maker/wcs.py`**

`wcs_coverage` requests one GetCoverage per bounds rectangle: KVP query with `service=WCS&version=2.0.1&request=GetCoverage` plus the provider's `coverage` id, provider `crs`, `format=image/tiff` and the bbox; it splits the response on the `--wcs` boundary, requires a `Content-Type: image/tiff` part whose body opens with a TIFF magic (`II*\0` or `MM\0*`), raises `ValueError` with the `ows:ExceptionText` when the body or the binary part is XML, and returns a float32 array plus nodata after checking the transform against the requested bounds with `atol=.03`. `download_wcs` loops `("playable", "world")` exactly like `download_rasters`, uses `geographic_bounds`, writes each raster with `write_mosaic`-compatible output settings (`float32`, nodata `nan`, metres band unit), sets `survey_centre_covered` from the centre pixel, and never re-raises provider errors — it returns them under `error`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_wcs.py -v`
Expected: PASS.

- [ ] **Step 7: Wire the catalogue and download flow**

Add `"wcs"` to the accepted adapter tuple in `downloads.catalogue_providers`, an `elif provider["adapter"] == "wcs":` branch in `download_detail` calling `download_wcs`, and update `detail_cache_folder` to return `"regional-v5"` when a WCS-provider frame is detected (the same stale-cache pattern as `regional-v4`). For each live-verified service add `adapter: "wcs"`, its `coverage` id, `crs`, `search_bounds` (GUGiK `[14.1, 49.0, 24.1, 54.8]`; Geoscience Australia `[114.098, -43.463, 153.677, -9.866]` from the capabilities bounding box), `attribution` and keep the licence text. Update `test_catalogue_supplies_automatic_sources_and_keeps_reference_sources_separate` to the new adapter set and extend `test_catalogue_download_replaces_old_fallback_cache` with `(17.03, 52.23, "poland-gugik-nmt")` and `(144.96, -37.81, "australia-ga-lidar-5m")`.

- [ ] **Step 8: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass (70 + new), no warnings beyond the two existing GDAL ones.

- [ ] **Step 9: Verify one real frame end-to-end if the service is live**

If Step 1 found a working service, run the CLI for a small frame inside its coverage (for example Warsaw at E 6,496,000 / N 5,223,000 in EPSG:2180) into a temporary output folder, and read back the manifest to confirm the survey is recorded with attribution. If either service is still broken, stop here and record that the catalogue entry stays reference-only.

### Task 3: Clean-account and second-location verification (manual)

**Files:**
- Modify: `docs/cardiff-acceptance.md` (append the verification record)

**Interfaces:**
- Consumes: `dist/Map Maker.app` and the existing Boulder (USGS 3DEP) precedent for a second location.
- Produces: a signed-off record that the app works on a clean macOS account and for a second provider path.

- [ ] **Step 1: Clean macOS test account**

Create or use a clean macOS user account. Install nothing beyond the app itself. Open Cardiff from **Advanced Options → Cardiff Sample**, change the frame, save the project, reopen it, and export the same terrain and overlays as the CLI produced for unchanged settings. Verify the package contents and attribution text.

- [ ] **Step 2: Second location**

Export one location outside Wales and outside the United States that exercises a different adapter (Amsterdam via the Netherlands AHN atom feed already has a recovered cache in `outputs/`, or Oslo via Norway DTM1). Compare against the CLI export for the same frame.

- [ ] **Step 3: Record the outcome**

Append account, app version, exports compared and any divergence to `docs/cardiff-acceptance.md`. Only after this passes may the README describe Map Maker as general-purpose.

### Task 4: Rebuild, sign and smoke-test the app

**Files:**
- Rebuild: `dist/Map Maker.app`
- Modify: `README.md` (automatic-provider list)

**Interfaces:**
- Consumes: Tasks 2's merged code (if any service went live) and Task 3's sign-off.
- Produces: the shipped `dist/Map Maker.app` and an updated README provider list.

- [ ] **Step 1: Update the README provider list**

Add the newly verified services to the sentence beginning "It automatically checks Welsh Government LiDAR…", keeping the existing wording pattern and attribution links.

- [ ] **Step 2: Rebuild and sign**

Rebuild with the existing PyInstaller workflow, ad-hoc sign, and confirm `codesign -dv` reports the arm64 bundle and `dist/Map Maker.app` opens.

- [ ] **Step 3: Smoke export**

Run one packaged export (Cardiff sample is sufficient) and confirm the manifest, guides and staged-package behaviour are unchanged from the previous build.

## Sources

- [Colossal Order map editor documentation](https://colossalorder.fi/news/development-diary-map-editor/)
- [GUGiK NMT WCS](https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMT/GRID1/WCS/DigitalTerrainModelFormatTIFF)
- [Geoscience Australia DEM LiDAR 5 m WCS](https://services.ga.gov.au/gis/services/DEM_LiDAR_5m_2025/MapServer/WCSServer)
- [OGC WCS 2.0 standard](https://www.ogc.org/standards/wcs/)
