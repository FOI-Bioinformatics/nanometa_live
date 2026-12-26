"""Record a storyboard: drive the real application in a browser.

One browser page is recorded from first card to last scene. The overlay
(``overlay.js``) draws captions, cards, the pointer and the "Simulated data"
label; this module only tells it what to show and performs the storyboard's
steps on the page the way a person would, pointer first.
"""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from scripts.video import REPO_ROOT
from scripts.video.appserver import RenderError, running_app
from scripts.video.datasets import StagedDataset, build
from scripts.video.storyboard import Scene, Storyboard

WIDTH, HEIGHT = 1920, 1080
HERE = Path(__file__).resolve().parent
LOGO = REPO_ROOT / "nanometa_live" / "app" / "assets" / "logo.png"

ELEMENT_TIMEOUT_MS = 15_000
#: ``wait_for`` covers a polling interval plus a render.
WAIT_FOR_TIMEOUT_MS = 40_000
COMMAND_TIMEOUT_SECONDS = 180
FADE_MS = 600
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


@dataclass
class Timeline:
    cues: list[Cue] = field(default_factory=list)
    duration: float = 0.0
    raw_video: Optional[Path] = None
    #: Seconds of the raw recording before the first card is on screen.
    trim_start: float = 0.0
    #: Where in the finished video the poster frame is taken.
    poster_at: float = 1.0


def describe_step(story: Storyboard, scene_no: int, step: dict) -> str:
    """Name a step the way an error message should: file, scene, action."""
    (key, value), = step.items()
    if isinstance(value, dict) and "css" in value:
        shown = value["css"]
    elif isinstance(value, dict):
        shown = json.dumps(value, sort_keys=True)
    elif isinstance(value, str):
        shown = repr(value)
    else:
        shown = str(value)
    return f"{story.name}: scene {scene_no}: {key} {shown}"


def chromium_path() -> Optional[str]:
    """The browser to launch: ``NMV_CHROMIUM``, a pre-installed one, or None."""
    explicit = os.environ.get("NMV_CHROMIUM")
    if explicit:
        return explicit
    preinstalled = Path("/opt/pw-browsers/chromium")
    return str(preinstalled) if preinstalled.exists() else None


def overlay_script() -> str:
    logo = base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
    prefix = f'window.__nmv_logo = "data:image/png;base64,{logo}";\n' if logo else ""
    return prefix + (HERE / "overlay.js").read_text()


class _Session:
    """The state of one recording: page, clock, datasets, open caption."""

    def __init__(self, story: Storyboard, page, urls: dict[str, str],
                 datasets: dict[str, StagedDataset], started: float):
        self.story = story
        self.page = page
        self.urls = urls
        self.datasets = datasets
        self.started = started
        self.timeline = Timeline()
        self.where: Optional[str] = None     # dataset alias, "terminal" or None
        self.covered = True
        self._cue: Optional[tuple[float, str]] = None

    # -- clock and captions ------------------------------------------------

    def now(self) -> float:
        return time.monotonic() - self.started - self.timeline.trim_start

    def caption(self, text: str) -> None:
        self._close_cue()
        self.page.evaluate("t => window.__nmv.caption(t)", text)
        if text:
            self._cue = (self.now(), text)

    def _close_cue(self) -> None:
        if self._cue:
            start, text = self._cue
            self.timeline.cues.append(Cue(start, self.now(), text))
            self._cue = None

    def finish(self) -> Timeline:
        self._close_cue()
        self.timeline.duration = self.now()
        return self.timeline

    # -- cover -------------------------------------------------------------

    def cover(self, title: str = "", subtitle: str = "") -> None:
        self._close_cue()
        self.page.evaluate("([t, s]) => window.__nmv.card(t, s)", [title, subtitle])
        if not self.covered:
            self.page.wait_for_timeout(FADE_MS)
        self.covered = True

    def reveal(self) -> None:
        if self.covered:
            self.page.evaluate("() => window.__nmv.reveal()")
            self.page.wait_for_timeout(FADE_MS)
            self.covered = False

    def open(self, where: str, url: str) -> None:
        """Move to another page behind the cover, keeping the card's text."""
        if self.where == where:
            return
        card = ["", ""]
        if self.where is not None:
            card = self.page.evaluate(
                "() => [document.querySelector('#nmv-cover h1').textContent,"
                " document.querySelector('#nmv-cover p').textContent]")
            if not self.covered:
                self.cover()
        self.page.goto(url, wait_until="load")
        self.page.evaluate("([t, s]) => window.__nmv.card(t, s)", card)
        self.where = where
        self.covered = True


