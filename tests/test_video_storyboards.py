"""Storyboard format for the scripted videos (scripts/video).

A storyboard is edited by people who do not run the renderer, so a mistake
has to be caught when the file is loaded and named by scene number.
"""
from pathlib import Path

import pytest
import yaml

from scripts.video.storyboard import (
    StoryboardError,
    load_storyboard,
    min_caption_seconds,
    scene_floor_seconds,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_STORYBOARDS = sorted((REPO_ROOT / "videos" / "storyboards").glob("*.yaml"))


def _base() -> dict:
    return {
        "name": "demo",
        "title": "A demo",
        "kind": "advert",
        "datasets": {"run": "all_clear"},
        "scenes": [
            {"card": {"title": "Nanometa Live", "subtitle": "A demo"}, "seconds": 4},
            {
                "browser": "run",
                "caption": "The dashboard.",
                "steps": [{"tab": "Dashboard"}, {"wait": 4}],
            },
        ],
    }


def _write(tmp_path: Path, data: dict, stem: str = "demo") -> Path:
    path = tmp_path / f"{stem}.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_minimal_storyboard_loads(tmp_path):
    story = load_storyboard(_write(tmp_path, _base()))
    assert story.name == "demo"
    assert story.kind == "advert"
    assert len(story.scenes) == 2
    assert story.scenes[0].kind == "card"
    assert story.scenes[1].kind == "browser"
    assert story.scenes[1].dataset == "run"
    assert story.watchlists == ()


def test_name_must_match_file_stem(tmp_path):
    with pytest.raises(StoryboardError, match="file name"):
        load_storyboard(_write(tmp_path, _base(), stem="other"))


def test_unknown_kind(tmp_path):
    data = _base()
    data["kind"] = "trailer"
    with pytest.raises(StoryboardError, match="kind"):
        load_storyboard(_write(tmp_path, data))


def test_unknown_step_key(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].append({"teleport": "Dashboard"})
    with pytest.raises(StoryboardError, match=r"scene 2: .*teleport"):
        load_storyboard(_write(tmp_path, data))


def test_step_with_two_keys(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].append({"click": "A", "wait": 2})
    with pytest.raises(StoryboardError, match=r"scene 2: .*exactly one"):
        load_storyboard(_write(tmp_path, data))


def test_browser_scene_needs_caption(tmp_path):
    data = _base()
    del data["scenes"][1]["caption"]
    with pytest.raises(StoryboardError, match=r"scene 2: .*caption"):
        load_storyboard(_write(tmp_path, data))


def test_unknown_dataset_alias(tmp_path):
    data = _base()
    data["scenes"][1]["browser"] = "elsewhere"
    with pytest.raises(StoryboardError, match=r"scene 2: .*elsewhere"):
        load_storyboard(_write(tmp_path, data))


def test_unknown_recipe(tmp_path):
    data = _base()
    data["datasets"] = {"run": "no_such_recipe"}
    with pytest.raises(StoryboardError, match="no_such_recipe"):
        load_storyboard(_write(tmp_path, data))


def test_upload_file_must_exist(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].append(
        {"upload": {"into": {"css": "#u"}, "file": "examples/missing.yaml"}}
    )
    with pytest.raises(StoryboardError, match=r"scene 2: .*examples/missing.yaml"):
        load_storyboard(_write(tmp_path, data))


def test_caption_longer_than_scene_is_rejected(tmp_path):
    data = _base()
    data["scenes"][1]["caption"] = "word " * 40
    data["scenes"][1]["steps"] = [{"tab": "Dashboard"}, {"wait": 2}]
    with pytest.raises(StoryboardError, match=r"scene 2: .*too long to read"):
        load_storyboard(_write(tmp_path, data))


def test_mid_scene_caption_is_timed_from_where_it_appears(tmp_path):
    """A caption step restarts the reading clock for the waits after it."""
    data = _base()
    data["scenes"][1]["steps"] = [
        {"wait": 4},
        {"caption": "word " * 40},
        {"wait": 2},
    ]
    with pytest.raises(StoryboardError, match=r"scene 2: .*too long to read"):
        load_storyboard(_write(tmp_path, data))


def test_card_needs_seconds_and_title(tmp_path):
    data = _base()
    del data["scenes"][0]["seconds"]
    with pytest.raises(StoryboardError, match=r"scene 1: .*seconds"):
        load_storyboard(_write(tmp_path, data))


def test_terminal_scene_loads(tmp_path):
    data = _base()
    data["scenes"].append(
        {"terminal": True, "caption": "Check it.",
         "steps": [{"run": "python --version"}, {"wait": 3}]}
    )
    story = load_storyboard(_write(tmp_path, data))
    assert story.scenes[2].kind == "terminal"
    assert story.scenes[2].dataset is None


def test_terminal_scene_rejects_browser_steps(tmp_path):
    data = _base()
    data["scenes"].append(
        {"terminal": True, "caption": "Check it.", "steps": [{"tab": "Dashboard"}]}
    )
    with pytest.raises(StoryboardError, match=r"scene 3: .*tab"):
        load_storyboard(_write(tmp_path, data))


def test_min_caption_seconds_grows_with_length():
    assert min_caption_seconds("") == 0
    assert min_caption_seconds("x" * 50) == pytest.approx(1.5 + 0.06 * 50)


def test_scene_floor_counts_waits_and_the_time_steps_take(tmp_path):
    """A tab click or a zoom holds the caption up too, for a known time."""
    story = load_storyboard(_write(tmp_path, _base()))
    assert scene_floor_seconds(story.scenes[0]) == 4
    assert scene_floor_seconds(story.scenes[1]) == pytest.approx(4 + 0.9)


def test_a_caption_may_be_read_while_the_camera_moves(tmp_path):
    data = _base()
    data["scenes"][1]["caption"] = "x" * 60          # needs 5.1 s
    data["scenes"][1]["steps"] = [{"zoom": "ALL CLEAR"}, {"wait": 4.3}]
    assert load_storyboard(_write(tmp_path, data)).scenes[1].steps


@pytest.mark.parametrize(
    "path", REPO_STORYBOARDS, ids=[p.stem for p in REPO_STORYBOARDS]
)
def test_every_repo_storyboard_is_valid(path):
    story = load_storyboard(path)
    assert story.scenes, f"{path.name} has no scenes"


def test_card_footer_is_kept(tmp_path):
    data = _base()
    data["scenes"][0] = {
        "card": {"title": "Nanometa Live", "subtitle": "Open source",
                 "footer": "github.com/example"},
        "seconds": 5,
    }
    story = load_storyboard(_write(tmp_path, data))
    assert story.scenes[0].card["footer"] == "github.com/example"
    assert load_storyboard(_write(tmp_path, _base())).scenes[0].card["footer"] == ""


def test_zoom_takes_text_with_a_scale(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(
        0, {"zoom": {"text": "ALL CLEAR", "scale": 1.4}})
    story = load_storyboard(_write(tmp_path, data))
    assert story.scenes[1].steps[0]["zoom"]["scale"] == 1.4


def test_zoom_scale_must_be_a_sensible_number(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(
        0, {"zoom": {"css": "#x", "scale": 9}})
    with pytest.raises(StoryboardError, match=r"scene 2: .*scale"):
        load_storyboard(_write(tmp_path, data))


def test_a_dataset_may_set_its_own_watchlists(tmp_path):
    """One video can show a screened run and an unscreened one."""
    data = _base()
    data["watchlists"] = ["cdc_bioterrorism"]
    data["datasets"] = {
        "run": "all_clear",
        "unscreened": {"recipe": "all_clear", "watchlists": []},
    }
    story = load_storyboard(_write(tmp_path, data))
    assert story.datasets == {"run": "all_clear", "unscreened": "all_clear"}
    assert story.watchlists_for("run") == ("cdc_bioterrorism",)
    assert story.watchlists_for("unscreened") == ()


def test_a_dataset_mapping_needs_a_known_recipe(tmp_path):
    data = _base()
    data["datasets"] = {"run": {"recipe": "nope"}}
    with pytest.raises(StoryboardError, match="nope"):
        load_storyboard(_write(tmp_path, data))


def test_a_dataset_may_start_at_a_later_step(tmp_path):
    data = _base()
    data["datasets"] = {"run": {"recipe": "detection_run", "step": 3}}
    story = load_storyboard(_write(tmp_path, data))
    assert story.dataset_steps == {"run": 3}


def test_a_dataset_step_must_be_a_whole_number(tmp_path):
    data = _base()
    data["datasets"] = {"run": {"recipe": "detection_run", "step": "last"}}
    with pytest.raises(StoryboardError, match="step"):
        load_storyboard(_write(tmp_path, data))


def test_every_scene_problem_is_reported_at_once(tmp_path):
    """An author fixing a storyboard should not meet its mistakes one by one."""
    data = _base()
    data["scenes"][0]["seconds"] = 1                  # card too short
    del data["scenes"][1]["caption"]                  # no caption
    with pytest.raises(StoryboardError) as caught:
        load_storyboard(_write(tmp_path, data))
    message = str(caught.value)
    assert "scene 1:" in message and "scene 2:" in message


def test_select_step_picks_an_option_from_a_list(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(
        0, {"select": {"from": {"css": "#sample-selector"}, "option": "barcode01"}})
    story = load_storyboard(_write(tmp_path, data))
    assert story.scenes[1].steps[0]["select"]["option"] == "barcode01"


def test_select_step_needs_an_option(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(0, {"select": {"from": {"css": "#s"}}})
    with pytest.raises(StoryboardError, match=r"scene 2: .*select"):
        load_storyboard(_write(tmp_path, data))


def test_typing_time_counts_towards_reading_time():
    from scripts.video.storyboard import step_seconds

    short = step_seconds({"type": {"into": {"css": "#a"}, "text": "abc"}})
    long = step_seconds({"type": {"into": {"css": "#a"}, "text": "a" * 40}})
    assert long - short == pytest.approx(37 * 0.045)


def test_a_terminal_scene_may_run_in_a_dataset_folder(tmp_path):
    data = _base()
    data["datasets"]["fresh"] = "before_first_run"
    data["scenes"].append({"terminal": "fresh", "caption": "Check it.",
                           "steps": [{"run": "ls"}, {"wait": 3}]})
    story = load_storyboard(_write(tmp_path, data))
    assert story.scenes[2].kind == "terminal"
    assert story.scenes[2].dataset == "fresh"


def test_a_terminal_scene_cannot_name_an_unknown_dataset(tmp_path):
    data = _base()
    data["scenes"].append({"terminal": "nowhere", "caption": "Check it.",
                           "steps": [{"run": "ls"}, {"wait": 3}]})
    with pytest.raises(StoryboardError, match=r"scene 3: .*nowhere"):
        load_storyboard(_write(tmp_path, data))


# -- final review, fix pass ---------------------------------------------------

@pytest.mark.parametrize("alias", ["../escape", "/abs", "Run", "a b", ""])
def test_dataset_names_cannot_leave_the_work_folder(tmp_path, alias):
    """A dataset name becomes a folder that is wiped before each render."""
    data = _base()
    data["datasets"] = {alias: "all_clear"}
    data["scenes"][1]["browser"] = alias
    with pytest.raises(StoryboardError, match="dataset name"):
        load_storyboard(_write(tmp_path, data))


def test_watchlists_must_be_a_list(tmp_path):
    """`watchlists: cdc_bioterrorism` without brackets used to load the
    letters of the word as fifteen lists, i.e. none: an ALL CLEAR scene
    would then record NOT SCREENED."""
    data = _base()
    data["watchlists"] = "cdc_bioterrorism"
    with pytest.raises(StoryboardError, match="watchlists.*list"):
        load_storyboard(_write(tmp_path, data))


def test_watchlists_must_exist(tmp_path):
    data = _base()
    data["watchlists"] = ["cdc_bioterorism"]
    with pytest.raises(StoryboardError, match="cdc_bioterorism"):
        load_storyboard(_write(tmp_path, data))


def test_a_dataset_watchlist_must_exist_too(tmp_path):
    data = _base()
    data["datasets"] = {"run": {"recipe": "all_clear", "watchlists": ["nope"]}}
    with pytest.raises(StoryboardError, match="nope"):
        load_storyboard(_write(tmp_path, data))


def test_after_poll_step_is_accepted(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(0, {"after_poll": 0.5})
    assert load_storyboard(_write(tmp_path, data)).scenes[1].steps[0] == {"after_poll": 0.5}


def test_after_poll_needs_seconds(tmp_path):
    data = _base()
    data["scenes"][1]["steps"].insert(0, {"after_poll": "soon"})
    with pytest.raises(StoryboardError, match=r"scene 2: .*after_poll"):
        load_storyboard(_write(tmp_path, data))
