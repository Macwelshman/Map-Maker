"""Refresh the bundled LINZ tile footprints from the official static STAC collection."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen


def read_json(url):
    with urlopen(url, timeout=20) as response:
        return json.load(response)


def main():
    package = Path(__file__).resolve().parents[1] / "src" / "map_maker"
    providers = json.loads((package / "elevation_catalogue.json").read_text(encoding="utf-8"))["sources"]
    endpoint = providers["linz-lidar"]["endpoint"]

    def tile(link):
        url = urljoin(endpoint, link["href"])
        item = read_json(url)
        return item["id"], [item["bbox"], item["assets"]["visual"]["href"]]

    links = [link for link in read_json(endpoint)["links"] if link["rel"] == "item"]
    if not links:
        raise ValueError("The LINZ catalogue contains no items")
    with ThreadPoolExecutor(max_workers=8) as executor:
        tiles = dict(executor.map(tile, links))
    entries = ",\n".join(f"    {json.dumps(key)}: {json.dumps(value)}" for key, value in sorted(tiles.items()))
    index_path = package / providers["linz-lidar"]["index"]
    index_path.write_text(f'{{\n  "collection": {json.dumps(endpoint)},\n  "tiles": {{\n{entries}\n  }}\n}}\n',
                          encoding="utf-8")
    print(f"Indexed {len(tiles)} LINZ tiles")


if __name__ == "__main__":
    main()
