# Videos

One advertising video and six instruction videos of Nanometa Live. Each is
recorded from a storyboard in `storyboards/`: a script drives the real
application in a browser and records it, so a video is re-made with one
command when the interface changes.

| Storyboard | What it shows | Length |
|------------|---------------|--------|
| `advert_sample_to_verdict` | A simulated run from the first reads to a verdict, its confirmation and the exported report | about 88 s |
| `howto_1_install_and_check` | Installing, and checking the installation | about 90 s |
| `howto_2_configure_and_start` | The two required folders, Apply, the readiness checklist | about 135 s |
| `howto_3_read_the_verdict` | The main states of the verdict banner and what each claims | about 140 s |
| `howto_4_manage_watchlists` | Pre-built lists, per-organism switches, importing a list | about 115 s |
| `howto_5_confirm_a_detection` | Confirmed, Partial and Low Confidence; genome coverage | about 120 s |
| `howto_6_prepare_an_offline_laptop` | The Deployment tab; export, verify and import | about 100 s |

`smoke` is a 25-second test of the recorder itself.

## Rendering

```bash
pip install playwright==1.63.0 && playwright install chromium   # once
python -m scripts.video list
python -m scripts.video check                  # validate every storyboard
python -m scripts.video render videos/storyboards/howto_3_read_the_verdict.yaml
```

This writes `videos/out/<name>.mp4` (1920x1080, H.264, no sound), a captions
file `<name>.vtt` and a poster frame `<name>.png`. `videos/out/` is not
committed. ffmpeg must be installed. A render takes two to nine minutes, and
its length varies by a few seconds from run to run; the advert is kept close
to its 90-second limit, so render it again if it comes out over.

Two storyboards run real commands in a terminal (`howto_1`, `howto_6`), so
they need Nanometa Live installed the way the video describes. Name that
environment's `bin` folder when rendering:

```bash
NMV_TERMINAL_PATH=/path/to/envs/nanometa_live_env/bin \
  python -m scripts.video render videos/storyboards/howto_1_install_and_check.yaml
```

Both also need a nanometanf checkout beside this repository, or at the path
in `NMV_PIPELINE`.

The recorded application and the terminal commands get a scratch home in the
work folder, `/tmp/nanometa-demo/` unless `--work` names another. Nothing is
written to your own home folder. A render deletes and rebuilds folders inside
its work folder, so it refuses one that already holds anything it did not put
there (and your home folder, this repository, and `/`). Write `{work}` in a
storyboard where a path inside the work folder is typed or opened.

A `run` step executes its command for real, with your own permissions.
Storyboards are code: read one before rendering it.

## Three rules

1. **The application is never altered for the camera.** Nothing it draws is
   hidden, restyled or rewritten. Zooming in on part of the page is allowed.
   One thing happens off camera: on a results folder, the first-run welcome
   panel is closed with its own button before the page is shown.
2. **Simulated data says so.** A "Simulated data" label is on screen
   whenever staged results are.
3. **Nothing is shown running that is not running.** The application is
   recorded as a viewer of staged results. No video shows a run starting.

## Editing a storyboard

A storyboard is a list of scenes. Change a caption or a wait, run `check`,
then `render`.

```yaml
name: howto_3_read_the_verdict        # must match the file name
title: Reading the verdict
kind: instruction                     # advert: 60-90 s; instruction: 80-190 s
watchlists: [cdc_bioterrorism]        # built-in lists to load
datasets:
  clear: all_clear                    # a name for the scenes, and a staged dataset
  detection: {recipe: detection_run, step: 3}
  unscreened: {recipe: all_clear, watchlists: []}
scenes:
  - card: {title: "Reading the verdict", subtitle: "What the banner says"}
    seconds: 5.5
  - browser: clear                    # show this dataset in the dashboard
    caption: "The banner is the result for the whole run."
    steps:
      - zoom: {css: "#dashboard-verdict-banner"}
      - wait: 6
  - terminal: true                    # or a dataset name, to run in its folder
    caption: "Check the installation."
    steps:
      - run: "nanometa-prepare doctor"
      - wait: 6
```

**Scenes.** `card` (a title card, with `seconds`), `browser` (the dashboard
on a dataset) or `terminal`. Put a card before the first scene on each
dataset: the page loads behind it.

**Browser steps.**

| Step | Does |
|------|------|
| `wait: 5` | Holds for five seconds |
| `caption: "..."` | Replaces the caption |
| `tab: Validation` | Opens a tab |
| `click: "View Report"` | Clicks the element with that text |
| `hover: "..."` | Moves the pointer there |
| `type: {into: {css: "#id"}, text: "...", replace: true}` | Types into a field |
| `select: {from: {css: "#id"}, option: "barcode01"}` | Picks from a drop-down list |
| `upload: {into: {css: "#id"}, file: "examples/x.yaml"}` | Chooses a file |
| `press: Tab` | Presses a key |
| `scroll: "..."` / `scroll: top` | Scrolls to an element, or to the top |
| `zoom: "..."` / `zoom: off` | Moves the camera in on an element, or back out |
| `wait_for: "..."` | Waits until that text is on the page |
| `advance: 3` | Moves the staged dataset to a later step |
| `after_poll: 0.4` | Holds until just after the application's next poll |
| `goto: "file:///..."` | Opens a file the application wrote |

Where a step names something on the page, give its visible text, or
`{css: "#element-id"}`. `zoom` also takes `{text: "...", scale: 1.4}`.
Text is matched loosely (any case, part of a longer text), so wait for a
verdict on the banner itself, not on the page, whose status key always
contains "All Clear" and "Action Required":
`wait_for: {css: "#dashboard-verdict-banner:has-text('ALL CLEAR')"}`.
A click that would land on something covering its target stops the render.
Zoom out before opening a dialog: dialogs are drawn over the page and do not
move with the camera.

**Terminal steps.** `run` types a command and runs it for real; a command
that fails stops the render. `show` types a command without running it, for
one too slow to record. `note` prints a comment line. `wait` and `caption`
work as above.

**Reading time.** A caption must stay up for 1.5 seconds plus 0.06 seconds
per character. `check` reports every caption or card that is too short, with
the time it needs.

**Datasets** (`scripts/video/datasets.py`):

| Recipe | Content |
|--------|---------|
| `detection_run` | Six barcodes in four steps; *F. tularensis* appears in barcode03, then barcode05; confirmation results at the last step |
| `all_clear` | Six barcodes, background flora only |
| `too_shallow` | Two barcodes, six reads in total |
| `negative_control` | *B. anthracis* in barcode02 and in a control named `NTC` |
| `confirmation` | Five barcodes with confirmed, partial and low-confidence results |
| `before_first_run` | A sequencing folder and a stand-in database, nothing analysed; the application starts as a new installation |

**A chart that stays blank.** The application polls every five seconds. A
tab whose content is slow to draw (the Taxonomy chart) can lose its first
draw if it is opened just before a poll, and then stays blank for up to two
minutes. Put `after_poll: 0.4` before such a `tab` step. It costs up to five
seconds on screen.

## When a render fails

The message names the storyboard, the scene number and the step, and the
page as it was is saved to `/tmp/nanometa-demo/.video/<name>/failure.png`.
The usual cause is an interface change: a button renamed or an element id
gone. Fix the step and render again.

A render stops, instead of recording, if the dashboard has not shown its
results 150 seconds after opening. The application can take up to two
minutes to draw existing results on a newly opened page.

## What these videos do not show

A real pipeline run, a real sequencer, or a real database. Those need a
machine with Nextflow, a Kraken2 database and the simulator; the storyboards
are written so the same scenes can be recorded against one later.
