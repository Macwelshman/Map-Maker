# Map Maker Generic Start Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the shipped app start generic for a location anywhere in the world, with Cardiff reduced from a default to an explicitly loaded sample and no Cardiff-specific behaviour leaking into generic workflows.

**Architecture:** Remove the eager Cardiff project load and the automatic water-deepening path that requires the Cardiff cache; start the window on the neutral default frame with generic naming and a neutral cache default. Generalise the two hard-coded water zone labels so generic frames never see "Cardiff" wording, and keep the Cardiff water setup and barrage protection only behind the explicit sample path.

**Tech Stack:** Python 3.12, existing PySide6/rasterio stack, pytest (existing pins). No new dependencies.

**Spec:** User direction from 4 December 2026 ("remove the Cardiff default and make it generic for users anywhere"), superseding the desktop assumptions in `docs/superpowers/plans/2026-12-01-map-maker-cardiff.md` Stage 7.

## Global Constraints

- Keep all existing tests passing at every task boundary. Run `.venv/bin/python -m pytest -q` from the project root.
- Do not delete or rename the Cardiff sample project (`examples/cardiff/project.json`), its cache tools, or the Cardiff acceptance evidence; genericity must not break the manual Stage 5 verification plan.
- Automatic downloads and exports must not depend on any single location: any error message, cache default or guide text that names Cardiff must be reachable only through an explicit Cardiff action.
- Keep the app bundle working under PyInstaller (`RESOURCES`, `_MEIPASS`); the neutral start must not require files outside the bundle.
- Rebuild `dist/Map Maker.app` only after all code tasks pass, ad-hoc sign it, and smoke-test one generic export.

## Review Focus

- A first launch on a machine with no Cardiff cache showing a confusing "Required terrain unavailable" or a Cardiff-named cache path → neutral labels and no eager source checks, pinned in Tasks 1 and 2.
- A generic frame silently using Cardiff tidal or Barrage shapefiles when water deepening is enabled → the automatic zone path must reject non-matching caches with a generic message instead of a Cardiff-specific one, pinned in Task 3.
- An exported Water Setup.md for a non-Cardiff location containing Cardiff sea-level advice → the guide text must be conditional on the Cardiff frame only, pinned in Task 4.
- A saved user project whose name happens to be "Cardiff Maps" being silently renamed when the frame changes → the rename rule must follow the sample identity, not the name string, pinned in Task 2.
- The packaged app failing to start because the default cache path no longer exists → the neutral default must be created lazily or handled by the existing missing-directory path, pinned in Task 5.

---

### Task 1: Neutral start state in the desktop window

**Files:**
- Modify: `src/map_maker/desktop.py` (constructor lines ~105–113; `open_cardiff` unchanged in behaviour)
- Modify: `tests/test_project.py` or add `tests/test_desktop_start.py` (new smoke assertions only if the existing `--smoke` harness is extended)

**Interfaces:**
- Consumes: the existing `MapMaker.__init__`, `self.frame = frame_at(0, 20)`, `self.suggested_name`, `self.settings` QSettings keys.
- Produces: a `MapMaker` whose default state has no Cardiff project loaded until `open_cardiff()` runs, `self.cache` defaulting to `base / "cache"`, and `self.suggested_name` defaulting to `"Map Export"`.

- [ ] **Step 1: Change the constructor defaults**

Remove `self.cardiff = load_project(RESOURCES / "examples/cardiff/project.json")` from `__init__`; set `self.cardiff = None`. Change the cache default to `Path(self.settings.value("cache", str(base / "cache")))`. Keep `self.frame = frame_at(0, 20)` and `self.suggested_name = "Map Export"`.

- [ ] **Step 2: Make every `self.cardiff` consumer handle `None`**

