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
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from scripts.video import REPO_ROOT
from scripts.video.appserver import RenderError, running_app
from scripts.video.datasets import RECIPES, StagedDataset, build
from scripts.video.storyboard import Scene, Storyboard

WIDTH, HEIGHT = 1920, 1080
HERE = Path(__file__).resolve().parent
LOGO = REPO_ROOT / "nanometa_live" / "app" / "assets" / "logo.png"

ELEMENT_TIMEOUT_MS = 15_000
#: ``wait_for`` covers a polling interval plus a render.
WAIT_FOR_TIMEOUT_MS = 40_000
COMMAND_TIMEOUT_SECONDS = 180
FADE_MS = 600
#: Longest wait for a freshly opened page to show its results. Usually ten
#: seconds; but the app stamps its render memo before a new page is ready,
#: and then treats that page as drawn until the memo expires
#: (RENDER_MEMO_TTL_SECONDS, 120 s), so a page can sit on STANDBY that long.
APP_SETTLE_TIMEOUT_MS = 150_000
CUT_MARGIN_SECONDS = 0.2
#: True once the dashboard's own read-count tile shows a number above zero.
#: By id, not by text: every tab is in the page at once, and the Organisms
#: tab's "DNA Sequences Analyzed" fills in on a different path.
_RESULTS_SHOWN_JS = """() => {
  const tile = document.querySelector('#dashboard-sequences-count');
  return !!tile && /[1-9]/.test(tile.textContent || '');
}"""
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
    #: Stretches of the raw recording to drop, in raw seconds: the moment
    #: before the first card, and every page load that ran behind a card.
    cuts: list[tuple[float, float]] = field(default_factory=list)
    #: Where in the finished video the poster frame is taken.
    poster_at: float = 1.0


#: Written into a work folder on first use. A render wipes sub-folders with
#: plain names (``run``, ``home``, ``fresh``); the marker is how it knows a
#: folder is its own before doing that.
WORK_MARKER = ".nanometa-video-work"


def claim_work_dir(work_dir: Path) -> Path:
    """Return the work folder, refusing one that is not safely ours.

    Refused: the filesystem root, the home folder, this repository, any
    folder those sit in, and a folder that already holds other things.
    """
    path = Path(work_dir).expanduser().resolve()
    home, repo = Path.home().resolve(), REPO_ROOT.resolve()
    protected = {home, repo, *home.parents, *repo.parents}
    if path in protected:
        raise RenderError(
            f"work folder {path} is not usable: a render deletes folders "
            f"inside its work folder. Name an empty or new folder.")
    if path.exists() and any(path.iterdir()) and not (path / WORK_MARKER).is_file():
        raise RenderError(
            f"work folder {path} already holds other files: a render deletes "
            f"folders inside its work folder. Name an empty or new folder.")
    path.mkdir(parents=True, exist_ok=True)
    (path / WORK_MARKER).write_text(
        "Scratch folder of `python -m scripts.video`; safe to delete.\n")
    return path


def expand(value: Any, work_dir: Optional[Path]) -> Any:
    """Replace ``{work}`` in a step's text with the work folder."""
    if work_dir is None:
        return value
    if isinstance(value, str):
        return value.replace("{work}", str(work_dir))
    if isinstance(value, dict):
        return {key: expand(item, work_dir) for key, item in value.items()}
    return value


def shows_staged_data(scene: Scene) -> bool:
    """Whether a scene puts staged material on screen, and so carries the
    "Simulated data" label: any dashboard scene, and a terminal scene that
    runs in a staged folder."""
    return scene.kind == "browser" or (
        scene.kind == "terminal" and scene.dataset is not None)


