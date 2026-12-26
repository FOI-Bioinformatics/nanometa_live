"""Load and validate a video storyboard.

A storyboard is a YAML file: a title, a kind, the staged datasets it needs
and a list of scenes. It is edited by people who never run the renderer, so
every mistake is reported here, by scene number, before a browser opens.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from scripts.video import RECIPE_NAMES, REPO_ROOT

#: Target length in seconds for each kind of video. The instruction floor
#: is what the shortest complete one needs (installing: three commands and
#: a check, 87 s); a video is not padded to reach a round number.
KINDS = {"advert": (60, 90), "instruction": (80, 190)}

STEP_KEYS = {
    "tab", "click", "hover", "type", "upload", "press", "scroll", "zoom",
    "wait", "wait_for", "advance", "caption", "goto", "select", "after_poll",
}
TERMINAL_STEP_KEYS = {"run", "show", "note", "wait", "caption"}

#: Steps whose value names something on the page.
_TARGET_STEPS = {"click", "hover", "scroll", "zoom", "wait_for"}

#: A caption needs this long before reading starts, plus time per character.
CAPTION_LEAD_SECONDS = 1.5
CAPTION_SECONDS_PER_CHAR = 0.06


#: Seconds the recorder spends on a step besides any wait: the pause it
#: leaves after a click, the length of a zoom. Kept in step with recorder.py.
STEP_SECONDS = {"tab": 0.9, "zoom": 0.9, "scroll": 0.9, "click": 0.5,
                "select": 1.1, "upload": 0.8, "type": 0.5, "press": 0.4,
                "hover": 0.25}


#: The recorder types at this pace (recorder.py, keyboard delay).
TYPING_SECONDS_PER_CHAR = 0.045
TERMINAL_SECONDS_PER_CHAR = 0.032


def step_seconds(step: dict) -> float:
    (key, value), = step.items()
    if key == "wait":
        return float(value)
    if key == "type" and isinstance(value, dict):
        return STEP_SECONDS["type"] + TYPING_SECONDS_PER_CHAR * len(str(value.get("text", "")))
    if key in ("run", "show"):          # a command typed into the terminal
        return 0.35 + TERMINAL_SECONDS_PER_CHAR * len(str(value))
    return STEP_SECONDS.get(key, 0.0)


#: Where the built-in watchlists live; a storyboard names them by file stem.
WATCHLIST_DIR = REPO_ROOT / "nanometa_live" / "core" / "config" / "data" / "watchlists"
#: A dataset name becomes a folder that is wiped before each render.
_DATASET_NAME = re.compile(r"[a-z][a-z0-9_]*")


def _check_watchlists(path: Path, where: str, value: Any) -> tuple[str, ...]:
    """Watchlists are a list of built-in list names that exist.

    A bare word instead of a list, or a misspelt name, loads nothing; the
    scene meant to show ALL CLEAR then records NOT SCREENED.
    """
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise StoryboardError(
            f"{path.name}: {where}watchlists must be a list, e.g. [cdc_bioterrorism]")
    for name in value:
        if not isinstance(name, str) or not (WATCHLIST_DIR / f"{name}.yaml").is_file():
            known = sorted(p.stem for p in WATCHLIST_DIR.glob("*.yaml"))
            raise StoryboardError(
                f"{path.name}: {where}watchlist '{name}' is not one of {known}")
    return tuple(value)


class StoryboardError(ValueError):
    """A storyboard that cannot be rendered as written."""


@dataclass(frozen=True)
class Scene:
    kind: str                       # "card" | "browser" | "terminal"
    caption: str
    steps: tuple[dict, ...]
    dataset: Optional[str]
    card: Optional[dict]
    seconds: Optional[float]


@dataclass(frozen=True)
class Storyboard:
    name: str
    title: str
    kind: str
    datasets: dict[str, str]
    watchlists: tuple[str, ...]
    scenes: tuple[Scene, ...]
    path: Path
    #: Watchlists for datasets that set their own instead of the video's.
    dataset_watchlists: dict[str, tuple[str, ...]] = field(default_factory=dict)

    #: Datasets that are opened at a later step than their first.
    dataset_steps: dict[str, int] = field(default_factory=dict)

    def watchlists_for(self, alias: str) -> tuple[str, ...]:
        return self.dataset_watchlists.get(alias, self.watchlists)


def min_caption_seconds(text: str) -> float:
    """Shortest time a caption can be on screen and still be read."""
    if not text:
        return 0
    return CAPTION_LEAD_SECONDS + CAPTION_SECONDS_PER_CHAR * len(text)


def _round_up(seconds: float) -> float:
    """To a tenth, upwards, so the figure quoted in an error is enough."""
    return math.ceil(seconds * 10 - 1e-9) / 10


def scene_floor_seconds(scene: Scene) -> float:
    """Time a scene is guaranteed to last: a card's seconds, or its waits
    plus the time its other steps are known to take."""
    if scene.kind == "card":
        return float(scene.seconds or 0)
    return sum(step_seconds(step) for step in scene.steps)


def load_storyboard(path: Path) -> Storyboard:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        raise StoryboardError(f"{path.name}: cannot be read: {exc}") from exc
    if not isinstance(data, dict):
        raise StoryboardError(f"{path.name}: not a storyboard (expected a mapping)")
    _check_header(path, data)
    datasets, dataset_watchlists, dataset_steps = _load_datasets(
        path, data.get("datasets") or {})
    scenes, problems = [], []
    for number, raw in enumerate(data.get("scenes") or [], start=1):
        try:
            scenes.append(_load_scene(path, number, raw, datasets))
        except StoryboardError as exc:
            problems.append(str(exc))
    if problems:
        raise StoryboardError("\n".join(problems))
    if not scenes:
        raise StoryboardError(f"{path.name}: no scenes")
    return Storyboard(
        name=data["name"],
        title=data["title"],
        kind=data["kind"],
        datasets=datasets,
        watchlists=_check_watchlists(path, "", data.get("watchlists")),
        scenes=tuple(scenes),
        path=path,
        dataset_watchlists=dataset_watchlists,
        dataset_steps=dataset_steps,
    )


def _check_header(path: Path, data: dict) -> None:
    for key in ("name", "title", "kind"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise StoryboardError(f"{path.name}: '{key}' is missing")
    if data["name"] != path.stem:
        raise StoryboardError(
            f"{path.name}: name '{data['name']}' does not match the file name"
        )
    if data["kind"] not in KINDS:
        raise StoryboardError(
            f"{path.name}: kind '{data['kind']}' is not one of {sorted(KINDS)}"
        )


def _load_datasets(path: Path, raw: dict) -> tuple[dict, dict, dict]:
    """Split ``datasets`` into recipes, watchlists and starting steps.

    An entry is a recipe name, or a mapping: ``recipe``, plus ``watchlists``
    for a dataset shown with different watchlists from the rest of the
    video, and ``step`` for one opened part-way through its recipe.
    """
    recipes: dict[str, str] = {}
    watchlists: dict[str, tuple[str, ...]] = {}
    steps: dict[str, int] = {}
    for alias, entry in raw.items():
        if not isinstance(alias, str) or not _DATASET_NAME.fullmatch(alias):
            raise StoryboardError(
                f"{path.name}: dataset name {alias!r} must be lower-case "
                f"letters, digits and underscores, starting with a letter")
        recipe = entry.get("recipe") if isinstance(entry, dict) else entry
        if recipe not in RECIPE_NAMES:
            raise StoryboardError(
                f"{path.name}: dataset '{alias}' names '{recipe}', which is "
                f"not one of {list(RECIPE_NAMES)}"
            )
        recipes[alias] = recipe
        if isinstance(entry, dict) and "watchlists" in entry:
            watchlists[alias] = _check_watchlists(
                path, f"dataset '{alias}': ", entry["watchlists"])
        if isinstance(entry, dict) and "step" in entry:
            if not isinstance(entry["step"], int) or isinstance(entry["step"], bool):
                raise StoryboardError(
                    f"{path.name}: dataset '{alias}': step must be a whole number")
            steps[alias] = entry["step"]
    return recipes, watchlists, steps


def _load_scene(path: Path, number: int, raw: Any, datasets: dict) -> Scene:
    def fail(problem: str) -> StoryboardError:
        return StoryboardError(f"{path.name}: scene {number}: {problem}")

    if not isinstance(raw, dict):
        raise fail("not a mapping")
    kinds = [k for k in ("card", "browser", "terminal") if k in raw]
    if len(kinds) != 1:
        raise fail("needs exactly one of 'card', 'browser' or 'terminal'")
    kind = kinds[0]
    if kind == "card":
        return _load_card(raw, fail)

    caption = raw.get("caption")
    if not isinstance(caption, str) or not caption.strip():
        raise fail("a caption is required")
    # A browser scene shows a dataset; a terminal scene may run inside one's
    # folder (``terminal: <alias>``) or in the repository (``terminal: true``).
    dataset = raw[kind] if isinstance(raw[kind], str) else None
    if kind == "browser" or dataset is not None:
        if dataset not in datasets:
            raise fail(f"dataset '{dataset}' is not listed under 'datasets'")
    allowed = STEP_KEYS if kind == "browser" else TERMINAL_STEP_KEYS
    steps = tuple(_check_step(step, allowed, fail) for step in raw.get("steps") or [])
    _check_reading_time(caption.strip(), steps, fail)
    return Scene(kind=kind, caption=caption.strip(), steps=steps,
                 dataset=dataset, card=None, seconds=None)


def _load_card(raw: dict, fail) -> Scene:
    card = raw["card"]
    if not isinstance(card, dict) or not str(card.get("title") or "").strip():
        raise fail("a card needs a title")
    seconds = raw.get("seconds")
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        raise fail("a card needs 'seconds'")
    # The footer is a reference line (a web address), not prose to read.
    text = f"{card['title']} {card.get('subtitle') or ''}".strip()
    if seconds < min_caption_seconds(text):
        raise fail(
            f"the card text is too long to read in {seconds:g} s "
            f"(needs {_round_up(min_caption_seconds(text)):.1f} s)"
        )
    return Scene(kind="card", caption="", steps=(), dataset=None,
                 card={"title": str(card["title"]),
                       "subtitle": str(card.get("subtitle") or ""),
                       "footer": str(card.get("footer") or "")},
                 seconds=float(seconds))


def _check_step(step: Any, allowed: set, fail) -> dict:
    if not isinstance(step, dict) or len(step) != 1:
        raise fail(f"each step has exactly one key, got {step!r}")
    (key, value), = step.items()
    if key not in allowed:
        raise fail(f"unknown step '{key}' (allowed: {sorted(allowed)})")
    if key == "wait" and (not isinstance(value, (int, float)) or value <= 0):
        raise fail("'wait' needs a number of seconds")
    if key == "after_poll" and (isinstance(value, bool)
                                or not isinstance(value, (int, float)) or value < 0):
        raise fail("'after_poll' needs a number of seconds")
    if key == "advance" and not isinstance(value, int):
        raise fail("'advance' needs a step number")
    if key in _TARGET_STEPS and not (key == "zoom" and value in ("off", False)):
        _check_target(key, value, fail)
    if key == "type":
        if not isinstance(value, dict) or "text" not in value:
            raise fail("'type' needs 'into' and 'text'")
        _check_target("type", value.get("into"), fail)
    if key == "select":
        if not isinstance(value, dict) or not isinstance(value.get("option"), str):
            raise fail("'select' needs 'from' and 'option'")
        _check_target("select", value.get("from"), fail)
    if key == "upload":
        if not isinstance(value, dict) or "file" not in value:
            raise fail("'upload' needs 'into' and 'file'")
        _check_target("upload", value.get("into"), fail)
        if not (REPO_ROOT / value["file"]).is_file():
            raise fail(f"upload file {value['file']} does not exist")
    if key in ("caption", "tab", "press", "run", "show", "note", "goto"):
        if not isinstance(value, str) or not value.strip():
            raise fail(f"'{key}' needs text")
    return step


#: Zoom factors a storyboard may ask for; the default is the overlay's.
ZOOM_SCALE_RANGE = (1.0, 2.5)


def _check_target(key: str, value: Any, fail) -> None:
    """A target is visible text, ``{css: ...}`` or ``{text: ...}``.

    A zoom target may add ``scale`` to cap how far the camera moves in.
    """
    if isinstance(value, str) and value.strip():
        return
    if isinstance(value, dict) and (
            isinstance(value.get("css"), str) or isinstance(value.get("text"), str)):
        scale = value.get("scale")
        low, high = ZOOM_SCALE_RANGE
        if scale is not None and not (
                isinstance(scale, (int, float)) and low <= scale <= high):
            raise fail(f"'{key}' scale must be between {low:g} and {high:g}")
        return
    raise fail(f"'{key}' needs visible text or {{css: ...}}, got {value!r}")


def _check_reading_time(caption: str, steps: tuple[dict, ...], fail) -> None:
    """Each caption must stay up long enough to read.

    A ``caption`` step replaces the scene's caption, so the reading clock
    restarts there: only the steps after it count towards it.
    """
    current, shown = caption, 0.0
    spans = []
    for step in steps:
        if "caption" in step:
            spans.append((current, shown))
            current, shown = step["caption"].strip(), 0.0
        else:
            shown += step_seconds(step)
    spans.append((current, shown))
    for text, seconds in spans:
        needed = min_caption_seconds(text)
        if seconds + 1e-6 < needed:
            raise fail(
                f"caption is too long to read in {seconds:g} s "
                f"(needs {_round_up(needed):.1f} s): {text[:60]!r}"
            )