def _run_card(session: _Session, scene: Scene) -> None:
    session.cover(scene.card["title"], scene.card["subtitle"])
    session.page.wait_for_timeout(int(scene.seconds * 1000))


def _run_browser(session: _Session, number: int, scene: Scene) -> None:
    page = session.page
    arriving = session.where != scene.dataset
    session.open(scene.dataset, session.urls[scene.dataset])
    if arriving:
        with contextlib.suppress(Exception):
            page.wait_for_load_state("networkidle", timeout=20_000)
        with contextlib.suppress(Exception):
            page.locator("#close-welcome-modal").click(timeout=1_500)
        page.wait_for_timeout(2_500)
    page.evaluate("() => window.__nmv.label(true)")
    session.caption(scene.caption)
    session.reveal()
    for step in scene.steps:
        _guarded(session, number, step, _browser_step)


def _run_terminal(session: _Session, number: int, scene: Scene) -> None:
    session.open("terminal", (HERE / "terminal.html").as_uri())
    session.page.evaluate("() => window.__nmv.label(false)")
    session.caption(scene.caption)
    session.reveal()
    for step in scene.steps:
        _guarded(session, number, step, _terminal_step)


def _guarded(session: _Session, number: int, step: dict, runner) -> None:
    """Run a step; any failure names the storyboard, scene and step."""
    try:
        runner(session, step)
    except RenderError:
        raise
    except Exception as exc:  # Playwright timeouts, bad selectors, OS errors
        reason = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise RenderError(
            f"{describe_step(session.story, number, step)}: {reason}"
        ) from exc


# -- browser steps -----------------------------------------------------------

def _locate(page, target: Any, timeout_ms: int = ELEMENT_TIMEOUT_MS):
    """Find what a storyboard target names and wait until it is visible."""
    if isinstance(target, dict):
        locator = page.locator(target["css"]).first
        locator.wait_for(state="visible", timeout=timeout_ms)
        return locator
    candidates = [
        page.get_by_role("tab", name=target),
        page.get_by_role("button", name=target),
        page.get_by_role("link", name=target),
        page.get_by_text(target),
    ]
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        for candidate in candidates:
            for index in range(min(candidate.count(), 8)):
                if candidate.nth(index).is_visible():
                    return candidate.nth(index)
        if time.monotonic() > deadline:
            raise RenderError(f"nothing visible on the page matches {target!r}")
        page.wait_for_timeout(250)


def _point_at(page, locator) -> tuple[float, float]:
    locator.scroll_into_view_if_needed(timeout=ELEMENT_TIMEOUT_MS)
    box = locator.bounding_box()
    if not box:
        raise RenderError("the element has no position on the page")
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y, steps=28)
    page.wait_for_timeout(250)
    return x, y


def _click(page, target: Any) -> None:
    x, y = _point_at(page, _locate(page, target))
    page.mouse.click(x, y)
    page.wait_for_timeout(500)


def _browser_step(session: _Session, step: dict) -> None:
    page = session.page
    (key, value), = step.items()
    if key == "wait":
        page.wait_for_timeout(int(value * 1000))
    elif key == "caption":
        session.caption(value.strip())
    elif key == "tab":
        x, y = _point_at(page, page.get_by_role("tab", name=value).first)
        page.mouse.click(x, y)
        page.wait_for_timeout(1_200)
    elif key == "click":
        _click(page, value)
    elif key == "hover":
        _point_at(page, _locate(page, value))
    elif key == "wait_for":
        _locate(page, value, timeout_ms=WAIT_FOR_TIMEOUT_MS)
    elif key == "advance":
        session.datasets[session.where].advance(value)
    elif key == "zoom":
        _zoom(page, value)
    elif key == "scroll":
        _scroll(page, value)
    elif key == "type":
        _click(page, value["into"])
        page.keyboard.type(str(value["text"]), delay=45)
    elif key == "press":
        page.keyboard.press(value)
        page.wait_for_timeout(400)
    elif key == "upload":
        _upload(page, value)
    elif key == "goto":
        page.goto(session.urls[session.where] + value, wait_until="load")
    else:  # pragma: no cover - the loader rejects unknown keys
        raise RenderError(f"unknown step '{key}'")


