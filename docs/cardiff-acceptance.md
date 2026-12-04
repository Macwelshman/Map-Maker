# Cardiff frame review

The current frame centres the playable square on **E 315,550, N 177,700**. Moving it 800 m south from the previous preview brings more of the Severn Estuary into the playable area. The dashed outline shows the previous frame.

![Annotated comparison of the two playable frames](cardiff-frame.png)

## Coverage

| Mapped feature | Previous frame | Current frame |
|---|---|---|
| J33 western exit, E 308,701 | 319 m inside | 319 m inside |
| J30 eastern exit, E 322,393 | 325 m inside | 325 m inside |
| J32 and the M4 between the outer exits | 1,899 m northern clearance | Through route reaches both map edges, with about 1,099 m north of the highest-northing M4 vertex between exits |
| St Mellons, E 323,086 | 368 m outside | 368 m outside. The connecting A48 dual carriageway crosses the eastern edge |
| Cardiff Castle, Clarence Road crossing of the Taff, Penarth Road crossing of the Ely | Inside | Inside |
| Bay Barrage road, southern end near N 172,466 | 1,134 m inside | 1,934 m inside |

J30, J32 and J33 are the mapped interchanges on this stretch. The preview marks the exit nodes on both carriageways. The span from the western J33 exit to St Mellons is about 14,385 m, 49 m wider than the entire square before allowing any approach margin. Both illustrated frames use the same east and west edges.

## Current grid record

Both grids use EPSG:27700, grid north up, and 4096 rows by 4096 columns. Bounds are outer pixel edges. Transforms use GDAL order.

| Grid | West | South | East | North | Transform |
|---|---:|---:|---:|---:|---|
| Playable | 308382 | 170532 | 322718 | 184868 | (308382, 3.5, 0, 184868, 0, −3.5) |
| World | 286878 | 149028 | 344222 | 206372 | (286878, 14, 0, 206372, 0, −14) |

The playable extent spans world pixel boundaries 1536 through 2560 on both axes. Run `python -m pytest tests/test_frame.py` from the project root to check registration, orientation and schema handling.

## Sources and status

Roads, rivers, landmark footprints and junction nodes use [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright). The Overpass snapshot was dated 1 December 2026 at 12:01:23 UTC. The A48 approach was checked against the OSM map API on the same date. Coordinates were projected with PROJ using the installed British National Grid transformation grid. Distances are rounded to the nearest metre for choosing the frame.

The preview uses [Esri World Imagery](https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer) as its backdrop. The selected project frame passed Stage 1 on 1 December 2026. A check against the projected road geometry found M4 crossings at both the western and eastern boundaries and an A48 crossing at the eastern boundary. The mapped junction nodes at J30, J32 and J33 and the marked city and Bay landmarks fit within the playable grid. Seven frame tests passed, including a regression check against the selected project bounds.

Stage 2 can use the saved frame for the playable heightmap. The terrain results follow below. Overlay exports and in-game acceptance remain pending.

## Stage 2 playable terrain

The [playable heightmap](../outputs/Cardiff-Stage-2/Cardiff_Heightmap.png), [hillshade](../outputs/Cardiff-Stage-2/Cardiff_Hillshade.png), [source coverage](../outputs/Cardiff-Stage-2/Cardiff_Coverage.png) and [manifest](../outputs/Cardiff-Stage-2/manifest.json) are available locally. The PNG passed the format and precision checks. Confirmation of the Welsh survey's vertical datum is outstanding.

