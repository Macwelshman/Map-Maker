# Map Maker user guide

Map Maker exports terrain and tracing guides for Cities: Skylines II. It opens a searchable world map, downloads the elevation and map data you select, and builds a map package you can import into the game editor. This guide covers installing the app, choosing a location, checking what data is available, exporting, and importing into Cities: Skylines II.

## Contents

- [Installing and launching](#installing-and-launching)
- [Choosing a location](#choosing-a-location)
- [Checking map availability](#checking-map-availability)
- [Presets and export options](#presets-and-export-options)
- [Attaching your own data sources](#attaching-your-own-data-sources)
- [Exporting a map package](#exporting-a-map-package)
- [What is in the package](#what-is-in-the-package)
- [Importing into Cities: Skylines II](#importing-into-cities-skylines-ii)
- [Projects, cache and offline work](#projects-cache-and-offline-work)
- [Troubleshooting](#troubleshooting)

## Installing and launching

### Windows

1. Run `Map Maker-<version>-Setup.exe` (for example `Map Maker-0.1.0-Setup.exe`).
2. The installer installs for your account only and does not ask for administrator rights.
3. Keep the **Create a desktop icon** option ticked if you want a desktop shortcut, then finish the wizard.
4. Launch **Map Maker** from the desktop, the Start menu, or the install folder.

The app is unsigned, so Windows SmartScreen may appear the first time you run the installer or the app. Choose **More info** → **Run anyway** if you trust the download. To remove the app later, use its uninstaller from Windows settings (**Apps** → **Installed apps** → Map Maker) or the uninstall shortcut in the Start menu.

A portable copy also works without installing: run `Map Maker.exe` from the `Map Maker` build folder (keep the `_internal` folder next to it).

### macOS

Open `Map Maker.app` from the build folder. It is an ad hoc-signed local build, so macOS may ask you to confirm the first time you open it.

## Choosing a location

The map on the left shows the world. Two frames mark your selection:

- **Green · Playable 14.336 km** — the square that becomes the playable heightmap.
- **Gold · World 57.344 km** — the larger surrounding world area.

You can pick a location in three ways:

- **Search.** Type a town, city or landmark into the search box and press Enter or click **Search**. Map Maker lists up to six matches; it selects the first one and you can switch to any other match from the results list. Search needs an internet connection.
- **Click the map.** Click anywhere to centre the selection there. Drag to pan, and use the **−** / **+** buttons to zoom.
- **Coordinates.** Open **Advanced Options** and type an easting and northing in the map's own projection (shown under the fields).

The panel header shows the selected place or coordinates. If some map tiles fail to load, you see *Some map tiles are unavailable. You can still select a location with Search.*

## Checking map availability

Open **Advanced Options** and click **Check map availability**. Map Maker fetches data for the selected frame and then:

- Updates the layer checkboxes. **Roads guide** and **Water guide** are ticked by default; if data is missing for the frame, a checkbox is renamed *(unavailable)* and disabled.
- Shows an estimate of the elevation resolution and fallback coverage for the playable and surrounding world areas, for example *Playable: 100% Finer global tiles (5.95 m grid; native detail varies)*.
- Reports problems in the status area, such as *No data found for this frame.*

The Cities: Skylines II preset always exports **Playable terrain** and **World terrain** together; the two terrain layers are not optional. The **General terrain** preset exports a single terrain layer with its own resolution and format settings.

If you move the selection after checking, the status warns *Data saved for the previous frame. Select that frame and click Export Maps to use it.* — check the new frame first, or let the export check during export.

## Presets and export options

Choose a preset in **Advanced Options**:

### Cities: Skylines II

- Always exports playable and world terrain as 4096 px 16-bit PNGs.
- **Roads guide** and **Water guide** are optional tracing layers.
- **Use game default height scale (4096)** encodes terrain for the editor's default Height Scale. Leave it unticked for finer vertical precision (the fitted scale).
- **Deepen mapped water** subtracts depth from existing elevations inside mapped water. **Depths…** sets how much: by default 3 m for inland channels and 8 m for tidal water (0–100 m each). Deepening needs water polygons in the map area; add them under **Data Sources…** if none are found. Add **Protected shapes** to preserve dams, barriers or other features from the cut. A 14 m transition applies at the outer edge of the playable square. The world map's own water below an estimated sea level is deepened to tidal depth as well, so the sea and lakes around the playable area match the conditioned terrain.

### General terrain

- **Resolution**: 1024, 2048, 4096 or 8192 pixels (default 4096).
- **Format**: 16-bit PNG or 16-bit GeoTIFF.

## Attaching your own data sources

Click **Data Sources…** in **Advanced Options** to attach higher-resolution or custom data for the current frame:

- **Elevation**: georeferenced, single-band GeoTIFFs in metres on a shared vertical datum. Coverage must include water areas within each square you want to export. Sea-bed (bathymetry) data such as GEBCO or EMODnet can be attached here too; it merges into the playable and world grids, so offshore depths guide the export.
- **Guides and shapes**: shapefiles for custom roads, water lines, water polygons or protected shapes. Keep a shapefile's companion files alongside it.
- Enter each file's provider and licence under **Attribution**.

Attached files are counted in the sidebar (*N source files attached*). Map Maker also checks regional surveys automatically — Welsh Government LiDAR, USGS 3DEP, Canada's HRDEM, Norway's DTM1, the Netherlands' AHN, New Zealand's LINZ LiDAR and Czechia's DMR 5G where applicable — and falls back to finer global tiles or the baseline global terrain when a regional source does not cover the frame. The export manifest records which sources contributed.

## Exporting a map package

1. Set the **Package name** (Map Maker suggests *"<Place> Maps"*).
2. Set **Save to** with **Choose…**. This is the folder the package folder is created inside.
3. Click **Export Maps**.

What happens next:

- Missing data is downloaded first (*Downloading missing map data…*). Successful downloads are cached and reused for the same frame.
- The progress bar runs while layers are built. **Cancel** stops the work — during downloads it cancels the download, and during export it finishes the current layer first.
- If a folder with the package name already exists, Map Maker asks **Replace existing export?** and replaces the *entire* folder and all its contents. **Cancel** is the default choice.
- On success the status reports the export name, how much of the playable terrain uses the finer elevation grid, and — for the CS2 preset — the Height Scale, offset and the elevation that corresponds to game zero. Unavailable guides are omitted and reported.

Click **Open Output** to open the finished package folder.

## What is in the package

| File | Contents |
| --- | --- |
| `Heightmap.png` | 16-bit playable heightmap for the CS2 editor. |
| `Worldmap.png` | 16-bit surrounding world map. |
| `Roads.png` | Roads tracing guide (when requested). |
| `Water.png` | Water tracing guide (when requested). |
| `Water Setup.md` | Steps for applying sea level and placing water sources in the editor (CS2 packages). |
| `guides-manifest.json` | Scale, offset and provenance of the guide images. |
| `terrain-manifest.json` | Terrain scale, datum, contributing sources and coverage. |
| `project.json` | A copy of the project settings used for the export. |

## Importing into Cities: Skylines II

- Import the heightmap with **Height Offset 0 m**.
- Take the recommended Height Scale and the datum shift from `terrain-manifest.json`. With **Use game default height scale (4096)** ticked, maps import at 4096 without vertical exaggeration.
- Follow `Water Setup.md` to apply sea level and place water sources in the editor.

The playable heightmap and the world map use the same conditioned terrain, so water deepening (if enabled) is consistent between them. The world map's surrounding ring is deepened at world resolution, and the cut fades over a 14 m transition at the playable insert's seam. The ring's own water below an estimated sea level - connected to the mapped water and outside protected shapes - is deepened to tidal depth too.

## Projects, cache and offline work

- **New Project**, **Open Project** and **Save Project** (also in the File menu; **Ctrl+S** saves) store the selected frame and its source references in a `.mapmaker` file. Saving lets you export the same frame again later, including offline, as long as the data is cached.
- Downloaded tiles are cached on disk and reused for the same frame. Set the `MAP_MAKER_DATA_DIR` environment variable to store the cache somewhere else.
- Automatic coverage is limited to frames within 85° north or south.
- A failed download service is tried again on the next export.

## Troubleshooting

- **SmartScreen blocks the app.** The build is unsigned. Choose **More info** → **Run anyway** if you trust the source.
- **"No data found for this frame."** The selected frame has no coverage from the configured providers. Try a nearby frame, or attach your own elevation data under **Data Sources…**.
- **A guide shows as *(unavailable)*.** No roads/water data was found for the checked frame. The guide is skipped during export and reported as *Unavailable guides omitted*.
- **Search or map tiles do not load.** Search and the first download need internet access. Cached frames still work offline; open a saved project to reuse them.
- **"Required terrain unavailable: …"** The CS2 preset needs playable and world terrain for the frame. Check map availability again, move the frame, or attach elevation data.
- **Water deepening says it needs polygons.** Add water polygons for the playable area under **Data Sources…**, or turn the option off.
- **A regional survey was unavailable.** Map Maker falls back to finer global tiles or the baseline global terrain; the export manifest records what was actually used.

## Credits and licences

Map data comes from public sources: [global elevation tiles](https://registry.opendata.aws/terrain-tiles/), [OpenFreeMap](https://openfreemap.org/) and [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Regional surveys keep their own licences; check the [bundled elevation catalogue](../src/map_maker/elevation_catalogue.json) and each provider's terms before redistribution.

## Disclaimer

This is an independent community tool and is not affiliated with or endorsed by Iceflake Studios or Paradox Interactive.

Cities: Skylines II and related names and trademarks belong to their respective owners.
