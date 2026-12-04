# Map Maker Cardiff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a playable-area heightmap and independent road and water overlays for Cardiff, verify them in Cities: Skylines II, and turn that verified workflow into a simple desktop app.

**Architecture:** A local export engine owns the metre-based map frame, elevation encoding and vector rendering. The desktop map picker edits the same saved project used by the command-line engine. Each stage ends with a runnable deliverable and a pass/fail gate.

**Tech Stack:** Proposed starting stack is Python, GDAL/OGR/PROJ, NumPy and pytest. Proposed desktop stack is PySide6 with an embedded MapLibre map. Confirm GDAL and Qt packaging feasibility before committing to distributable builds.

**Spec:** The initial research in the project conversation and the Cardiff brief. This plan records working assumptions for review.

## Global Constraints

- Cardiff test area includes the city centre, Cardiff Bay and Barrage, the Taff and Ely, and the M4 corridor across the north. Junctions 30 through 33 are the coverage target. Leave visible margin beyond the motorway where possible.
- Use British National Grid (EPSG:27700), grid north up, for Cardiff processing. Record the exact bounds, CRS, raster dimensions and affine transform. The interactive basemap is for picking and previewing.
- Vanilla preset uses a 14,336 m playable square and a concentric 57,344 m world square. Both heightmaps are 4096 × 4096 single-band UInt16 grayscale PNGs. At native extent the pixel sizes are 3.5 m and 14 m. The inner 1024 × 1024 world pixels cover the playable area.
- Keep elevation signed and in metres until encoding. Use one explicit scale and offset for both heightmaps. Reject unhandled NoData and clipping. Record importer settings and the observed game build in the acceptance report.
- Output to a user-selected folder so the Mac can prepare files for the machine running CS2. Start with manual installation into the game folders. Roads and water PNGs are tracing guides. The editor still needs water sources and roads.
- Carry data source, licence and attribution into the export package. Track data and caches separately from source control. Pin tested dependencies at implementation time.

## Review Focus

- Wrong orientation or mismatched areas → Stage 1 synthetic asymmetric raster and Stage 5 in-game landmarks.
- Missing land/offshore elevation or unknown vertical datum → Stage 2 coverage report and explicit fallback or failure.
- Unsigned conversion clipping low ground or creating a seam → Stages 2 and 5 numerical checks and in-game inspection.
- Islands, narrow rivers and disconnected overlays → Stage 3 vector fixtures and Cardiff inspection.
- Shutdown, cancellation or provider failure leaving a broken export → Stage 7 interrupted-run tests.

## Stage 1 — Lock the Cardiff frame

**Files:** `examples/cardiff/project.json`, `src/map_maker/frame.py`, `tests/test_frame.py`, `docs/cardiff-acceptance.md`.

**Interface:** `MapFrame(crs, centre_easting, centre_northing)` exposes `grid(kind, pixels) -> GridSpec` with bounds, shape and transform. Serialize the frame as versioned JSON.

- [x] Preview a provisional centre of E 316,500 m, N 179,500 m. The candidate playable bounds are E 309,332–323,668 m and N 172,332–186,668 m. Check actual road and landmark geometry before freezing the centre.
- [x] Mark Cardiff Castle or Central, Cardiff Bay Barrage, Taff and Ely crossings, the A48(M) approach, and M4 J30–J33 on the preview. Adjust the centre if necessary. Aim for 500 m of headroom north of the target M4 segment. Check that motorway approaches remain legible and have a usable route to the map edge.
- [x] Add tests for exact centre alignment, dimensions, north-up orientation with asymmetric points, and the world grid's inner 1024 pixels covering the playable bounds.
- [x] **Gate:** Save the agreed Cardiff frame and annotated preview. All required landmarks fit, and `python -m pytest tests/test_frame.py` passes. If coverage is tight, review the map before downloading full-resolution data.

Review outcome: [Frame comparison and measured margins](../../cardiff-acceptance.md). The revised centre (E 315,550, N 177,700) adds 800 m of estuary coverage over the previous preview and leaves 1,099 m above the M4 corridor. The A48 approach crosses the eastern edge. The St Mellons motorway junction lies outside. Stage 1 passed on 1 December 2026.

## Stage 2 — Export the Cardiff heightmap

**Files:** `src/map_maker/terrain.py`, `src/map_maker/export.py`, `src/map_maker/cli.py`, `tests/test_terrain.py`, `pyproject.toml`.

**Interface:** `warp_terrain(sources, grid) -> ElevationGrid` supplies metre values and a validity mask. `encode_heightmap(elevation, encoding, destination) -> Path` writes the game PNG. `Encoding(min_metres, span_metres)` defines the inverse mapping from pixel values back to metres.