The source window contains 14,336 × 14,336 native 1 m Float32 cells, with −9999 as NoData. The program averages valid measurements into each 3.5 m playable pixel. Of 16,777,216 output pixels, 15,924,747 have observations. Of the remainder, 839,652 fall in mapped tidal water and 12,817 on the foreshore. Zero unexplained land pixels needed a fallback. Classification uses the OS polygon at the output pixel centre. Coverage is green for observations, blue for tidal fill and amber for foreshore fill. [Welsh Government LiDAR](https://datamap.gov.wales/maps/lidar-data-download/) · [OS VectorMap District](https://www.ordnancesurvey.co.uk/products/os-vectormap-district)

The estimated bed is flat at −5.35 m in the source height system, close to the median of the measured pixels adjoining the gap. The largest adjacent measured-to-placeholder difference is about 0.44 m. Observed terrain ranges from −5.654 m to 306.761 m. The encoder uses a minimum of −16 m and a span of 512 m. Readback confirmed one 4096 × 4096 UInt16 grayscale band and a maximum decoding error of 0.00391 m. The hillshade retains relief in the northern hills, river corridors and Bay. Visual review found no systematic tile grid. The 99th-percentile step across kilometre boundaries was 2.08 m north–south and 1.41 m east–west, versus 1.62 m and 1.61 m elsewhere.

The national GeoTIFF and the sampled original Cardiff tile ST1774 both identify the horizontal CRS alone. Their band metadata omits the vertical reference. The source-relative export preserves signed heights. Confirmation of the survey datum is needed before combining these heights with another elevation dataset or assigning an absolute sea level. Game import checks belong to Stage 5.

### Reproduce from the project root

Use Python 3.12 with the dependencies pinned in the project configuration. The cache step reads the Cardiff window from the national raster and uses the checksum-verified OS ST archive. The export command takes a new output folder.

```sh
python -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python tools/cache_cardiff.py
.venv/bin/python -m map_maker.cli --output outputs/Cardiff-rebuild
.venv/bin/python -m pytest
```

## Stage 3 road and water guides

The [combined review](../outputs/Cardiff-Guides/Cardiff_Review.png) shows the M4, Cardiff street network, Bay, Taff and Ely against the playable hillshade. The independent 4096 × 4096 RGBA guides share the playable terrain bounds. Separate roads-only and water-only CLI runs at 2048 pixels produced the same bounds and loaded only their requested feature types. The guide draws channel centrelines for tracing and uses polygons for the separate water mask. At the six M4 exit nodes, the guide projection differed from the Stage 1 projection by at most 0.74 m. [OSM extract dated 30 November 2026](https://download.geofabrik.de/europe/united-kingdom/wales-261130-free.shp.zip)

## Stage 4 world terrain

The matched playable and world PNGs use a common 1,024 m span and −16 m offset. Before encoding, the world centre is the 4 × 4 mean of the playable terrain. Readback found less than 1.5 cm difference between each world-centre sample and the corresponding mean of decoded playable samples. The synthetic boundary-crossing slope test passed. World coverage uses the Welsh LiDAR overview, OS Terrain 50 on land outside LiDAR coverage, and an estimated −5.35 m bed in missing tidal and open-ocean areas. The coverage check found zero unclassified land gaps.

In the [world hillshade](../outputs/Cardiff-Game-Test/Cardiff_World_Hillshade.png), the playable square shows no continuous boundary line at the review scale. Median differences from the local neighbouring slopes ranged from −0.10 m to +0.04 m across the four edges. Local departures reach 6.61 m at the north edge and 6.02 m west, so those edges need particular attention during live import.

The Welsh source file omits a vertical CRS. Natural Resources Wales combined the same national Welsh LiDAR series with OS Terrain 50 and used the result as an Ordnance Datum Newlyn surface. On 1.34 million gently sloping comparison pixels in the Cardiff world frame, Welsh LiDAR heights were a median 0.20 m lower than OS Terrain 50. The world export uses ODN as a working interpretation, without applying a correction. [NRW coastal squeeze study, appendix C](https://cdn.naturalresources.wales/e3cee2t3/r4537_vol1_coastal-squeeze-methodology_final.pdf#page=87)

The general terrain preset also writes georeferenced UInt16 TIFF with scale and offset stored on the band. A 1024-pixel export passed readback for bounds, CRS, band type and elevation encoding. The full suite passed 17 tests.

## Stage 5 game acceptance

See the [CS2 height scale and sea level guide](cs2-heightmap-import.md) for the paired export’s numerical settings and two reference points for checking the import.

Pending a live run on the Windows gaming PC. The [editor test instructions](../outputs/Cardiff-Game-Test/Import-Test.md) accompany the two terrain rasters and two guide images in the Cardiff game-test package. Record the game and mod versions, importer settings, observed landmark alignment and edge inspection here after import.

## Stage 6 relative channel lowering

The optional CS2 export subtracts the chosen amount from the existing elevation at each mapped water pixel. The default cuts are 3 m for rivers and lakes, 5 m for Cardiff Bay, and 8 m for tidal water, with the full cut extending to mapped water boundaries. The outer 14 m of the playable square transitions to the surrounding world terrain. A 25 m buffer around the mapped Cardiff Bay Barrage road protects the barrier. The centre of the world raster uses the same conditioned terrain as the playable raster. The manifest identifies this as an estimated bed and records the selected settings.

The [relative-depth test pair](../outputs/Cardiff-Water-Depth-Test) can be compared against the [baseline pair](../outputs/Cardiff-Game-Test). Outside the playable-edge transition, the export retains the existing gradients and lowers the bed by the requested amount. The simulation comparison for leakage, overtopping and dry reaches still needs a live editor run.


## Detailed survey export for the user-selected Cardiff frame

The automatic export uses Welsh Government 1 m bare-earth LiDAR where measured elevations are available for the selected frame centred at E 320951.18 m, N 173082.88 m. LiDAR contributes 52.6% of the playable grid and 49.7% of the world grid before the playable-centre replacement. The Mapzen global terrain supplies areas beyond survey coverage, including offshore gaps. The median Welsh-minus-global height difference in the overlap was −0.96 m on the playable grid. A two-pixel transition is applied at the survey’s coverage edge. [Welsh Government LiDAR](https://datamap.gov.wales/maps/lidar-data-download/)

The source-detail comparison uses the same frame, lighting and physical height scale. Decoded elevations from the 1024 and 4096 encodings of the same LiDAR pair differ by at most 0.032 m. The supplied package uses Height Scale 1024 and Offset 0 m, with source zero at game elevation +32 m. The local datum is an interpretation from the input datasets and the shoreline still needs to be checked in the game editor.

## Generic start verification (4 December 2026)

The app now starts generic for any location: no Cardiff project or cache is loaded until **Advanced Options → Cardiff Sample** is chosen, the default source cache is `cache`, and the sidebar and cache button carry no Cardiff wording. The CS2 Water Depths dialog shows the Cardiff Bay field only for the Cardiff sample; generic locations see inland and tidal settings only. Automatic water deepening without attached sources raises the generic message "Attach water polygons through Data Sources… to deepen water for this location." (pinned by `test_automatic_bed_rejects_generic_cache_with_clear_message`).

The rebuilt ad-hoc-signed arm64 bundle was verified with a live Lisbon (EPSG:32629) run: availability check downloaded terrain and guides, water deepening stayed correctly gated before data was attached, and the exported `Lisbon Maps` package contained terrain, world, roads and water guides with no Cardiff text in the manifest or `Water Setup.md` (pinned by `test_cs2_water_setup_keeps_cardiff_advice_out_of_generic_exports`). The packaged Cardiff smoke export also still passes with the sample loaded through its explicit path.
