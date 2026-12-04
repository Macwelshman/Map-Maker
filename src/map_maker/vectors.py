"""Clipped British National Grid features for the Cardiff tracing guides."""

from dataclasses import dataclass, field
from pathlib import Path

import shapefile
from rasterio.crs import CRS
from rasterio.warp import transform_bounds, transform_geom
from shapely import make_valid
from shapely.geometry import box, shape

from .frame import MapFrame


@dataclass
class VectorLayers:
    roads: list = field(default_factory=list)
    water_lines: list = field(default_factory=list)
    water_polygons: list = field(default_factory=list)


def load_layers(sources: dict, frame: MapFrame, kinds=("roads", "water")) -> VectorLayers:
    """Sources map layer names to local shapefiles. Read only requested layers."""
    grid = frame.grid("playable")
    extent = box(*grid.bounds)
    layers = VectorLayers()
    wanted = []
    if "roads" in kinds:
        wanted.append(("roads", layers.roads))
    if "water" in kinds:
        wanted.append(("water_lines", layers.water_lines))
    if "water" in kinds or "water_bed" in kinds:
        wanted.extend([("water_polygons", layers.water_polygons), ("tidal", layers.water_polygons)])
    if "protection" in kinds:
        wanted.append(("protection", layers.roads))
    if "barriers" in kinds:
        wanted.append(("barriers", layers.roads))
    for name, target in wanted:
        if name not in sources:
            continue
        path = Path(sources[name])
        source_crs = CRS.from_wkt(path.with_suffix(".prj").read_text())
        bbox = transform_bounds(grid.crs, source_crs, *grid.bounds)
        with shapefile.Reader(path) as source:
            records = source.iterShapeRecords(bbox=bbox)
            for record in records:
                fields = record.record.as_dict()
                if name == "protection" and fields.get("name") != "Cardiff Bay Barrage":
                    continue
                geometry = record.shape.__geo_interface__
                if source_crs != grid.crs:
                    geometry = transform_geom(source_crs, grid.crs, geometry)
                geom = shape(geometry)
                if not geom.is_valid:
                    geom = make_valid(geom)
                if geom.intersects(extent):
                    clipped = geom.intersection(extent)
                    if clipped.is_empty or clipped.length == 0:
                        continue
                    if name in ("water_polygons", "tidal") and clipped.area == 0:
                        continue
                    if name in ("roads", "water_lines") and clipped.area > 0:
                        continue
                    category = "tidal" if name == "tidal" else fields.get("fclass") or name
                    if name == "water_polygons" and fields.get("name") == "Cardiff Bay":
                        category = "bay"
                    target.append((category, clipped))
    return layers