In `refresh()`, the label `"Cardiff sample cache"` must read the actual cache folder name without the word "Cardiff" when `self.cardiff is None` (e.g. `f"Source cache · {self.cache.name}"`), and `source_status(self.cache, self.frame, self.cardiff)` must not be called with `None`; when `self.cardiff is None`, use the empty `MapSources()` readiness path instead. In `open_project()`, drop the `frame != self.cardiff` condition and always reset `self.sources = None` handling to the imported-sources path. In `choose_sources()`, the `"Cardiff Maps"` rename check becomes `if self.cardiff is not None and self.name.text() == "Cardiff Maps" and self.frame != self.cardiff:`. In `configure_depths()`, keep the existing `bay_depth` label (see Task 3 for generalising it) but skip it when `self.cardiff is None` the same way it skips when sources are attached. The `--smoke` branch in `main()` keeps `window.open_cardiff()` before its assertions, so packaged Cardiff smoke tests are unchanged.

- [ ] **Step 3: Run the tests**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass. The desktop module is not imported by tests, so verify with `MAP_MAKER_DATA_DIR=/tmp/mm-smoke .venv/bin/python -m map_maker.desktop --smoke-output /tmp/mm-out` (add `--smoke` behaviour only if already supported; otherwise run the existing `--smoke-output` path and confirm the window constructs).

- [ ] **Step 4: Commit**

```bash
git add src/map_maker/desktop.py
git commit -m "feat: start desktop window with a generic default state"
```

(If the project is not a git repository, skip commit steps and note the skip.)

### Task 2: Rename the default project naming and cache button

**Files:**
- Modify: `src/map_maker/desktop.py` (button labels ~164, ~186; `open_cardiff` ~416; `refresh` label ~341)
- Modify: `README.md` (paragraphs ~7, ~27)

**Interfaces:**
- Consumes: Task 1's `self.cardiff = None` default.
- Produces: UI text where the only Cardiff mention is the explicit "Cardiff Sample" button, and the cache chooser is labelled generically.

- [ ] **Step 1: Update the sidebar labels**

Keep the "Cardiff Sample" button as-is (explicit opt-in). Change the cache button from `"Choose Cardiff cache…"` to `"Choose source cache…"`. Change the advanced cache label to `"Source cache · {name}"` when no sample is loaded (Task 1 already handles the `None` case; align the wording here).

- [ ] **Step 2: Update the README**

Replace "The established Cardiff frame is available under **Advanced Options → Cardiff Sample**" with wording that the app starts generic anywhere and Cardiff is an optional sample under Advanced Options. Update the "Cardiff Sample loads the existing Cardiff configuration…" paragraph to reference the renamed cache button.

- [ ] **Step 3: Run the tests**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add src/map_maker/desktop.py README.md
git commit -m "feat: generic sidebar labels with Cardiff as explicit sample"
```

### Task 3: Generic water-deepening zone paths

**Files:**
- Modify: `src/map_maker/hydrology.py` (`water_bed_zones` ~29–49; `BedSettings` unchanged)
- Modify: `src/map_maker/vectors.py` (~48, the `"Cardiff Bay Barrage"` name filter)
- Modify: `src/map_maker/presets.py` (`bed_report["protection"]` ~112)
- Modify: `src/map_maker/desktop.py` (`configure_depths` labels ~615)
- Test: `tests/test_hydrology.py` (new rejection test), `tests/test_sources.py` (if it covers the protection filter)

**Interfaces:**
- Consumes: `BedSettings`, `water_bed_zones(cache, frame, custom=None)`, `condition_bed(elevation, water_mask, settings, pixel_metres)` (unchanged signatures).
- Produces: `water_bed_zones` that raises a generic `ValueError` when the automatic cache lacks the expected Barrage protection layer, and no Cardiff-specific text in `presets.py` bed reports for non-sample frames.

The automatic (non-custom) zone path currently requires the Cardiff cache's `ST_TidalWater` and a road named `"Cardiff Bay Barrage"` in `gis_osm_roads_free_1`, and hard-codes category 2 ("bay") for Cardiff Bay polygons. For generic frames the automatic path must either reject cleanly with a generic message or skip the bay/barrage assumptions; the custom (user-attached sources) path already accepts arbitrary vectors and must keep working unchanged.

- [ ] **Step 1: Write the failing rejection test**

```python
def test_automatic_bed_rejects_generic_cache_with_clear_message(tmp_path):
    from map_maker.hydrology import water_bed_zones
    from map_maker.frame import MapFrame
    frame = MapFrame("EPSG:32631", 500000, 4200000)
    (tmp_path / "vectors").mkdir()
    with pytest.raises(ValueError, match="water polygons"):
        water_bed_zones(tmp_path, frame)