def launch_browser(playwright):
    """Start Chromium, or say in one line what to install."""
    try:
        return playwright.chromium.launch(executable_path=chromium_path())
    except Exception as exc:
        reason = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise RenderError(
            f"the browser did not start ({reason}). Install the build that "
            f"matches the Playwright package: playwright install chromium"
        ) from exc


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
        self.card: tuple[str, str, str] = ("", "", "")
        self.caption_text = ""
        self.failure_shot: Optional[Path] = None
        self.terminal_dataset: Optional[str] = None
        self.work_dir: Optional[Path] = None
        #: When the app polled its server, for ``after_poll``.
        self.polls: list[float] = []
        self.terminal_home = Path(tempfile.gettempdir()) / "nmv-terminal-home"
        self._cue: Optional[tuple[float, str]] = None

    # -- clock and captions ------------------------------------------------

    def raw(self) -> float:
        """Seconds since the recording started, cut material included."""
        return time.monotonic() - self.started

    def now(self) -> float:
        """Seconds into the finished video."""
        return self.raw() - sum(end - start for start, end in self.timeline.cuts)

    def cut_since(self, start: float) -> None:
        """Drop the raw recording from ``start`` to now.

        Only called while the cover is up and still, so the join is
        invisible. The margin keeps the cut inside that still stretch even
        if the recording's clock and ours differ by a few frames.
        """
        end = self.raw()
        if end - start > 2 * CUT_MARGIN_SECONDS:
            self.timeline.cuts.append(
                (start + CUT_MARGIN_SECONDS, end - CUT_MARGIN_SECONDS))

    def caption(self, text: str) -> None:
        self._close_cue()
        self.caption_text = text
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

    def cover(self, title: str = "", subtitle: str = "", footer: str = "") -> None:
        self._close_cue()
        self.card = (title, subtitle, footer)
        self.page.evaluate("c => window.__nmv.card(...c)", list(self.card))
        if not self.covered:
            self.page.wait_for_timeout(FADE_MS)
        self.covered = True

    def reveal(self) -> None:
        if self.covered:
            self.page.evaluate("() => window.__nmv.reveal()")
            self.page.wait_for_timeout(FADE_MS)
            self.covered = False

    def destination(self, scene: Scene) -> tuple[str, str]:
        if scene.kind == "browser":
            return scene.dataset, self.urls[scene.dataset]
        return "terminal", (HERE / "terminal.html").as_uri()

    def open(self, where: str, url: str, settle: bool = True) -> None:
        """Move to another page behind the cover, keeping the card's text.

        The overlay is rebuilt by every page load, so the card is restored
        by an init script that runs right after it: the cover never shows
        blank between two pages.
        """
        if self.where == where:
            return
        if not self.covered:
            self.cover()
        began = self.raw()
        self.page.context.add_init_script(
            f"window.__nmv && window.__nmv.card(...{json.dumps(list(self.card))});")
        self.page.goto(url, wait_until="load")
        self.where = where
        if settle and where != "terminal":
            self._settle_app()
        self.cut_since(began)

    def _settle_app(self) -> None:
        """Wait, behind the cover, until the app shows its results.

        A freshly opened page takes around ten seconds to fill its tiles.
        That wait is cut from the video (see ``cut_since``), so it costs
        render time only. A page that never fills stops the render: a
        scene recorded over an app still on STANDBY would caption something
        that is not on screen. It is not reloaded, which would only restart
        the race being waited out.
        """
        page = self.page
        page.get_by_role("tab").first.wait_for(state="visible", timeout=30_000)
        dataset = self.datasets.get(self.where)
        if dataset is not None and not RECIPES[dataset.name].viewer:
            # Nothing analysed yet: no results to wait for, and the first-run
            # welcome is left up for the storyboard to show and dismiss.
            page.wait_for_timeout(4_000)
            return
        with contextlib.suppress(Exception):
            page.locator("#close-welcome-modal").click(timeout=1_500)
        try:
            page.wait_for_function(_RESULTS_SHOWN_JS, timeout=APP_SETTLE_TIMEOUT_MS)
        except Exception:
            raise RenderError(
                f"{self.story.name}: the app for dataset '{self.where}' did not "
                f"show its results within {APP_SETTLE_TIMEOUT_MS // 1000} s"
                f"{_failure_shot(self)}"
            ) from None
        page.wait_for_timeout(1_500)


