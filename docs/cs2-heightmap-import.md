# Cities: Skylines II height scale and sea level

Use the **Height Scale** written in the export manifest. For the Cardiff pair exported with **Use game default height scale (4096)**, leave the editor at **4096**. The original Cardiff pair uses **1024** and the original standalone Stage 2 heightmap uses **512**. Use **Height Offset 0 m**. The supplied Cardiff pairs encode a source minimum of −16 m, so source datum zero appears at **+16 m in the game**. Set water elevation separately after importing both terrain files.

## Why the import setting must match the export

The 4096 × 4096 PNG size is the raster resolution. In the CS2 import convention reported by exporter authors, **Height Scale** is the elevation span represented by the full 16-bit range. At the supported zero offset, black is assigned game elevation 0 m. The official editor diary documents the file format and shared playable/world layout. The scale and offset convention comes from exporter authors’ published workflows and still needs a live Cardiff test on the installed game build. [Official editor diary](https://colossalorder.fi/news/development-diary-map-editor/) · [CSII Map Data Grabber scale and offset example](https://github.com/GoOcto/CSII_map_data_grabber#elevation--vertical-scaling)

For a sample value `p` between 0 and 65535, use this working model:

```text
game elevation ≈ editor height scale × p / 65535
Map Maker source elevation = manifest minimum + manifest span × p / 65535
```

The amount of relief is multiplied by `editor height scale ÷ manifest span`. At the matching scale, game elevation equals source elevation minus the encoding minimum. At 4096 the original 1024 m Cardiff pair has **4×** its intended vertical relief. The optional 4096 m pair matches the game’s default. The original 512 m Stage 2 export would have **8×** its intended relief at that same setting. A standalone or re-exported file may use a different span, so check the manifest that came with it.

## Pick the coastal water elevation

Natural Resources Wales gives Cardiff mean sea level as **6.58 m above local Chart Datum** and Cardiff Chart Datum as **6.30 m below Ordnance Datum Newlyn (ODN)**. That makes **+0.28 m ODN** a defensible fixed mean-tide target outside the Barrage. The same tables give approximate mean spring levels of **−5.10 m ODN at low water** and **+6.00 m ODN at high water**. A fixed game water level represents one state of that range. The Welsh LiDAR’s ODN reference is a working interpretation, so compare the resulting shoreline against the tracing guide before fine-tuning. [Natural Resources Wales, table D1](https://cdn.naturalresources.wales/e3cee2t3/r4537_vol1_coastal-squeeze-methodology_final.pdf#page=102) · [Table D5](https://cdn.naturalresources.wales/e3cee2t3/r4537_vol1_coastal-squeeze-methodology_final.pdf#page=116)

Inside the Barrage, Cardiff Bay is a separate freshwater body. The operating target is roughly **+4.0 to +4.5 m ODN**. Start at the midpoint **+4.25 m ODN** for a fixed-level simulation. That is **3.97 m above the mean-tide estuary setting**. Keep the Barrage as the hydraulic divide. [Cardiff Harbour Authority](https://www.cardiffharbour.com/navigating-cardiff-bay/) · [Cardiff Bay Barrage Act, section 9](https://www.legislation.gov.uk/ukpga/1993/42/section/9)

### Cardiff values to enter or compare

Both Cardiff pairs use a −16 m source minimum and import with a 0 m editor offset. With the matching scale selected, the same water elevations apply to either pair.

| Setting | Cardiff editor value |
|---|---:|
| Height Scale for both PNGs | 4096 for the opt-in pair, 1024 for the original pair |
| Height Offset | 0 m |
| Estuary Sea Level in absolute game coordinates | +16.28 m |
| Cardiff Bay target in absolute game coordinates | +20.25 m |
| Cardiff Bay target if the control reads height above game sea level | +3.97 m |

Game water elevation must follow the same coordinate transform as the shoreline. For example, if the offset is 0 and the scale matches the export, source datum zero appears at game elevation +16 m. If the original 1024 m pair is imported at 4096 and offset 0, the same contour appears at +64 m, while Cardiff mean tide would appear at +65.12 m. Moving the water level to match that contour at 4096 would still leave the hills and slopes exaggerated. The formula predicts how the waterline’s corresponding terrain elevation moves. How the editor initially populates its Sea Level field on import remains unverified.

## Import and check in the editor

1. Open a scratch map. Use Terrain to import the matching playable and world PNGs and apply their common scale and offset. Check terrain before configuring water.
2. Compare two identifiable terrain locations with the road guide. For the original baseline pair, the pixel near **Cardiff Castle** at E 318004, N 176510 decodes to **8.75 m** source elevation, or **24.75 m** in the editor. The pixel by the **western J30 exit** at E 321147, N 183340 decodes to **65.91 m** source elevation, or **81.91 m** in the editor. The difference is **57.16 m** at true scale and about **228.63 m** if that 1024 m pair is imported at 4096. Use the ground under the marker for this check. Road decks and in-game sampling can differ from the source raster.
3. Set **Sea Level** in the Water panel, then use **Apply Sea Level** or the water reset control if your build exposes them. Check the outside shoreline and the backdrop water against the terrain. The newer water simulation has its own Water panel and uses separate controls for water sources. [Water-panel demonstration](https://www.youtube.com/watch?v=aTJtXd-goRU&t=249s) · [Apply Sea Level demonstration](https://www.youtube.com/watch?v=aTJtXd-goRU&t=798s) · [Colossal Order on the water simulation update](https://colossalorder.fi/news/word-from-co/)
4. Use a **Constant Level** source on the Bay side where needed. Start with the baseline pair and let the simulation settle. Test the deepened pair with the same import and water settings to see whether the revised channels reduce leakage or create new flow problems. Check the Barrage, nearby low ground and all four terrain edges before saving. [Official editor water-source guide](https://colossalorder.fi/news/development-diary-map-editor/)

To export for the default from Map Maker, select **Cities: Skylines II**, choose the terrain layers, and enable **Use game default height scale (4096)**. The option uses a single 4096 m span for the pair. One 16-bit sample step is about 6.25 cm, with a rounding error of at most 3.13 cm per pixel. Leave the option unchecked for a span fitted to the terrain and finer vertical precision. Check the package manifest before importing either version.

The PC’s shared log reports CS2 build **1.7.0f1**. The numerical settings above were checked against the exported pixels and manifests. The editor rejected a signed offset in the user’s test. A live import at offset zero is still needed to confirm the terrain and water readouts.
