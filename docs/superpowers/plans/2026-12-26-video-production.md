# Scripted Videos Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Render one advertising video and six instruction videos of Nanometa Live from plain-text storyboards with one command each.

**Architecture:** A storyboard (YAML) names staged datasets and a list of scenes. The renderer builds the datasets, boots the real app in viewer mode against them, drives it in headless Chromium while Playwright records, and draws captions, cards, pointer, zoom and the "Simulated data" label through an overlay injected beside the app's own content. ffmpeg converts the recording to MP4; a captions file and poster frame are written from the recorded timeline.

**Tech Stack:** Python 3.11+, PyYAML, Playwright for Python (`playwright==1.63.0` here, matching the installed browser), system ffmpeg, the app's own loaders for dataset tests.

**Spec:** `docs/superpowers/specs/2026-12-26-video-production-design.md`

## Global Constraints

- No page element of the app is hidden, restyled or rewritten. The overlay lives outside `<body>`; zoom is a CSS transform on `<body>` only.
- "Simulated data" is on screen whenever a staged dataset is visible.
- No scene shows a run starting or running. The app runs in viewer mode.
- Advert 60-90 s; instruction 110-190 s. Captions on screen, no audio.
- 1920x1080, 25 fps, H.264 MP4 (`yuv420p`, `+faststart`).
- Renders go to `videos/out/`, which is git-ignored. Work files go to `/tmp/nanometa-demo/`.
- CI needs neither a browser nor ffmpeg: tests import `playwright` nowhere at module level.
- New code lives in `scripts/video/`; nothing under `nanometa_live/` changes.
- Commit messages end with the session trailers used on this branch.

## Review Focus

1. A step names a tab, text or selector the interface no longer has: the render must stop and name the storyboard, scene number and step, not write a video with a missing action. (Task 3)
2. The app does not come up, or the port is taken: a clear error with the tail of the app log, and the app process is always terminated. (Task 3)
3. Playwright or ffmpeg is missing: one line naming what to install, not a traceback. (Task 4)
4. A caption is too long to read in the time its scene lasts: caught when the storyboard is loaded. (Task 1)
5. Staged files are read inside the loader's one-second stability window and the page shows nothing: every write is back-dated. (Task 2)

---

## File structure

| File | Responsibility |
|------|----------------|
| `scripts/video/__init__.py` | package marker, `REPO_ROOT`, `OUT_DIR`, `WORK_DIR` |
| `scripts/video/storyboard.py` | dataclasses, YAML loading, validation |
| `scripts/video/datasets.py` | named staged datasets and their steps |
| `scripts/video/appserver.py` | boot and stop the app against a dataset |
| `scripts/video/overlay.js` | captions, cards, pointer, label, zoom |
| `scripts/video/terminal.html` | terminal page for terminal scenes |
| `scripts/video/recorder.py` | run a storyboard in the browser, return a timeline |
| `scripts/video/export.py` | timeline to VTT, ffmpeg command, poster |
| `scripts/video/__main__.py` | `python -m scripts.video render|check|list` |
| `videos/storyboards/*.yaml` | the seven storyboards |
| `videos/README.md` | how to render and how to edit a storyboard |
| `tests/test_video_storyboards.py` | storyboard validation, incl. every file in the repo |
| `tests/test_video_datasets.py` | dataset recipes read through the real loaders |
| `tests/test_video_export.py` | VTT, ffmpeg command, duration check |

---

### Task 1: Storyboard model and validation

**Files:** Create `scripts/video/__init__.py`, `scripts/video/storyboard.py`. Test `tests/test_video_storyboards.py`.

**Interfaces — produces:**

