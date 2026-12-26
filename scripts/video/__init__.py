"""Scripted advertising and instruction videos.

``python -m scripts.video render videos/storyboards/<name>.yaml`` records the
real application against staged results and writes an MP4, a captions file
and a poster frame. See ``videos/README.md``.

Three rules every part of this package keeps (design:
``docs/superpowers/specs/2026-12-26-video-production-design.md``):

* nothing the application draws is hidden, restyled or rewritten;
* staged data is labelled "Simulated data" for as long as it is on screen;
* no scene shows a run starting or running that is not running.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
STORYBOARD_DIR = REPO_ROOT / "videos" / "storyboards"
OUT_DIR = REPO_ROOT / "videos" / "out"
WORK_DIR = Path("/tmp/nanometa-demo")

#: Staged datasets a storyboard may name. ``datasets.RECIPES`` holds the
#: recipes themselves; the names live here so loading a storyboard does not
#: import the application.
RECIPE_NAMES = (
    "detection_run",
    "all_clear",
    "too_shallow",
    "negative_control",
    "confirmation",
    "before_first_run",
)