- [ ] Inspect the Welsh Government 1 m bare-earth DTM metadata and read just the Cardiff window from the 32-bit cloud-optimised GeoTIFF, using HTTP range reads or selected tiles. Verify NoData, units and vertical reference. Cache the clipped data locally.
- [x] Resample to the playable grid. Deliver a source coverage image and account separately for gaps on land, along the shore and offshore. Use an explicit, documented offshore placeholder where required for the baseline. Require a compatible fallback or fail for unexplained land gaps.
- [x] Add tests for signed heights, flat terrain, NoData, intentional out-of-range samples and round-trip precision within half a quantisation step. Quantise only at the end.
- [x] **Gate:** Run `python -m pytest tests/test_terrain.py`. Produce `Cardiff_Heightmap.png`, a hillshade and an export manifest. Read back the PNG to confirm its band count, sample type and dimensions. Inspect Cardiff's low ground for clipping and any false ridges at tile boundaries.

Stage 2 export and PNG verification passed. The [acceptance record](../../cardiff-acceptance.md) records the ODN evidence and the source-file metadata limitation.

## Stage 3 — Export roads and water independently

**Files:** `src/map_maker/vectors.py`, `src/map_maker/overlays.py`, `tests/test_overlays.py`. Extend the CLI.

**Interface:** `load_layers(sources, frame) -> VectorLayers` supplies road lines, water lines and water polygons. `render_overlay(layers, grid, kind, destination) -> Path` writes RGBA PNG. `make_water_mask(layers, grid) -> WaterMask` is separate from the styled image.

- [x] Clip a dated OpenStreetMap vector extract and keep source attribution. Compare motorway alignment to OS Open Roads if needed. Use mapped polygons for shores and wide rivers. Keep centreline-only channels distinct so a line cannot silently become a full-width water body.
- [x] Style motorways and major roads so they stay readable over local streets. Generate `Cardiff_Roads.png` and `Cardiff_Water.png` independently with transparent backgrounds, at 2048 or 4096 pixels from the same bounds. Export a combined review preview.
- [x] Add fixtures for a polygon with an island, a centreline-only river, an edge-crossing road and unequal north/south landmarks. Check that exporting one layer needs no output from the other and that changing size preserves georeferenced bounds.
- [x] **Gate:** Run `python -m pytest tests/test_overlays.py`. Confirm M4, the city street network, the Bay, and the Taff/Ely are visible in the correct layers and line up against terrain and the map preview.

## Stage 4 — Add the world map and export presets

**Files:** Extend `src/map_maker/export.py`, `src/map_maker/cli.py` and `tests/test_terrain.py`. Add `tests/test_export.py`.

**Interface:** `export_project(project, request, destination) -> ExportManifest` takes requested layers, preset and optional general resolution. This is the app's later export entry point.

- [x] Inventory coverage across the world square, including beyond Wales and across the estuary. Use documented fallback sources with compatible vertical references, such as a checked Great Britain terrain dataset for land and a clearly labelled offshore baseline. Prefer a complete playable-only package over a world map with unaccounted holes.
- [x] Build both rasters from the same terrain and shoreline policy. Derive the world map's centre from the playable terrain at 4:1 and check the transition around all four sides. Compute scale and offset across both rasters before encoding either.
- [x] Offer 1024, 2048, 4096 and 8192 general terrain exports as 16-bit PNG or georeferenced GeoTIFF, with a source-detail and memory estimate. Keep the CS2 heightmap output fixed at 4096. A terrain-only export works without vector data.
- [x] **Gate:** `python -m pytest tests/test_frame.py tests/test_terrain.py tests/test_export.py` passes. Both game rasters decode using identical elevation parameters. A synthetic boundary-crossing slope has no encoding offset step. Cardiff coverage and seams are reviewed in hillshade.

## Stage 5 — Import Cardiff into Cities: Skylines II

**Files:** Extend `docs/cardiff-acceptance.md` with build versions, screenshots, settings and results.

- [ ] On a machine running the game, import the playable terrain and world map into a scratch map using the recorded scale and offset. Compare several elevation checks against the source, including near sea level. Check every playable edge for steps, unexpected flat areas or cliffs.
- [ ] Load roads and water individually in the Image Overlay mod. Record mod version, scale, centre and orientation settings. Compare the M4 junctions, Bay/Barrage and at least two mapped river crossings. Target alignment within two playable terrain pixels (7 m) where the landmark is identifiable at that resolution. Record the observed limitations where it is not.
- [ ] **Gate:** Record evidence of both imports, terrain scale, orientation and overlay placement. Fix any frame or encoding defect in its owning stage before moving on. If the game or mod is unavailable, mark the gate pending. At this point the intended deliverable is Cardiff terrain and guides, with road placement and water simulation remaining editor work.