```python
KINDS = {"advert": (60, 90), "instruction": (110, 190)}   # seconds
STEP_KEYS = {"tab", "click", "hover", "type", "upload", "press", "scroll",
             "zoom", "wait", "wait_for", "advance", "caption", "goto"}
TERMINAL_STEP_KEYS = {"run", "show", "note", "wait", "caption"}

@dataclass(frozen=True)
class Scene:
    kind: str                 # "card" | "browser" | "terminal"
    caption: str              # "" allowed for cards only
    steps: tuple[dict, ...]   # each dict has exactly one key
    dataset: str | None       # browser scenes: an alias in Storyboard.datasets
    card: dict | None         # {"title": str, "subtitle": str}
    seconds: float | None     # cards only

@dataclass(frozen=True)
class Storyboard:
    name: str; title: str; kind: str
    datasets: dict[str, str]        # alias -> recipe name
    watchlists: tuple[str, ...]     # built-in watchlist ids; () = none loaded
    scenes: tuple[Scene, ...]
    path: Path

class StoryboardError(ValueError): ...
def load_storyboard(path: Path) -> Storyboard
def min_caption_seconds(text: str) -> float      # 1.5 + 0.06 * len(text)
def scene_floor_seconds(scene: Scene) -> float   # sum of wait steps, or seconds
```

A target (the value of `click`, `hover`, `scroll`, `zoom`, `wait_for`) is a string (visible text) or `{"css": str}`; `zoom: off` resets. `type` is `{"into": target, "text": str}`; `upload` is `{"into": target, "file": repo-relative path}`.

- [ ] **Step 1: failing tests** — in `tests/test_video_storyboards.py`, each writing a YAML to `tmp_path` and calling `load_storyboard`:
  - `test_minimal_storyboard_loads`: one card (4 s) and one browser scene; asserts `name`, `kind`, `len(scenes) == 2`, `scenes[1].dataset == "run"`.
  - `test_name_must_match_file_stem` raises `StoryboardError` matching `"file name"`.
  - `test_unknown_kind`, `test_unknown_step_key`, `test_step_with_two_keys`, `test_browser_scene_needs_caption`, `test_unknown_dataset_alias`, `test_unknown_recipe` (recipe names come from `datasets.RECIPES`), `test_upload_file_must_exist`: each raises `StoryboardError` whose message contains the scene number (1-based).
  - `test_caption_longer_than_scene_is_rejected`: a 200-character caption on a scene whose waits sum to 2 s raises, message contains `"too long to read"`.
  - `test_every_repo_storyboard_is_valid`: parametrised over `videos/storyboards/*.yaml`; skips when the folder is empty.
- [ ] **Step 2:** run `pytest tests/test_video_storyboards.py -o addopts="" -q`; expect import errors.
- [ ] **Step 3:** implement. Validation errors read `"<file>: scene <n>: <problem>"`.
- [ ] **Step 4:** tests pass.
- [ ] **Step 5:** commit `feat(video): storyboard format and validation`.

### Task 2: Staged datasets

**Files:** Create `scripts/video/datasets.py`. Test `tests/test_video_datasets.py`.

**Interfaces — produces:**

```python
RECIPES: dict[str, Recipe]     # keys below
@dataclass
class StagedDataset:
    name: str; root: Path; step: int; steps: int
    def advance(self, to: int | None = None) -> int   # writes that step, back-dated 5 s
def build(name: str, work_dir: Path) -> StagedDataset  # wipes work_dir/name, writes step 0
```

Recipes (all `by_barcode`, deterministic, no `random` without a fixed seed):

| Name | Content |
|------|---------|
| `detection_run` | 6 barcodes, 4 steps. Step 0: background flora only, ~2,000 reads per barcode. Steps 1-3: reads grow to ~60,000 per barcode; *Francisella tularensis* (taxid 263) appears in barcode03 at step 1 (12 reads), 240 at step 2, 1,840 at step 3, and in barcode05 at step 3 (310 reads). Step 3 also writes BLAST and minimap2 confirmation files for both. |
| `all_clear` | 6 barcodes, 1 step, background flora only, ~50,000 reads each. |
| `too_shallow` | 2 barcodes, 1 step, 6 reads in total. |
| `negative_control` | 4 barcodes, 1 step; *Bacillus anthracis* (1392) 2,100 reads in barcode02 and 6 reads in `NTC` . |
| `confirmation` | the five-barcode tree from `tests.validation.generate_synthetic_data.generate_all_synthetic_data`. |