def _run_card(session: _Session, scene: Scene, upcoming: Optional[Scene]) -> None:
    """Show a card, loading the next scene's page behind it.

    The load is cut from the video, so the card lasts its own seconds.
    """
    session.cover(scene.card["title"], scene.card["subtitle"], scene.card["footer"])
    if upcoming is not None and upcoming.kind != "card":
        session.open(*session.destination(upcoming))
    session.page.wait_for_timeout(int(scene.seconds * 1000))


def _run_browser(session: _Session, number: int, scene: Scene) -> None:
    page = session.page
    session.open(*session.destination(scene))
    page.evaluate("on => window.__nmv.label(on)", shows_staged_data(scene))
    session.caption(scene.caption)
    session.reveal()
    for step in scene.steps:
        _guarded(session, number, step, _browser_step)


def _run_terminal(session: _Session, number: int, scene: Scene) -> None:
    session.open(*session.destination(scene))
    session.terminal_dataset = scene.dataset
    session.page.evaluate("on => window.__nmv.label(on)", shows_staged_data(scene))
    session.caption(scene.caption)
    session.reveal()
    for step in scene.steps:
        _guarded(session, number, step, _terminal_step)


def _guarded(session: _Session, number: int, step: dict, runner) -> None:
    """Run a step; any failure names the storyboard, scene and step."""
    try:
        runner(session, expand(step, getattr(session, "work_dir", None)))
    except Exception as exc:  # no match, Playwright timeout, OS error
        text = str(exc).strip()
        # Our own errors are already written for the reader, and a failed
        # command's carries what it printed. Others (Playwright's) follow
        # their first line with a call log nobody needs.
        whole = isinstance(exc, RenderError)
        reason = (text if whole else text.splitlines()[0]) if text else type(exc).__name__
        raise RenderError(
            f"{describe_step(session.story, number, step)}: {reason}"
            f"{_failure_shot(session)}"
        ) from exc


def _failure_shot(session) -> str:
    """Save what the page looked like when a step failed; say where."""
    path = getattr(session, "failure_shot", None)
    if path is None:
        return ""
    try:
        session.page.screenshot(path=str(path))
    except Exception:  # the page may be gone; the step error matters more
        return ""
    return f" (page as it was: {path})"


# -- browser steps -----------------------------------------------------------

