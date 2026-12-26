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

    with pytest.raises(RenderError, match="exit 3.*boom"):
        run_command("echo boom; exit 3", cwd=tmp_path, home=tmp_path / "home")
