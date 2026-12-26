"""Pure parts of the video renderer: no browser, no ffmpeg."""
from pathlib import Path

import pytest
import yaml

from scripts.video.storyboard import load_storyboard


def _story(tmp_path: Path):
    path = tmp_path / "demo.yaml"
    path.write_text(yaml.safe_dump({
        "name": "demo", "title": "A demo", "kind": "advert",
        "datasets": {"run": "all_clear"},
        "scenes": [
            {"card": {"title": "Nanometa Live"}, "seconds": 4},
            {"browser": "run", "caption": "The dashboard.",
             "steps": [{"click": "View Report"}, {"wait": 4}]},
        ],
    }, sort_keys=False))
    return load_storyboard(path)


def test_describe_step_names_storyboard_scene_and_step(tmp_path):
    from scripts.video.recorder import describe_step

    text = describe_step(_story(tmp_path), 2, {"click": "View Report"})
    assert text == "demo: scene 2: click 'View Report'"


def test_describe_step_shows_css_targets(tmp_path):
    from scripts.video.recorder import describe_step

    text = describe_step(_story(tmp_path), 2, {"zoom": {"css": "#verdict"}})
    assert text == "demo: scene 2: zoom #verdict"


def test_app_config_for_no_watchlists_disables_watchlist(tmp_path):
    from scripts.video.appserver import app_config

    config = app_config(tmp_path / "results", (), tmp_path / "data")
    assert config["watchlist"] == {"enabled": False, "builtin": [], "custom": []}
    assert config["offline_mode"] is True
    assert config["results_output_directory"] == str(tmp_path / "results")


def test_app_config_loads_named_watchlists_and_polls_fast(tmp_path):
    from scripts.video.appserver import app_config

    config = app_config(tmp_path / "results", ("cdc_bioterrorism",), tmp_path / "data")
    assert config["watchlist"]["enabled"] is True
    assert config["watchlist"]["builtin"] == ["cdc_bioterrorism"]
    assert config["update_interval_seconds"] == 5
    assert config["idle_update_interval_seconds"] == 5


def test_app_failure_carries_the_log_tail(tmp_path):
    """Review focus 2: a dead app is an error with its log, not a hang."""
    from scripts.video.appserver import RenderError, wait_until_serving

    log = tmp_path / "app.log"
    log.write_text("Traceback ...\nModuleNotFoundError: no module named dash\n")

    class Dead:
        returncode = 1

        def poll(self):
            return 1

    with pytest.raises(RenderError, match="ModuleNotFoundError"):
        wait_until_serving(Dead(), port=1, log_path=log, timeout=1)


# -- export ------------------------------------------------------------------

def test_vtt_format():
    from scripts.video.export import to_vtt
    from scripts.video.recorder import Cue

    text = to_vtt([Cue(4.0, 9.5, "Reads arrive."), Cue(9.5, 71.25, "A verdict.")])
    lines = text.splitlines()
    assert lines[0] == "WEBVTT"
    assert "00:00:04.000 --> 00:00:09.500" in lines
    assert "00:00:09.500 --> 00:01:11.250" in lines
    assert lines.index("Reads arrive.") < lines.index("A verdict.")


def test_vtt_drops_empty_and_zero_length_cues():
    from scripts.video.export import to_vtt
    from scripts.video.recorder import Cue

    text = to_vtt([Cue(1.0, 1.0, "gone"), Cue(2.0, 3.0, "kept")])
    assert "gone" not in text and "kept" in text


def test_ffmpeg_command_is_h264_faststart(tmp_path):
    from scripts.video.export import ffmpeg_command

    command = ffmpeg_command(tmp_path / "raw.webm", tmp_path / "out.mp4",
                             cuts=[(0.0, 1.25)], duration=75.0)
    joined = " ".join(command)
    assert command[0] == "ffmpeg"
    for needed in ("libx264", "yuv420p", "+faststart", "-r 25", "-t 75.000", "-an"):
        assert needed in joined
    assert command[-1] == str(tmp_path / "out.mp4")


