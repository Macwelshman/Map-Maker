import argparse
from pathlib import Path

from .export import export_cardiff
from .hydrology import BedSettings
from .project import load_project_sources


def main():
    parser = argparse.ArgumentParser(description="Export Cardiff's playable heightmap and review images")
    parser.add_argument("--project", type=Path, default=Path("examples/cardiff/project.json"))
    parser.add_argument("--cache", type=Path, default=Path("cache/cardiff"))
    parser.add_argument("--output", type=Path, required=True, help="New package folder")
    parser.add_argument("--layers", choices=("terrain", "roads", "water", "guides", "world", "pair"), default="terrain")
    parser.add_argument("--pixels", type=int, choices=(1024, 2048, 4096, 8192), default=4096)
    parser.add_argument("--review-hillshade", type=Path)
    parser.add_argument("--preset", choices=("general", "cs2"), default="cs2")
    parser.add_argument("--format", choices=("png", "tif"), default="png")
    parser.add_argument("--use-game-height-scale", action="store_true", help="Encode terrain for the CS2 default Height Scale of 4096")
    parser.add_argument("--deepen-water", action="store_true", help="Lower mapped channel beds by their selected offsets")
    parser.add_argument("--inland-depth", type=float, default=3)
    parser.add_argument("--bay-depth", type=float, default=5)
    parser.add_argument("--tidal-depth", type=float, default=8)
    args = parser.parse_args()
    if args.use_game_height_scale and (args.preset != "cs2" or args.layers not in ("terrain", "world", "pair")):
        parser.error("--use-game-height-scale requires a CS2 terrain, world or pair export")
    custom = load_project_sources(args.project)
    bed = None
    if args.deepen_water:
        if args.preset != "cs2" or args.layers not in ("terrain", "world", "pair"):
            parser.error("--deepen-water requires a CS2 terrain, world or pair export")
        try:
            bed = BedSettings(args.inland_depth, args.bay_depth, args.tidal_depth)
        except ValueError as error:
            parser.error(str(error))
    if args.layers in ("pair", "world") or args.preset == "general" or bed or (custom is not None and args.layers == "terrain"):
        from .export import ExportRequest, export_project
        kinds = ("terrain", "world") if args.layers == "pair" else (args.layers,)
        if args.review_hillshade:
            parser.error("Review hillshade applies to guide layers")
        request = ExportRequest(args.cache, args.preset, kinds, args.pixels, args.format, bed, args.use_game_height_scale, custom)
        export_project(args.project, request, args.output)
        print(args.output)
        return
    if args.format != "png" or args.pixels not in (2048, 4096):
        parser.error("Use PNG and 2048 or 4096 pixels for guides, or 4096 for CS2 terrain")
    if args.layers != "terrain":
        from .guides import export_guides
        kinds = ["roads", "water"] if args.layers == "guides" else [args.layers]
        export_guides(args.project, args.cache, args.output, kinds, args.pixels, args.review_hillshade, custom=custom)
        print(args.output)
        return
    if args.pixels != 4096 or args.review_hillshade:
        parser.error("The terrain preset uses 4096 pixels and generates its own hillshade")
    export_cardiff(args.project, args.cache, args.output, use_game_height_scale=args.use_game_height_scale)
    print(args.output / "Cardiff_Heightmap.png")


if __name__ == "__main__":
    main()