def _locate(page, target: Any, timeout_ms: int = ELEMENT_TIMEOUT_MS):
    """Find what a storyboard target names and wait until it is visible."""
    if isinstance(target, dict) and "css" in target:
        locator = page.locator(target["css"]).first
        locator.wait_for(state="visible", timeout=timeout_ms)
        return locator
    if isinstance(target, dict):
        target = target["text"]
    # Inside <body> only: the overlay's caption and card sit beside it, and
    # a page-wide search would find the words of a caption instead of the app.
    app = page.locator("body")
    candidates = [
        app.get_by_role("tab", name=target),
        app.get_by_role("button", name=target),
        app.get_by_role("link", name=target),
        app.get_by_text(target),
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
    page.mouse.move(x, y, steps=14)
    page.wait_for_timeout(250)
    return x, y


#: True when the element, or something inside or around it, is what a click
#: at the point would land on. The overlay ignores the pointer, so it never is.
_ON_TARGET_JS = """(el, point) => {
  const top = document.elementFromPoint(point[0], point[1]);
  return !!top && (el.contains(top) || top.contains(el));
}"""


def _click(page, target: Any) -> None:
    """Click like a person: move there, then press. A click that would land
    on something else (a toast, a dialog's backdrop) stops the render: the
    video would otherwise carry on without the action its caption describes.
    """
    locator = _locate(page, target)
    x, y = _point_at(page, locator)
    if not locator.evaluate(_ON_TARGET_JS, [x, y]):
        raise RenderError("the element is covered by something else")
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
        _open_tab(page, value)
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
        if value.get("replace"):          # over what the field already holds
            page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type(str(value["text"]), delay=45)
    elif key == "press":
        page.keyboard.press(value)
        page.wait_for_timeout(400)
    elif key == "upload":
        _upload(page, value)
    elif key == "goto":
        _goto(session, value)
    elif key == "select":
        _select(page, value)
    elif key == "after_poll":
        _after_poll(session, value)
    else:  # pragma: no cover - the loader rejects unknown keys
        raise RenderError(f"unknown step '{key}'")


#: The marker of a poll in the app's requests to its own server.
_POLL_MARK = '"changedPropIds":["update-interval.n_intervals"'


def _after_poll(session, delay: float, timeout_s: float = 20.0) -> None:
    """Hold until just after the app's next poll.

    A tab opened shortly before a poll can lose its first draw: the app
    notes the content as drawn, the poll supersedes the response, and the
    panel stays blank until that note expires two minutes later. Opened
    just after a poll, it has the whole interval to itself.
    """
    seen = len(session.polls)
    deadline = time.monotonic() + timeout_s
    while len(session.polls) == seen:
        if time.monotonic() > deadline:
            raise RenderError(f"the app did not poll within {timeout_s:g} s")
        session.page.wait_for_timeout(50)
    session.page.wait_for_timeout(int(delay * 1000))


def _select(page, value: dict) -> None:
    """Open a drop-down list and pick an option.

    The app redraws the sample selector on every poll, which can close a
    list that has just opened; one more try is enough.
    """
    wanted = json.dumps(value["option"])
    option = page.locator(
        f".dash-dropdown-option:has-text({wanted}), [role=option]:has-text({wanted})"
    ).first
    for _attempt in range(2):
        _click(page, value["from"])
        try:
            option.wait_for(state="visible", timeout=3_000)
        except Exception:
            continue
        x, y = _point_at(page, option)
        page.mouse.click(x, y)
        page.wait_for_timeout(600)
        return
    raise RenderError(f"the list did not open to show {value['option']!r}")


def _tab_is_open(tab) -> bool:
    return ("active" in (tab.get_attribute("class") or "").split()
            or tab.get_attribute("aria-selected") == "true")


def _open_tab(page, name: str) -> None:
    """Click a tab and make sure it opened.

    A click that lands while the app is redrawing can be lost; a video
    that carries on over the wrong tab is worse than a second click.
    """
    tab = page.get_by_role("tab", name=name).first
    x, y = _point_at(page, tab)
    for _attempt in range(2):
        page.mouse.click(x, y)
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if _tab_is_open(tab):
                page.wait_for_timeout(900)
                return
            page.wait_for_timeout(100)
    raise RenderError(f"the '{name}' tab did not open")


def _goto(session: _Session, value: str) -> None:
    """Open another page mid-scene: a file the app wrote, or an app path.

    The page changes behind the cover and the caption carries over, so the
    viewer sees a short fade rather than a browser navigating.
    """
    caption = session.caption_text
    if value.startswith("file:"):
        session.open(value, value, settle=False)
    else:
        session.open(value, session.urls[session.where] + value, settle=False)
    session.page.wait_for_timeout(600)
    session.page.evaluate("() => window.__nmv.label(true)")
    session.caption(caption)
    session.reveal()


def _zoom(page, value: Any) -> None:
    if value in ("off", False):
        page.evaluate("() => window.__nmv.zoomOff()")
    else:
        locator = _locate(page, value)
        locator.scroll_into_view_if_needed(timeout=ELEMENT_TIMEOUT_MS)
        scale = value.get("scale") if isinstance(value, dict) else None
        locator.evaluate("(el, scale) => window.__nmv.zoomTo(el, scale)", scale)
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
            dataset = session.datasets.get(session.terminal_dataset)
            cwd = dataset.root if dataset is not None else REPO_ROOT
            _print_output(page, run_command(value, cwd, session.terminal_home))
    else:  # pragma: no cover
        raise RenderError(f"unknown step '{key}'")


def _type_command(page, command: str) -> None:
    page.evaluate("() => window.term.prompt()")
    for char in command:
        page.evaluate("c => window.term.key(c)", char)
        page.wait_for_timeout(32)
    page.wait_for_timeout(350)
    page.evaluate("() => window.term.enter()")


def terminal_env(home: Path) -> dict:
    """Environment for terminal-scene commands.

    They run for real, as an operator would run them, so they need
    Nanometa Live installed: on ``PATH``, or in a folder named by
    ``NMV_TERMINAL_PATH`` (an environment's ``bin``). They get a scratch
    home, because ``nanometa-prepare`` creates its folders under ``~``.
    """
    extra = os.environ.get("NMV_TERMINAL_PATH", "")
    path = os.pathsep.join(
        part for part in (extra, str(Path(sys.executable).parent),
                          os.environ.get("PATH", "")) if part)
    return {**os.environ, "HOME": str(home),
            "NANOMETA_DATA_DIR": str(home / ".nanometa"),
            "NANOMETA_PROJECT_DIR": str(home / "project"),
            "NO_COLOR": "1", "PATH": path}


def run_command(command: str, cwd: Path, home: Path) -> str:
    """Run a terminal-scene command for real and return what it printed.

    A command that fails stops the render, with what it printed: a failure
    on camera is not something a caption should talk over.
    """
    home.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run(
            command, shell=True, cwd=str(cwd), env=terminal_env(home), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=COMMAND_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(
            f"command did not finish in {COMMAND_TIMEOUT_SECONDS} s: {command}"
        ) from exc
    output = _ANSI.sub("", done.stdout or "")
    if done.returncode != 0:
        raise RenderError(
            f"command failed (exit {done.returncode}): {command}\n{output[-800:]}")
    return output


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
                   running_app(datasets[alias], story.watchlists_for(alias), work_dir))
               for alias in sorted(used)}


