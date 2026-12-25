import argparse
from pathlib import Path

from .hydrology import BedSettings
from .project import load_project_sources


def main():
    parser = argparse.ArgumentParser(description="Export terrain, guides and maps for a selected project area")
    parser.add_argument("--project", type=Path, required=True, help="Project file with attached sources")
    parser.add_argument("--output", type=Path, required=True, help="New package folder")
    parser.add_argument("--layers", choices=("terrain", "roads", "water", "guides", "world", "pair"), default="terrain")
    parser.add_argument("--pixels", type=int, choices=(1024, 2048, 4096, 8192), default=4096)
    parser.add_argument("--review-hillshade", type=Path)
    parser.add_argument("--preset", choices=("general", "cs2"), default="cs2")
    parser.add_argument("--format", choices=("png", "tif"), default="png")
    parser.add_argument("--use-game-height-scale", action="store_true", help="Encode terrain for the CS2 default Height Scale of 4096")
    parser.add_argument("--deepen-water", action="store_true", help="Lower mapped channel beds by their selected offsets")
    parser.add_argument("--inland-depth", type=float, default=3)
    parser.add_argument("--tidal-depth", type=float, default=8)
    args = parser.parse_args()
    if args.use_game_height_scale and (args.preset != "cs2" or args.layers not in ("terrain", "world", "pair")):
        parser.error("--use-game-height-scale requires a CS2 terrain, world or pair export")
    custom = load_project_sources(args.project)
    if custom is None:
        parser.error("The project has no attached sources; add elevation data in the app and save it first")
    bed = None
    if args.deepen_water:
        if args.preset != "cs2" or args.layers not in ("terrain", "world", "pair"):
            parser.error("--deepen-water requires a CS2 terrain, world or pair export")
        try:
            bed = BedSettings(args.inland_depth, args.tidal_depth)
        except ValueError as error:
            parser.error(str(error))
    if args.layers in ("terrain", "world", "pair") or args.preset == "general" or bed:
        from .presets import ExportRequest, export_project
        kinds = ("terrain", "world") if args.layers == "pair" else (args.layers,)
        if args.review_hillshade:
            parser.error("Review hillshade applies to guide layers")
        request = ExportRequest(args.preset, kinds, args.pixels, args.format, bed, args.use_game_height_scale, custom)
        export_project(args.project, request, args.output)
        print(args.output)
        return
    if args.format != "png" or args.pixels not in (2048, 4096):
        parser.error("Use PNG and 2048 or 4096 pixels for guide layers")
    from .guides import export_guides
    kinds = ["roads", "water"] if args.layers == "guides" else [args.layers]
    export_guides(args.project, args.output, kinds, args.pixels, args.review_hillshade, custom=custom)
    print(args.output)


if __name__ == "__main__":
    main()
