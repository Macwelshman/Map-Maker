# Map Maker

Map Maker exports terrain and tracing guides for Cities: Skylines II. The desktop app opens a searchable world map. A map package can include the playable heightmap, the surrounding world, and separate roads and water guides.

New to Map Maker? The [user guide](docs/user-guide.md) walks through installing, choosing a location, checking availability, exporting, and importing into Cities: Skylines II.

## Export a location

Open `dist/Map Maker.app`. Search for a place or click the world map to select a frame. Search selects the first match and lists alternatives below the search box. The app starts generic for any location.

Choose an output folder and click **Export Maps**. The app downloads missing data and builds the package in the background. Use the progress display to follow the export, then click **Open Output** when it finishes. If a package folder with that name already exists, Map Maker asks before replacing the entire folder. The Cities: Skylines II preset always exports playable and world terrain together. Roads and water guides are optional. A Cities: Skylines II package includes **Water Setup.md** for applying sea level and placing sources in the editor.

Successful downloads are kept locally and reused for the same frame. Save the project to retain its frame and source references for offline export. Automatic coverage is limited to frames within 85° north or south. [Elevation sources and licences](https://registry.opendata.aws/terrain-tiles/) · [OpenFreeMap](https://openfreemap.org/) · [OpenStreetMap attribution](https://www.openstreetmap.org/copyright)

### Advanced options

- Click **Check map availability** to fetch data, see which layers can be selected, and estimate elevation source resolution and fallback coverage for the playable and surrounding world areas. Choose which optional guides to include, use the General terrain preset, or change the CS2 height and water-depth settings.
- Attach higher-resolution data through **Data Sources…**. Use georeferenced, single-band elevation GeoTIFFs in metres on a shared vertical datum. Coverage must include water areas within each square you want to export.
- Attach custom roads, water lines, water polygons or protected shapes as shapefiles. Keep the companion files alongside each shapefile and enter its provider and licence under **Attribution**.

Map Maker automatically requests a finer elevation grid for the playable square wherever the global provider has coverage. It automatically checks Welsh Government LiDAR, USGS 3DEP, Canada’s HRDEM, Norway’s DTM1, the Netherlands’ AHN, New Zealand’s LINZ LiDAR, and Czechia’s DMR 5G where applicable. Wales uses the 1 m source for playable terrain. USGS requests use the playable and world grids. Where a regional survey is unavailable, Map Maker requests finer global tiles for the playable square and keeps the global world grid. Regional survey NoData also falls back to the global data, including offshore. If the fine global tiles are unavailable, the export uses its baseline global terrain. A failed service is tried again on the next export. Automatic downloads use public endpoints without sign-in. For large Dutch AHN selections, Map Maker keeps regional terrain in the playable square and automatically uses global terrain around it when the world square would require more than 32 regional tiles. The export manifest records contributing sources and coverage. The native detail varies by location, so a 3.5 m output grid can still contain elevations derived from a coarser survey. [Welsh LiDAR](https://datamap.gov.wales/maps/lidar-data-download/) · [USGS elevation](https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer) · [Global elevation tiles](https://registry.opendata.aws/terrain-tiles/)

The [bundled elevation catalogue](src/map_maker/elevation_catalogue.json) lists regional surveys, national mapping portals and global datasets. Each entry gives the publisher, official link, survey type, nominal resolution and coverage notes, with vertical datum and licence details where recorded. Entries with an adapter identify the sources used during automatic export. The other entries are references for manual data selection or future downloader integrations. Before enabling a new source, check its footprint, NoData handling and vertical datum against the current fallback. Refresh the bundled LINZ tile footprints with `python tools/cache_linz_index.py` when the provider publishes new tiles.

Catalogue coverage includes worldwide relief from NOAA ETOPO and GEBCO, satellite-based land elevation from Copernicus and other providers, and finer surveys with smaller footprints. Worldwide entries document available data for research and future integrations. The app currently uses Mapzen for automatic global fallback. Check a source’s coverage, terrain type and download access before assuming it can improve an export.

The terrain exporter interpolates where its output is finer than the source and averages where it is coarser. Road and water guides use OpenFreeMap’s OpenStreetMap-derived vector tiles. Add protected barriers manually if using **Deepen mapped water**.

## Import into Cities: Skylines II

Enable **Use game default height scale (4096)** in the CS2 preset when you want maps that import at 4096 without vertical exaggeration. Leave it off for the fitted scale. Use **Height Offset 0 m** and take the recommended scale and shifted datum from the export manifest.

## Deepen mapped water for Cities: Skylines II

Select **Deepen mapped water** in the CS2 preset when water polygons are available in the playable area. Use **Depths…** to set how much to subtract from the existing elevations in rivers and lakes, and tidal water. The defaults subtract 3 m and 8 m respectively, up to the mapped water boundary. Add **Protected shapes** to preserve dams, barriers or other features. A 14 m transition applies at the outer edge of the playable square. A 3 m cut takes a bed at 180 m to 177 m and a bed at −2 m to −5 m.

The app lowers terrain within mapped water polygons and preserves land, polygon holes and any supplied protected shapes. The water PNG remains an independent tracing guide. The playable heightmap and the world map use the same conditioned terrain: the world map centre holds the heightmap samples and the surrounding ring is deepened at world resolution, with a 14 m transition at the seam. The ring's own water is deepened too: world elevations below a sea level estimated from the mapped water, connected to it and outside protected shapes, are cut to tidal depth. The export manifest records the settings. The option starts switched off and its effect on water simulation awaits an editor test.

## Develop and build

Use Python 3.12.

### macOS

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,package,test]'
.venv/bin/python -m map_maker.desktop
sh tools/build_macos.sh
.venv/bin/python -m pytest tests --ignore=tests/test_project.py -q
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/test_project.py -q
```

This is an ad hoc-signed local build. Clean-account distribution checks are pending.

### Windows

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[desktop,package,test]"
.\.venv\Scripts\python -m pytest -q
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_windows.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\package_windows_installer.ps1
```

The Windows build produces a one-dir package at `dist\Map Maker\Map Maker.exe`. The packaging script needs [Inno Setup 6](https://jrsoftware.org/inno-setup/downloads) and wraps that package into a per-user installer at `dist\installer\Map Maker-<version>-Setup.exe`. The installer needs no administrator rights, offers a desktop shortcut, and adds Map Maker to Windows settings with a clean uninstaller. The build is unsigned; SmartScreen may appear when you run the installer or the app. Signing and reputation work are deferred.

## Disclaimer

This is an independent community tool and is not affiliated with or endorsed by Iceflake Studios or Paradox Interactive.

Cities: Skylines II and related names and trademarks belong to their respective owners.