Kraken2 reports are written as `kraken2/<sample>.cumulative.kraken2.report.txt` for multi-step recipes and `<sample>.kraken2.report.txt` otherwise; QC as `seqkit/<sample>.tsv`. Reuse the report-line and confirmation-file helpers in `tests/validation/generate_synthetic_data.py` rather than re-deriving formats.

- [ ] **Step 1: failing tests** (call `clear_all_loader_caches()` before each load):
  - `test_detection_run_grows`: at step 0 `load_kraken_data(root, "All Samples")` has no row with taxid 263; after `advance(3)` the row's `cumul_reads` is 2,150 and `get_classification_stats` total is larger than at step 0.
  - `test_detection_run_final_step_has_confirmation`: `get_validation_parser(root).get_validation_results()` contains a blast-class and a minimap2 result for `("barcode03", 263)`.
  - `test_all_clear_has_no_watched_organism`: with `cdc_bioterrorism` loaded into a fresh `WatchlistManager`, `check_organisms_split` returns no alerts.
  - `test_too_shallow_total_reads == 6`.
  - `test_negative_control_sample_is_recognised`: `is_negative_control("NTC", {})` and the report for `NTC` has 6 reads at 1392.
  - `test_files_are_backdated`: every file under the root has mtime at least 2 s old immediately after `build` and after `advance`.
  - `test_build_is_deterministic`: two builds give byte-identical trees.
- [ ] **Step 2:** run; fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** pass.
- [ ] **Step 5:** commit `feat(video): staged datasets for recordings`.

### Task 3: App server, overlay and recorder

**Files:** Create `scripts/video/appserver.py`, `overlay.js`, `terminal.html`, `recorder.py`. Test: add to `tests/test_video_export.py` only the pure pieces below; the browser path is verified by Task 4's smoke render.

**Interfaces — produces:**

```python
class RenderError(RuntimeError): ...
@contextmanager
def running_app(dataset: StagedDataset, watchlists: Sequence[str], work_dir: Path) -> Iterator[str]  # base URL
@dataclass(frozen=True)
class Cue: start: float; end: float; text: str          # seconds from video start
@dataclass
class Timeline: cues: list[Cue]; duration: float; raw_video: Path; poster_at: float
def record(story: Storyboard, work_dir: Path) -> Timeline
def describe_step(story: Storyboard, scene_no: int, step: dict) -> str   # "<name>: scene 3: click 'View Report'"
```

`running_app` writes a config with `results_output_directory`, `watchlist: {enabled: bool, builtin: [...], custom: []}`, `offline_mode: true`, `data_dir`, `update_interval_seconds: 5`, `idle_update_interval_seconds: 5`; starts `python -m nanometa_live.app --config ... --main_dir ... --port <free>` with `NANOMETA_DATA_DIR` set; waits up to 90 s; on failure raises `RenderError` with the last 3,000 characters of the app log; always terminates the process.

`overlay.js` is installed with `context.add_init_script` and exposes `window.__nmv` with `card(title, subtitle)`, `reveal()`, `caption(text)`, `label(on)`, `zoom(rect | null)`, `pointer(x, y)`, `click()`. Its root element is appended to `document.documentElement`, has `pointer-events: none`, and starts as an opaque cover so no half-loaded page is ever recorded. Zoom sets `transform` and `transform-origin` on `document.body` with a 600 ms transition and caps scale at 1.8.

Every step failure (timeout, no match) is re-raised as `RenderError(describe_step(...) + ": " + reason)`. Element waits time out at 15 s.

- [ ] **Step 1: failing tests** — `test_describe_step_names_storyboard_scene_and_step`; `test_app_config_for_no_watchlists_disables_watchlist` (pure helper `app_config(root, watchlists, data_dir) -> dict`).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass.
- [ ] **Step 5:** commit `feat(video): browser recorder with caption and zoom overlay`.

### Task 4: Export and command line

**Files:** Create `scripts/video/export.py`, `scripts/video/__main__.py`, `videos/storyboards/smoke.yaml`; modify `.gitignore` (`videos/out/`). Test `tests/test_video_export.py`.