def test_cut_filter_drops_each_stretch_and_closes_the_gaps():
    from scripts.video.export import cut_filter

    text = cut_filter([(0.0, 1.25), (9.0, 20.5)])
    assert text == ("fps=25,select='not(between(t,0.000,1.250)"
                    "+between(t,9.000,20.500))',setpts=N/(25*TB)")
    assert cut_filter([]) == "fps=25,setpts=N/(25*TB)"


def test_check_duration():
    from scripts.video.export import check_duration

    assert check_duration("advert", 75) is None
    assert "60-90" in check_duration("advert", 40)
    assert check_duration("instruction", 150) is None
    assert "80-190" in check_duration("instruction", 200)
    assert check_duration("instruction", 87) is None


def test_require_tools_names_missing_ffmpeg(monkeypatch):
    from scripts.video import export
    from scripts.video.appserver import RenderError

    monkeypatch.setattr(export.shutil, "which", lambda name: None)
    with pytest.raises(RenderError, match="ffmpeg"):
        export.require_tools()


def test_cli_check_reports_a_bad_storyboard(tmp_path, capsys):
    from scripts.video.__main__ import main

    bad = tmp_path / "bad.yaml"
    bad.write_text("name: other\ntitle: T\nkind: advert\nscenes: []\n")
    assert main(["check", str(bad)]) == 1
    assert "file name" in capsys.readouterr().err


def test_cli_check_accepts_a_good_storyboard(tmp_path, capsys):
    from scripts.video.__main__ import main

    story = _story(tmp_path)
    assert main(["check", str(story.path)]) == 0
    assert "demo" in capsys.readouterr().out


def test_a_failing_step_is_named_by_scene_and_step(tmp_path):
    """Review focus 1: a step that matches nothing must say where it is."""
    from types import SimpleNamespace

    from scripts.video.appserver import RenderError
    from scripts.video.recorder import _guarded

    session = SimpleNamespace(story=_story(tmp_path))

    def nothing_matches(_session, _step):
        raise RenderError("nothing visible on the page matches 'View Report'")

    def times_out(_session, _step):
        raise TimeoutError("Timeout 15000ms exceeded.\nCall log: ...")

    for runner, reason in ((nothing_matches, "nothing visible"),
                           (times_out, "Timeout 15000ms exceeded.")):
        with pytest.raises(RenderError) as caught:
            _guarded(session, 2, {"click": "View Report"}, runner)
        message = str(caught.value)
        assert message.startswith("demo: scene 2: click 'View Report': ")
        assert reason in message
        assert "Call log" not in message


class _NeverLoads:
    """A page whose app never shows results."""

    def __init__(self):
        self.reloads = 0

    def get_by_role(self, *_a, **_k):
        return self

    @property
    def first(self):
        return self

    def wait_for(self, **_k):
        return None

    def locator(self, *_a, **_k):
        return self

    def click(self, **_k):
        raise TimeoutError("no welcome modal")

    def wait_for_function(self, *_a, **_k):
        raise TimeoutError("Timeout 25000ms exceeded.")

    def wait_for_timeout(self, _ms):
        return None

    def reload(self, **_k):
        self.reloads += 1

    def screenshot(self, **_k):
        return None


def test_a_page_that_never_shows_results_stops_the_render(tmp_path):
    """A scene must not be recorded over an app that has not loaded.

    Seen twice: the dashboard sat on STANDBY with zero reads under a
    caption explaining the verdict. The app can take up to two minutes to
    draw existing results on a newly opened page (its render memo is
    stamped before the page is ready and expires after 120 s), so the
    recorder waits that long, without reloading, and then gives up loudly.
    """
    import time

    from scripts.video import recorder
    from scripts.video.appserver import RenderError

    assert recorder.APP_SETTLE_TIMEOUT_MS >= 150_000
    page = _NeverLoads()
    session = recorder._Session(_story(tmp_path), page, {}, {}, time.monotonic())
    session.where = "run"
    with pytest.raises(RenderError, match="'run'.*did not show its results"):
        session._settle_app()
    assert page.reloads == 0, "a reload restarts the race it is waiting out"