Stage 5 is pending a live editor run. The [acceptance record](../../cardiff-acceptance.md) records the game-test package and the edge checks.

## Stage 6 — Make water deepening optional

**Files:** `src/map_maker/hydrology.py`, `tests/test_hydrology.py`. Extend the CLI and Cardiff acceptance report.

**Interface:** `condition_bed(elevation, water_mask, settings) -> ElevationGrid` returns a separate raster for export. Record settings and whether the bed is unchanged, estimated or surveyed.

- [x] Start with an estimated bed driven by water masks, with adjustable depth and full cuts to the mapped water boundary. Treat Cardiff Bay upstream of the Barrage, the tidal estuary, and rivers as separate features. Preserve islands, dry land and the barrage. Resolve bridges and ambiguous masks from the preview before carving.
- [ ] Compare original and carved profiles. Only add surveyed bathymetry after checking coverage, units and vertical datum. Keep the baseline export available.
- [ ] **Gate:** `python -m pytest tests/test_hydrology.py` passes for unchanged dry cells, protected barriers, island holes, full cuts at banks, the playable-edge transition and disabled-mode identity. In the game, compare the baseline and carved Cardiff variants, place test water sources and observe simulation for overtopping, dry channels or unstable boundaries.

The optional bed export subtracts a configurable amount from each mapped water pixel’s existing elevation. Automated and offline checks are documented in the [acceptance record](../../cardiff-acceptance.md). The game simulation gate remains open.

## Stage 7 — Build and package the simple desktop workflow

**Files:** `src/map_maker/desktop.py`, `src/map_maker/ui/map.html`, `src/map_maker/project.py`, `tests/test_project.py`, `tests/test_export.py`, `README.md`.

**Interface:** `load_project(path) -> Project` and `save_project(project, path)` share the CLI schema. The desktop calls `export_project` off the UI thread.

- [ ] Open the Cardiff preset, pick a location by search or coordinates, move the playable and world squares together, and save/reopen the selection. Start with a configured, licensed basemap and imported or cached source files. Show which layers are ready.
- [ ] Expose independent export choices for Terrain, World, Roads and Water, a CS2 preset, custom resolution outside that preset, and optional depth settings. Put data sources, CRS and encoding details behind an advanced view.
- [ ] Write outputs to a temporary package before publishing them. Add tests for cancellation, offline cached sources, missing coverage and failed writes, ensuring an earlier completed package remains usable.
- [ ] **Gate:** `python -m pytest` passes. On a clean macOS test account, open Cardiff, change and save the frame, reopen it, and export the same terrain and overlays as the CLI for unchanged settings. Verify packaging and attribution. Validate a second location before describing Map Maker as general-purpose. Treat Windows packaging and additional automatic data providers as follow-on work.

Desktop progress on 1 December 2026: the Apple silicon build opens a searchable world map with editable coordinates, user-supplied elevation and vector files, and project save/reopen. Cardiff is available as a sample under Advanced Options. It exposes separate terrain, world, road and water choices and the general terrain preset. It stages packages before publication and includes tests for cancellation, missing sources and failed writes. A Boulder, Colorado terrain pair exported from imported USGS 3DEP data. The main window uses a single searchable world map. Export Maps downloads missing data in the background and builds the package, which requires visible mapped water for CS2. Custom sources, project options and export controls are under Advanced Options. In-game water simulation and clean-account installation remain open.

## Sources

- [Colossal Order map editor import and water simulation](https://colossalorder.fi/news/development-diary-map-editor/)
- [Vanilla map dimensions](https://shankscs2.github.io/cs2-maps-wiki/docs/vanilla-map-information/dimensions)
- [DataMapWales LiDAR download](https://datamap.gov.wales/maps/lidar-data-download/) and [1 m tile catalogue](https://datamap.gov.wales/layers/geonode%3Awelsh_government_lidar_tile_catalogue_2020_2023)
- [OS Open Roads](https://www.ordnancesurvey.co.uk/products/os-open-roads) and [OpenStreetMap attribution](https://www.openstreetmap.org/copyright)
- [Image Overlay](https://github.com/algernon-A/ImageOverlay)
- [EMODnet bathymetry](https://emodnet.ec.europa.eu/en/bathymetry)
