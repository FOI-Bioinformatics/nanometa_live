"""Turn a recording into the files people use: MP4, captions, poster."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Sequence

from scripts.video.appserver import RenderError
from scripts.video.recorder import Cue, Timeline
from scripts.video.storyboard import KINDS, Storyboard

FPS = 25


def require_tools() -> None:
    """Fail early, in one line, when a tool the render needs is missing."""
    if shutil.which("ffmpeg") is None:
        raise RenderError(
            "ffmpeg is not installed; install it (conda install -c "
            "conda-forge ffmpeg, or your system's package manager)"
        )
    if importlib.util.find_spec("playwright") is None:
        raise RenderError(
            "Playwright is not installed; run: pip install playwright && "
            "playwright install chromium"
        )


def _stamp(seconds: float) -> str:
    millis = max(0, round(seconds * 1000))
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def to_vtt(cues: Sequence[Cue]) -> str:
    """Captions with their timings, as WebVTT."""
    blocks = ["WEBVTT"]
    for cue in cues:
        if not cue.text or cue.end <= cue.start:
            continue
        blocks.append(f"{_stamp(cue.start)} --> {_stamp(cue.end)}\n{cue.text}")
    return "\n\n".join(blocks) + "\n"


def cut_filter(cuts: Sequence[tuple[float, float]]) -> str:
    """An ffmpeg filter that drops ``cuts`` and closes the gaps they leave."""
    chain = [f"fps={FPS}"]
    if cuts:
        dropped = "+".join(f"between(t,{start:.3f},{end:.3f})" for start, end in cuts)
        chain.append(f"select='not({dropped})'")
    chain.append(f"setpts=N/({FPS}*TB)")
    return ",".join(chain)


def ffmpeg_command(raw: Path, out: Path, cuts: Sequence[tuple[float, float]],
                   duration: float) -> list[str]:
    return [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(raw),
        "-vf", cut_filter(cuts), "-t", f"{duration:.3f}",
        "-r", str(FPS), "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out),
    ]


def check_duration(kind: str, seconds: float) -> Optional[str]:
    """None when the length suits the kind, otherwise what is wrong."""
    low, high = KINDS[kind]
    if low <= seconds <= high:
        return None
    return (f"runs {seconds:.0f} s; a video of kind '{kind}' should run "
            f"{low}-{high} s")


def _run(command: list[str]) -> None:
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise RenderError(f"ffmpeg failed: {done.stderr.strip()[-600:]}")


def export(story: Storyboard, timeline: Timeline, out_dir: Path) -> dict[str, Path]:
    """Write ``<name>.mp4``, ``<name>.vtt`` and ``<name>.png`` to ``out_dir``."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {ext: out_dir / f"{story.name}.{ext}" for ext in ("mp4", "vtt", "png")}
    _run(ffmpeg_command(timeline.raw_video, paths["mp4"],
                        timeline.cuts, timeline.duration))
    paths["vtt"].write_text(to_vtt(timeline.cues))
    _run(["ffmpeg", "-y", "-loglevel", "error", "-ss",
          f"{timeline.poster_at:.3f}", "-i", str(paths["mp4"]),
          "-frames:v", "1", str(paths["png"])])
    return paths
