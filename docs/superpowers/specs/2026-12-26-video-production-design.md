# Advertising and instruction videos: design

Date: 2026-12-26. Approved in conversation the same day.

## Intent

Nanometa Live has three screenshots from June 2026 and no video. Two things
are wanted: something to show the tool (conferences, funders, the project
page) and something to train operators with. Both must stay current as the
interface changes, so they are generated from scripts in this repository
rather than filmed.

## Goals

- One advertising video, 60-90 seconds: a simulated run from reads arriving,
  to the verdict banner naming an organism and its barcodes, to confirmation
  and the exported report. Captions on screen, no voice, so it works muted.
- Six instruction videos, one task per video. Planned at 2-3 minutes each;
  as built they run about 90 to 145 seconds, because the two shortest
  (installing, the offline laptop) are complete at that length and were not
  padded. The length check accepts 80-190 seconds:
  1. Install and check
  2. Configure and start
  3. Read the verdict
  4. Manage watchlists
  5. Confirm a detection
  6. Prepare an offline laptop
- Every video is rendered by one command from a plain-text storyboard a
  non-programmer can edit (scene order, captions, timing).
- Re-rendering after an interface change needs no manual editing.

## Non-goals

- Lab or sequencer footage, and a human voiceover. A person adds those later
  if wanted; the captions file each render writes is the script for it.
- Footage of a real pipeline run. Version 1 records the real application
  against staged results. A real run needs Nextflow, a Kraken2 database and
  the simulator on one machine; the storyboards are written so the same
  scenes can later be recorded against one.
- Committing rendered video to git. Renders go to an ignored folder.

## Anti-goals

- A video must not show the tool doing something it did not do. No element
  of the page is hidden, restyled or rewritten for the camera. Zooming in on
  part of the page is framing and is allowed.
- Simulated data is labelled as simulated on screen for the whole time it is
  visible. This is a biothreat tool; an unlabelled anthrax detection in a
  video is not acceptable.
- No scene shows a run "starting" or "running" that is not running.

## Constraints

- The headless browser here records at about 1 Mbit/s VP8; static pages are
  sharp, fast motion is soft. Acceptable for version 1.
- The Python Playwright package must match the installed browser build
  (1.63.0 here).
- CI must not need a browser or ffmpeg.

## Approaches

1. **Scripted browser recording (chosen).** A script drives the real app in
   a headless browser and records the session. Captions, title cards, a
   visible pointer and zoom are drawn by an overlay in the same page, so the
   recording is the finished video and ffmpeg only converts the format.
   Cheap to re-render; honest by construction, because what is on screen is
   the running app.
2. **Screen-record by hand, edit in a video editor.** Best polish, and the
   only way to include lab footage, but every interface change means
   re-recording and re-editing, and nobody on the project is a video editor.
3. **Animated mock-ups (slides or motion graphics).** Looks slick and needs
   no running app, but it shows a drawing of the tool rather than the tool,
   which is the wrong trade for an instrument people must trust.

Chosen: 1, because the interface changes weekly and the material has to keep
up without anyone's time. 2 remains the route for a later lab-footage cut.

## Design

**Storyboards.** `videos/storyboards/<name>.yaml`: title, kind (advert or
instruction), the staged datasets it needs, and a list of scenes. A scene is
a title card, a browser scene (a list of steps: open a tab, click, type,
hover, zoom to an element, wait, advance the staged data) or a terminal
scene (commands typed and their output shown). Each scene carries its
caption text.

**Staged data.** A small library of named datasets built on the existing
mock-data generator: a detection run that arrives in batches, an all-clear
run, a too-shallow run, a run with a negative control, and a run with
confirmation results. The app runs in viewer mode against them with a
built-in watchlist loaded and a short polling interval.

**Recording.** One browser session per video at 1920x1080. An overlay layer
outside the app's own page content draws captions, cards, the pointer and
the "Simulated data" label, and applies zoom as a transform on the page, so
the app's own DOM is never edited.

**Terminal scenes.** A local page styled as a terminal. Commands marked
`run` are executed for real at render time and their real output is shown;
commands that cannot sensibly run during a render (a multi-minute install)
are typed and followed by a caption, never by invented output.

**Output.** `videos/out/<name>.mp4` (H.264), `<name>.vtt` (captions with
timings) and `<name>.png` (poster frame). The folder is git-ignored.

**Where the code lives.** `scripts/video/` (a small Python package: story
loading and validation, dataset staging, app start-up, recording, export)
and `videos/README.md` for the people who edit storyboards.

**Tests.** Every storyboard in the repository is loaded and validated in the
normal test suite (unknown step, missing caption, unknown dataset, a
duration outside the target for its kind). Caption timing and the dataset
recipes are unit-tested. Nothing in CI opens a browser.

## Calls made by the builder, not decided in conversation

- Tooling location, storyboard format and file names above.
- English captions only in version 1; the format allows a second language
  per caption.
- Video 2 ends at the Start button with staged data; video 5 shows reading
  pipeline confirmation results, not launching an on-demand check. Both of
  the omitted moments need a real run.
- Rendered files are delivered in the session, with release assets suggested
  as their home.