def test_results_are_judged_by_the_dashboard_tile_not_by_any_tab():
    """Every tab is in the page at once. The first version of this check
    matched "DNA Sequences Analyzed" on the hidden Organisms tab and let a
    dashboard still on STANDBY through."""
    from scripts.video.recorder import _RESULTS_SHOWN_JS

    assert "#dashboard-sequences-count" in _RESULTS_SHOWN_JS
    assert "SEQUENCES ANALYZED" not in _RESULTS_SHOWN_JS


def test_the_app_is_kept_out_of_the_real_home(tmp_path):
    """A render must leave nothing in the operator's home folder.

    The app keeps genomes under ``~/.nanometa`` and a project under
    ``~/nanometa-projects``; an imported watchlist landed there on the first
    recording that used the import control.
    """
    from scripts.video.appserver import app_env

    env = app_env(tmp_path / "apphome")
    for key in ("HOME", "NANOMETA_DATA_DIR", "NANOMETA_PROJECT_DIR"):
        assert str(tmp_path / "apphome") in env[key], key
    assert env["PYTHONPATH"]


def test_each_recording_starts_from_a_clean_app_home(tmp_path):
    """The app remembers toggles and its last session between starts; a
    recording that inherits them shows whatever the previous one left."""
    from scripts.video.appserver import fresh_home

    stale = tmp_path / ".app-run" / "project" / ".nanometa" / "watchlist_toggle_state.yaml"
    stale.parent.mkdir(parents=True)
    stale.write_text("left over")
    home = fresh_home(tmp_path, "run")
    assert home == tmp_path / ".app-run"
    assert home.is_dir() and not stale.exists()


def test_app_config_without_results_is_a_fresh_install(tmp_path):
    from scripts.video.appserver import app_config

    config = app_config(None, ("cdc_bioterrorism",), tmp_path / "data")
    assert "results_output_directory" not in config


def test_terminal_commands_run_in_a_scratch_home(tmp_path, monkeypatch):
    """`nanometa-prepare doctor` creates ~/.nanometa; a render must not."""
    from scripts.video.recorder import run_command, terminal_env

    monkeypatch.setenv("NMV_TERMINAL_PATH", "/opt/demo-env/bin")
    env = terminal_env(tmp_path / "home")
    assert env["HOME"] == str(tmp_path / "home")
    assert str(tmp_path / "home") in env["NANOMETA_DATA_DIR"]
    assert "/opt/demo-env/bin" in env["PATH"].split(":")
    out = run_command("echo home=$HOME && pwd", cwd=tmp_path, home=tmp_path / "home")
    assert f"home={tmp_path / 'home'}" in out
    assert str(tmp_path) in out


def test_a_failing_terminal_command_stops_the_render(tmp_path):
    """A command that fails on camera is not something to narrate over."""
    from scripts.video.appserver import RenderError
    from scripts.video.recorder import run_command

    with pytest.raises(RenderError, match="(?s)exit 3.*went-wrong"):
        # The output is assembled by the shell, so it is not in the command.
        run_command("printf 'went-%s\\n' wrong; exit 3", cwd=tmp_path,
                    home=tmp_path / "home")


# -- final review, fix pass ---------------------------------------------------

def test_a_work_folder_that_holds_other_things_is_refused(tmp_path, monkeypatch):
    """A render wipes folders named `run`, `home`, `fresh` under its work
    folder. Pointed at a home folder it would have deleted ~/run."""
    from scripts.video import REPO_ROOT
    from scripts.video.appserver import RenderError
    from scripts.video.recorder import claim_work_dir

    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    (tmp_path / "me").mkdir()
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "run").mkdir()
    for bad in (Path("/"), tmp_path / "me", REPO_ROOT, tmp_path / "busy"):
        with pytest.raises(RenderError, match="work folder"):
            claim_work_dir(bad)
    assert (tmp_path / "busy" / "run").is_dir()


