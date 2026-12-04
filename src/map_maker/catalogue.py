"""Read the bundled elevation datasets and provider configuration."""

import json
from functools import cache
from importlib.resources import files


@cache
def elevation_sources():
    resource = files("map_maker").joinpath("elevation_catalogue.json")
    return json.loads(resource.read_text(encoding="utf-8"))["sources"]
