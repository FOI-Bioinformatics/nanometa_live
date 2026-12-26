"""Command line: ``python -m scripts.video list | check | render``."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from scripts.video import OUT_DIR, STORYBOARD_DIR, WORK_DIR
from scripts.video.storyboard import StoryboardError, load_storyboard


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.video",
        description="Render the advertising and instruction videos.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list the storyboards in videos/storyboards")
    check = sub.add_parser("check", help="validate storyboards without rendering")
    check.add_argument("storyboards", nargs="*", type=Path)
    render = sub.add_parser("render", help="record a storyboard to MP4")
    render.add_argument("storyboard", type=Path)
    render.add_argument("--out", type=Path, default=OUT_DIR)
    render.add_argument("--work", type=Path, default=WORK_DIR)
    render.add_argument("--allow-duration", action="store_true",
                        help="do not fail when the length is outside the target")
    return parser


def _all_storyboards() -> list[Path]:
    return sorted(STORYBOARD_DIR.glob("*.yaml"))


def _list() -> int:
    for path in _all_storyboards():
        story = load_storyboard(path)
        print(f"{story.name:42} {story.kind:12} {story.title}")
    return 0


def _check(paths: Sequence[Path]) -> int:
    status = 0
    for path in paths or _all_storyboards():
        try:
            story = load_storyboard(path)
        except StoryboardError as exc:
            print(f"error: {exc}", file=sys.stderr)
            status = 1
        else:
            print(f"ok: {story.name} ({len(story.scenes)} scenes)")
    return status


def _render(args: argparse.Namespace) -> int:
    from scripts.video.appserver import RenderError
    from scripts.video.export import check_duration, export, require_tools
    from scripts.video.recorder import record

    try:
        story = load_storyboard(args.storyboard)
        require_tools()
        timeline = record(story, args.work)
        paths = export(story, timeline, args.out)
    except (StoryboardError, RenderError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{paths['mp4']}  ({timeline.duration:.0f} s, "
          f"{len(timeline.cues)} captions)")
    problem = check_duration(story.kind, timeline.duration)
    if problem and not args.allow_duration:
        print(f"error: {story.name} {problem}", file=sys.stderr)
        return 1
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "list":
        return _list()
    if args.command == "check":
        return _check(args.storyboards)
    return _render(args)


if __name__ == "__main__":
    sys.exit(main())
