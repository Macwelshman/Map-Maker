"""Concentric CS2 map grids in projected metres."""

from dataclasses import asdict, dataclass
from math import isfinite


@dataclass(frozen=True)
class GridSpec:
    crs: str
    bounds: tuple[float, float, float, float]  # west, south, east, north
    shape: tuple[int, int]  # rows, columns
    transform: tuple[float, float, float, float, float, float]  # GDAL order

    def corner(self, col: int, row: int) -> tuple[float, float]:
        """Coordinates of a pixel boundary, starting at the northwest corner."""
        west, dx, _, north, _, dy = self.transform
        return west + col * dx, north + row * dy


@dataclass(frozen=True)
class MapFrame:
    crs: str
    centre_easting: float
    centre_northing: float

    def __post_init__(self):
        crs = self.crs
        if crs != "EPSG:27700":
            if (not isinstance(crs, str) or len(crs) != 10 or crs[:8] not in ("EPSG:326", "EPSG:327")
                    or not crs[-2:].isascii() or not crs[-2:].isdecimal() or not 1 <= int(crs[-2:]) <= 61):
                raise ValueError("Expected British National Grid, WGS 84 UTM or WGS 84 UPS")
        for value in (self.centre_easting, self.centre_northing):
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError("Frame centre must contain finite metre coordinates")

    def grid(self, kind: str, pixels: int = 4096) -> GridSpec:
        widths = {"playable": 14336, "world": 57344}
        if kind not in widths or type(pixels) is not int or pixels <= 0:
            raise ValueError("Expected a playable or world grid and a positive integer pixel count")
        width = widths[kind]
        half = width / 2
        x, y = self.centre_easting, self.centre_northing
        bounds = x - half, y - half, x + half, y + half
        step = width / pixels
        return GridSpec(self.crs, bounds, (pixels, pixels), (bounds[0], step, 0, bounds[3], 0, -step))

    def to_project(self) -> dict:
        return {"version": 1, "frame": asdict(self)}

    @classmethod
    def from_project(cls, data: dict) -> "MapFrame":
        if data.get("version") != 1:
            raise ValueError("Unsupported project version")
        return cls(**data["frame"])