```

(Adjust the expected message to the final wording; the assertion is that a cache without the Cardiff-specific layers fails with a generic, actionable error rather than a KeyError or a Cardiff-only message.)

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_hydrology.py::test_automatic_bed_rejects_generic_cache_with_clear_message -v`
Expected: FAIL with KeyError or the current Cardiff-specific `ValueError`.

- [ ] **Step 3: Generalise the automatic path**

In `water_bed_zones`, keep the automatic path Cardiff-only but make its failure generic: when `custom is None` and the expected shapefiles (`ST_TidalWater` or the named protection road) are missing, raise `ValueError("Attach water polygons through Data Sources… to deepen water for this location.")` instead of the current `KeyError`/Barrage-specific message. The automatic path continues to use the `"Cardiff Bay Barrage"` name filter and the bay/tidal categories, because it is only meaningful for the Cardiff cache. In `presets.py`, keep the Cardiff `bed_report["protection"]` text for the automatic path (it now can only be reached with the Cardiff cache); the custom path wording is unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_hydrology.py tests/test_sources.py -v`
Expected: PASS, including the new test.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/map_maker/hydrology.py src/map_maker/vectors.py src/map_maker/presets.py tests/test_hydrology.py
git commit -m "feat: generic water-deepening zone handling"
```

### Task 4: Conditional water setup guide text

**Files:**
- Modify: `src/map_maker/desktop_export.py` (`write_water_setup` ~123–150)
- Test: `tests/test_project.py` (extend the existing CS2 export test to assert guide text)

**Interfaces:**
- Consumes: `write_water_setup(package, frame, terrain, has_water_guide)`, the terrain manifest `cs2_import` settings (unchanged signatures).
- Produces: `Water Setup.md` whose Cardiff sea-level advice appears only when `frame` matches the Cardiff sample frame.

- [ ] **Step 1: Write the failing assertion**

In `tests/test_project.py`, extend `test_cs2_exports_terrain_without_mapped_water` (or add a sibling test) so that after the mocked export the test reads `Water Setup.md` and asserts it contains no "Cardiff" text for a non-Cardiff frame.

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_project.py -v`
Expected: FAIL with Cardiff text present (the current code appends the Cardiff advice whenever `frame.crs == "EPSG:27700"` and the centre matches, which already gates on the frame — verify the existing gate is sufficient and only generalise the message if it leaks).

- [ ] **Step 3: Generalise or confirm the gate**

If the existing `frame.crs == "EPSG:27700" and (centre == (315550, 177700))` gate is correct, keep it and note that in the test comment; otherwise replace the frame test with an explicit sample-frame constant imported from one shared location. Do not add Cardiff advice for any other frame.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/map_maker/desktop_export.py tests/test_project.py
git commit -m "test: keep Cardiff water advice out of generic exports"
```

### Task 5: Rebuild, sign and smoke-test the generic app

**Files:**
- Rebuild: `dist/Map Maker.app`
- Modify: `docs/cardiff-acceptance.md` (append the generic-start verification note)

**Interfaces:**
- Consumes: Tasks 1–4 merged code.
- Produces: the shipped generic `dist/Map Maker.app` and a recorded verification note.

- [ ] **Step 1: Rebuild and sign**

Rebuild with `tools/build_macos.sh`, ad-hoc sign, and confirm `codesign -dv` reports the arm64 bundle.

- [ ] **Step 2: Generic smoke test**

Launch the packaged app on a frame other than Cardiff (search a coastal city), enable water deepening with no attached sources, and confirm the app shows a generic missing-data message rather than a Cardiff error. Export one terrain pair and confirm the manifest and `Water Setup.md` contain no Cardiff text.

- [ ] **Step 3: Record the outcome**

Append the generic-start verification note to `docs/cardiff-acceptance.md`.

## Sources

- [Colossal Order map editor documentation](https://colossalorder.fi/news/development-diary-map-editor/)
