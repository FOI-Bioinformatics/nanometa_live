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
