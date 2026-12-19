"""Save the component catalogue at /v2/catalogue as images, for review.

    python scripts/capture_catalogue.py <base-url> <outdir>

For each theme (light, dark) it saves one PNG per catalogue entry, named by
the entry's id (``<outdir>/<theme>/<id>.png``; an id such as
``verdict-banner/action-required`` gives a subdirectory), and one full-page
PNG (``<outdir>/catalogue-<theme>.png``); then one PDF of the page in print
media, light theme (``<outdir>/catalogue-print.pdf``). The images are
material for an operator's review. They are not compared in CI: font
rendering differs between macOS and the Linux runner.

Needs Playwright with Chromium (``pip install 'nanometa_live[e2e]'`` and
``python -m playwright install chromium``) and a running server that serves
the built interface. Runs headless.
"""

import argparse
import json
import sys
from pathlib import Path

VIEWPORT = {"width": 1366, "height": 768}
SCHEME_KEY = "nanometa-color-scheme"     # frontend/src/theme/theme.ts
THEMES = ("light", "dark")


def _open(browser, base_url: str, scheme: str):
    context = browser.new_context(viewport=VIEWPORT, color_scheme=scheme)
    context.add_init_script(
        f"try {{ localStorage.setItem({json.dumps(SCHEME_KEY)}, "
        f"{json.dumps(scheme)}) }} catch (e) {{}}")
    page = context.new_page()
    page.goto(base_url.rstrip("/") + "/v2/catalogue")
    page.locator("article.nm-cat-entry").first.wait_for(timeout=30_000)
    page.evaluate("document.fonts.ready.then(() => true)")
    shown = page.evaluate(
        "document.documentElement.getAttribute('data-mantine-color-scheme')")
    if shown != scheme:
        raise RuntimeError(f"the catalogue is shown in the {shown} theme, "
                           f"not the {scheme} theme")
    return context, page


# The shell fills the window and the page scrolls inside it (shell.css). An
# entry taller than the window was then captured as a window's worth of the
# scrolled page, and a full-page screenshot held one window's height. The
# shell is let grow to the page's height before anything is captured. The
# examples notice, which stays in view while the page scrolls, is left at the
# top of the page, so that it is not drawn over the middle of a tall entry
# (every entry carries its own "Example" tag).
UNROLL = """() => {
    document.querySelector('.nm-shell').style.height = 'auto'
    document.querySelector('.nm-main').style.overflow = 'visible'
    document.querySelector('[data-catalogue-notice=top]').style.position = 'static'
}"""


def capture(base_url: str, outdir: Path) -> list:
    """Write the images and the PDF; return the paths written."""
    from playwright.sync_api import sync_playwright

    written = []
    outdir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for scheme in THEMES:
                context, page = _open(browser, base_url, scheme)
                try:
                    page.evaluate(UNROLL)
                    entries = page.locator("article.nm-cat-entry")
                    if entries.count() == 0:
                        raise RuntimeError("the catalogue shows no entries")
                    for i in range(entries.count()):
                        entry = entries.nth(i)
                        entry_id = entry.get_attribute("id")
                        if not entry_id:
                            raise RuntimeError(f"catalogue entry {i} has no id")
                        target = outdir / scheme / f"{entry_id}.png"
                        target.parent.mkdir(parents=True, exist_ok=True)
                        entry.screenshot(path=str(target), animations="disabled")
                        written.append(target)
                    full = outdir / f"catalogue-{scheme}.png"
                    page.screenshot(path=str(full), full_page=True,
                                    animations="disabled")
                    written.append(full)
                    if scheme == "light":
                        page.emulate_media(media="print")
                        pdf = outdir / "catalogue-print.pdf"
                        page.pdf(path=str(pdf), print_background=True,
                                 prefer_css_page_size=True)
                        written.append(pdf)
                finally:
                    context.close()
        finally:
            browser.close()
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("base_url", help="the server, e.g. http://127.0.0.1:8050")
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args(argv)
    written = capture(args.base_url, args.outdir)
    pngs = sum(1 for p in written if p.suffix == ".png")
    print(f"Wrote {pngs} PNG files and {len(written) - pngs} PDF to {args.outdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