def test_a_new_or_previously_used_work_folder_is_accepted(tmp_path):
    from scripts.video.recorder import WORK_MARKER, claim_work_dir

    fresh = claim_work_dir(tmp_path / "new" / "work")
    assert (fresh / WORK_MARKER).is_file()
    (fresh / "run").mkdir()
    assert claim_work_dir(fresh) == fresh        # ours: the marker says so


class _Recorder:
    """A stand-in page that records where text was looked for."""

    def __init__(self, name="page", log=None, visible=True, on_target=True):
        self.name, self.log = name, log if log is not None else []
        self.visible, self.on_target = visible, on_target
        self.mouse = self.keyboard = self

    def locator(self, selector):
        self.log.append((self.name, "locator", selector))
        return _Recorder("body" if selector == "body" else selector, self.log,
                         self.visible, self.on_target)

    def _found(self, kind, *args, **kwargs):
        self.log.append((self.name, kind, args[-1] if args else kwargs.get("name")))
        return _Recorder(f"{self.name}>{kind}", self.log, self.visible, self.on_target)

    def get_by_text(self, text):
        return self._found("text", text)

    def get_by_role(self, role, name=None):
        return self._found("role", name)

    def count(self):
        return 1

    def nth(self, _i):
        return self

    @property
    def first(self):
        return self

    def is_visible(self):
        return self.visible

    def wait_for(self, **_k):
        return None

    def scroll_into_view_if_needed(self, **_k):
        return None

    def bounding_box(self):
        return {"x": 10, "y": 10, "width": 20, "height": 20}

    def evaluate(self, *_a, **_k):
        return self.on_target

    def move(self, *a, **k):
        self.log.append(("mouse", "move", a[:2]))

    def click(self, *a, **k):
        self.log.append(("mouse", "click", a[:2]))

    def press(self, key):
        self.log.append(("keyboard", "press", key))

    def type(self, text, **_k):
        self.log.append(("keyboard", "type", text))

    def wait_for_timeout(self, _ms):
        return None


def test_text_is_looked_for_in_the_app_not_in_the_caption():
    """The caption and the last card sit beside <body>. Searching the whole
    page let `wait_for: "Readiness Checklist"` succeed on a caption that
    contained those words, with the app showing nothing of the kind."""
    from scripts.video.recorder import _locate

    page = _Recorder()
    _locate(page, "Readiness Checklist")
    searches = [entry for entry in page.log if entry[1] in ("text", "role")]
    assert searches and all(where.startswith("body") for where, _k, _v in searches)


def test_a_click_on_a_covered_element_stops_the_render():
    """A click that lands on a toast or a backdrop used to pass unnoticed."""
    from scripts.video.appserver import RenderError
    from scripts.video.recorder import _click

    page = _Recorder(on_target=False)
    with pytest.raises(RenderError, match="covered"):
        _click(page, {"css": "#apply-config-button"})
    assert ("mouse", "click", (20.0, 20.0)) not in page.log


def test_a_click_on_a_clear_element_goes_through():
    from scripts.video.recorder import _click

    page = _Recorder(on_target=True)
    _click(page, {"css": "#apply-config-button"})
    assert ("mouse", "click", (20.0, 20.0)) in page.log


def test_replacing_text_selects_all_on_any_platform():
    """Control+A does nothing in Chromium on macOS."""
    from types import SimpleNamespace

    from scripts.video.recorder import _browser_step

    page = _Recorder()
    _browser_step(SimpleNamespace(page=page),
                  {"type": {"into": {"css": "#name"}, "text": "x", "replace": True}})
    assert ("keyboard", "press", "ControlOrMeta+a") in page.log