**Interfaces — produces:**

```python
def to_vtt(cues: Sequence[Cue]) -> str
def ffmpeg_command(raw: Path, out: Path, trim_start: float) -> list[str]
def check_duration(kind: str, seconds: float) -> str | None      # None = within range
def require_tools() -> None      # RenderError naming the missing tool and its install line
def export(story: Storyboard, timeline: Timeline, out_dir: Path) -> dict[str, Path]  # mp4, vtt, png
```

CLI: `python -m scripts.video list`, `check [storyboard...]`, `render <storyboard> [--out DIR] [--work DIR] [--allow-duration]`. `render` exits 1 with a one-line message on `RenderError` or `StoryboardError`, and on a duration outside the kind's range unless `--allow-duration`.

- [ ] **Step 1: failing tests** — `test_vtt_format` (header `WEBVTT`, a cue `00:00:04.000 --> 00:00:09.500`, cues in order); `test_ffmpeg_command_is_h264_faststart` (contains `libx264`, `yuv420p`, `+faststart`, `-r 25`); `test_check_duration` (advert 75 -> None, 40 -> message containing `"60-90"`; instruction 150 -> None); `test_require_tools_names_missing_ffmpeg` (monkeypatch `shutil.which`).
- [ ] **Step 2:** fail. **Step 3:** implement. **Step 4:** pass.
- [ ] **Step 5: smoke render.** `smoke.yaml` (kind `advert`, one card, one browser scene on `all_clear`, one terminal scene running `python --version`). Run `python -m scripts.video render videos/storyboards/smoke.yaml --allow-duration`; expect three files in `videos/out/`; `ffprobe` reports h264 1920x1080; view three extracted frames and confirm the card, the caption with the "Simulated data" label, and the terminal output are each visible.
- [ ] **Step 6: failure-path check.** Temporarily point a `click` at text that does not exist; expect exit 1 and a message naming scene and step; revert.
- [ ] **Step 7:** commit `feat(video): export and command line`.

### Tasks 5-11: the seven storyboards

One task per storyboard, same cycle each: write the storyboard; `check`; `render`; extract a frame every 5 s and read them; fix timing, framing and wording; re-render until the duration is in range and every frame is legible; commit `feat(video): <name> storyboard`.

| Task | File | Datasets | Covers |
|------|------|----------|--------|
| 5 | `advert_sample_to_verdict.yaml` | `detection_run` | reads arrive (steps 0-3), verdict banner names organism and barcodes, organism card, confirmation, report view |
| 6 | `howto_3_read_the_verdict.yaml` | `detection_run`, `all_clear`, `too_shallow`, `negative_control` | every banner state and what it does and does not claim |
| 7 | `howto_4_manage_watchlists.yaml` | `all_clear` | enable and disable lists, expand, upload `examples/custom_watchlist.yaml`, download |
| 8 | `howto_5_confirm_a_detection.yaml` | `confirmation` | BLAST identity, coverage depth and breadth, what CONFIRMED and PARTIAL mean |
| 9 | `howto_2_configure_and_start.yaml` | `all_clear` | Configuration tab fields, Apply, readiness checklist; ends at the Start button |
| 10 | `howto_1_install_and_check.yaml` | none | terminal: environment file shown, `nanometa-prepare doctor` run for real, launch command |
| 11 | `howto_6_prepare_an_offline_laptop.yaml` | `all_clear` | Deployment tab, `nanometa-prepare verify --bundle` |

Task 6 is done first of the instruction videos because it exercises switching datasets inside one video.

### Task 12: Documentation

**Files:** Create `videos/README.md`; modify `CLAUDE.md` (a short "Videos" section under Documentation: where storyboards live, the render command, the three anti-goals), `CHANGELOG.md` (Unreleased / Added), `docs/developer-guide.md` only if it lists `scripts/`.

- [ ] Write; run the full suite (`pytest -n 4 -q -o addopts="" -p no:cacheprovider`) and `python scripts/check_code_size.py`; commit `docs: how to render and edit the videos`.
