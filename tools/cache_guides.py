"""Extract the Cardiff guide sources from the dated Geofabrik and OS archives."""

from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen
from zipfile import ZipFile

from cache_cardiff import CACHE

SNAPSHOT = "wales-261130-free.shp.zip"
ROOT = "https://download.geofabrik.de/europe/united-kingdom/"


def main():
    target = CACHE / "vectors"
    target.mkdir(parents=True, exist_ok=True)
    osm = CACHE / SNAPSHOT
    if not osm.exists():
        part = osm.with_suffix(".zip.part")
        with urlopen(ROOT + SNAPSHOT) as response, part.open("wb") as f:
            copyfileobj(response, f)
        part.replace(osm)
    required = {osm: ("gis_osm_roads_free_1", "gis_osm_water_a_free_1", "gis_osm_waterways_free_1"),
                CACHE / "vmdvec_st.zip": ("ST_TidalWater",)}
    for path, wanted in required.items():
        found = set()
        with ZipFile(path) as z:
            for name in z.namelist():
                file = Path(name)
                if file.stem in wanted:
                    with z.open(name) as s, (target / file.name).open("wb") as f:
                        copyfileobj(s, f)
                    if file.suffix == ".shp":
                        found.add(file.stem)
        if found != set(wanted):
            raise ValueError(f"Missing layers in {path}: {set(wanted) - found}")


if __name__ == "__main__":
    main()