def test_a_browser_that_will_not_start_is_one_line(tmp_path):
    """Review focus 3: the usual cause is a missing or mismatched browser."""
    from scripts.video.appserver import RenderError
    from scripts.video.recorder import launch_browser

    class _Chromium:
        def launch(self, **_k):
            raise RuntimeError("Executable doesn't exist at /x/chrome\nlong box ...")

    with pytest.raises(RenderError, match="playwright install chromium"):
        launch_browser(SimpleNamespaceLike(chromium=_Chromium()))


class SimpleNamespaceLike:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def test_a_failed_command_keeps_what_it_printed(tmp_path):
    """The step wrapper used to keep only the first line of an error, which
    for a failed command is the command itself, not its output."""
    from types import SimpleNamespace

    from scripts.video.appserver import RenderError
    from scripts.video.recorder import _guarded, run_command

    session = SimpleNamespace(story=_story(tmp_path))

    def runner(_session, _step):
        run_command("printf 'FA%s\\n' IL-nextflow; exit 1", cwd=tmp_path,
                    home=tmp_path / "home")

    with pytest.raises(RenderError) as caught:
        _guarded(session, 2, {"run": "doctor"}, runner)
    assert "FAIL-nextflow" in str(caught.value)


def test_staged_output_in_a_terminal_is_labelled():
    """Commands run in a staged folder show simulated material too."""
    from scripts.video.recorder import shows_staged_data
    from scripts.video.storyboard import Scene

    def scene(kind, dataset):
        return Scene(kind=kind, caption="c", steps=(), dataset=dataset,
                     card=None, seconds=None)

    assert shows_staged_data(scene("browser", "run")) is True
    assert shows_staged_data(scene("terminal", "fresh")) is True
    assert shows_staged_data(scene("terminal", None)) is False


def test_terminal_commands_prefer_the_named_installation(tmp_path, monkeypatch):
    """NMV_TERMINAL_PATH names the installation to show; it must win over a
    copy that happens to be installed beside the recorder."""
    import sys

    from scripts.video.recorder import terminal_env

    monkeypatch.setenv("NMV_TERMINAL_PATH", "/opt/demo-env/bin")
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", "/real/project")
    env = terminal_env(tmp_path / "home")
    parts = env["PATH"].split(":")
    assert parts.index("/opt/demo-env/bin") < parts.index(str(Path(sys.executable).parent))
    assert env["NANOMETA_PROJECT_DIR"].startswith(str(tmp_path / "home"))


def test_work_placeholder_is_replaced_in_step_text(tmp_path):
    from scripts.video.recorder import expand

    assert expand("{work}/fresh/kraken2_db", tmp_path) == f"{tmp_path}/fresh/kraken2_db"
    assert expand({"into": {"css": "#a"}, "text": "{work}/x"}, tmp_path)["text"] == f"{tmp_path}/x"
    assert expand(5, tmp_path) == 5


class _Polling:
    """A page whose app polls after a given number of waits."""

    def __init__(self, polls, polls_after):
        self.polls, self.polls_after, self.waits = polls, polls_after, 0

    def wait_for_timeout(self, _ms):
        self.waits += 1
        if self.waits == self.polls_after:
            self.polls.append(self.waits)


def test_after_poll_waits_for_the_apps_next_poll():
    """A tab opened just before the app polls can lose its first draw (the
    Taxonomy chart stayed blank, twice out of twice, when opened 4.6 s after
    a poll). The step holds until just after the next one."""
    from types import SimpleNamespace

    from scripts.video.recorder import _after_poll

    polls = [1.0]
    page = _Polling(polls, polls_after=3)
    _after_poll(SimpleNamespace(page=page, polls=polls), 0.5)
    assert len(polls) == 2
    assert page.waits == 4            # three to see the poll, one more after it


def test_after_poll_gives_up_when_the_app_never_polls():
    from types import SimpleNamespace

    from scripts.video import recorder
    from scripts.video.appserver import RenderError

    page = _Polling([], polls_after=10**9)
    with pytest.raises(RenderError, match="did not poll"):
        recorder._after_poll(SimpleNamespace(page=page, polls=[]), 0.5, timeout_s=0.05)