def record(story: Storyboard, work_dir: Path) -> Timeline:
    """Record ``story``; returns the timeline with the raw video's path."""
    from playwright.sync_api import sync_playwright

    work_dir = claim_work_dir(work_dir)
    video_dir = work_dir / ".video" / story.name
    shutil.rmtree(video_dir, ignore_errors=True)
    # One folder per alias: two aliases may stage the same recipe.
    datasets = {alias: build(recipe, work_dir, folder=alias)
                for alias, recipe in story.datasets.items()}
    for alias, step in story.dataset_steps.items():
        datasets[alias].advance(step)
    with _apps(story, datasets, work_dir) as urls, sync_playwright() as pw:
        browser = launch_browser(pw)
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            record_video_dir=str(video_dir),
            record_video_size={"width": WIDTH, "height": HEIGHT},
        )
        context.add_init_script(overlay_script())
        started = time.monotonic()
        page = context.new_page()
        session = _Session(story, page, urls, datasets, started)
        session.failure_shot = video_dir / "failure.png"
        page.on("request", lambda request: session.polls.append(time.monotonic())
                if "_dash-update-component" in request.url
                and _POLL_MARK in (request.post_data or "") else None)
        session.work_dir = work_dir
        session.terminal_home = work_dir / "home"     # its path shows on screen
        shutil.rmtree(session.terminal_home, ignore_errors=True)
        try:
            page.goto((HERE / "terminal.html").as_uri(), wait_until="load")
            session.where = "terminal"
            page.wait_for_timeout(600)
            session.timeline.cuts.append((0.0, session.raw() - CUT_MARGIN_SECONDS))
            _run_scenes(session)
            timeline = session.finish()
        finally:
            context.close()
            browser.close()
        timeline.raw_video = Path(page.video.path())
    return timeline


def _run_scenes(session: _Session) -> None:
    scenes = session.story.scenes
    for number, scene in enumerate(scenes, start=1):
        try:
            if scene.kind == "card":
                upcoming = scenes[number] if number < len(scenes) else None
                _run_card(session, scene, upcoming)
            elif scene.kind == "browser":
                _run_browser(session, number, scene)
            else:
                _run_terminal(session, number, scene)
        except RenderError:
            raise
        except Exception as exc:      # a page that would not open, mostly
            text = str(exc).strip()
            reason = text.splitlines()[0] if text else type(exc).__name__
            raise RenderError(
                f"{session.story.name}: scene {number}: {reason}"
                f"{_failure_shot(session)}") from exc
    session.page.wait_for_timeout(400)