def _zoom(page, value: Any) -> None:
    if value in ("off", False):
        page.evaluate("() => window.__nmv.zoomOff()")
    else:
        locator = _locate(page, value)
        locator.scroll_into_view_if_needed(timeout=ELEMENT_TIMEOUT_MS)
        locator.evaluate("el => window.__nmv.zoomTo(el)")
    page.wait_for_timeout(900)


def _scroll(page, value: Any) -> None:
    if value == "top":
        page.evaluate("() => window.scrollTo({top: 0, behavior: 'smooth'})")
    else:
        _locate(page, value).evaluate(
            "el => el.scrollIntoView({behavior: 'smooth', block: 'center'})")
    page.wait_for_timeout(900)


def _upload(page, value: dict) -> None:
    container = page.locator(value["into"]["css"]).first if isinstance(
        value["into"], dict) else _locate(page, value["into"])
    file_input = container.locator("input[type=file]").first
    file_input.set_input_files(str(REPO_ROOT / value["file"]))
    page.wait_for_timeout(800)


# -- terminal steps ----------------------------------------------------------

def _terminal_step(session: _Session, step: dict) -> None:
    page = session.page
    (key, value), = step.items()
    if key == "wait":
        page.wait_for_timeout(int(value * 1000))
    elif key == "caption":
        session.caption(value.strip())
    elif key == "note":
        page.evaluate("t => window.term.note(t)", value)
        page.wait_for_timeout(300)
    elif key in ("run", "show"):
        _type_command(page, value)
        if key == "run":
            _print_output(page, run_command(value))
    else:  # pragma: no cover
        raise RenderError(f"unknown step '{key}'")


def _type_command(page, command: str) -> None:
    page.evaluate("() => window.term.prompt()")
    for char in command:
        page.evaluate("c => window.term.key(c)", char)
        page.wait_for_timeout(32)
    page.wait_for_timeout(350)
    page.evaluate("() => window.term.enter()")


def run_command(command: str) -> str:
    """Run a terminal-scene command for real and return what it printed."""
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT), "NO_COLOR": "1",
           "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    try:
        done = subprocess.run(
            command, shell=True, cwd=str(REPO_ROOT), env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(
            f"command did not finish in {COMMAND_TIMEOUT_SECONDS} s: {command}"
        ) from exc
    return _ANSI.sub("", done.stdout or "")


def _print_output(page, output: str) -> None:
    lines = output.splitlines(keepends=True) or ["\n"]
    for line in lines:
        page.evaluate("t => window.term.output(t)", line)
        page.wait_for_timeout(45)
    page.wait_for_timeout(300)


# -- entry point -------------------------------------------------------------

@contextlib.contextmanager
def _apps(story: Storyboard, datasets: dict[str, StagedDataset],
          work_dir: Path) -> Iterator[dict[str, str]]:
    used = {scene.dataset for scene in story.scenes if scene.kind == "browser"}
    with contextlib.ExitStack() as stack:
        yield {alias: stack.enter_context(
                   running_app(datasets[alias], story.watchlists, work_dir))
               for alias in sorted(used)}


def record(story: Storyboard, work_dir: Path) -> Timeline:
    """Record ``story``; returns the timeline with the raw video's path."""
    from playwright.sync_api import sync_playwright

    work_dir = Path(work_dir)
    video_dir = work_dir / ".video" / story.name
    datasets = {alias: build(recipe, work_dir)
                for alias, recipe in story.datasets.items()}
    with _apps(story, datasets, work_dir) as urls, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium_path())
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            record_video_dir=str(video_dir),
            record_video_size={"width": WIDTH, "height": HEIGHT},
        )
        context.add_init_script(overlay_script())
        started = time.monotonic()
        page = context.new_page()
        session = _Session(story, page, urls, datasets, started)
        try:
            page.goto((HERE / "terminal.html").as_uri(), wait_until="load")
            session.where = "terminal"
            page.wait_for_timeout(400)
            session.timeline.trim_start = time.monotonic() - started
            _run_scenes(session)
            timeline = session.finish()
        finally:
            context.close()
            browser.close()
        timeline.raw_video = Path(page.video.path())
    return timeline


def _run_scenes(session: _Session) -> None:
    for number, scene in enumerate(session.story.scenes, start=1):
        if scene.kind == "card":
            _run_card(session, scene)
        elif scene.kind == "browser":
            _run_browser(session, number, scene)
        else:
            _run_terminal(session, number, scene)
    session.page.wait_for_timeout(400)
