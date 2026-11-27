"""A built wheel must contain every asset the app serves.

Round 2 vendored Bootstrap and its icon font into ``app/assets/`` so an
air-gapped dashboard would not reach a CDN. But ``pyproject.toml`` declared
``app/assets/*``, and setuptools package-data globs are not recursive: the
five files directly under ``assets/`` shipped and ``assets/fonts/`` did not.

So a pip-installed nanometa_live had ``01-bootstrap-icons.css``, whose
``@font-face`` points at ``fonts/bootstrap-icons.woff2``, and no such file.
Every ``bi-*`` glyph rendered as a missing-glyph box -- including the icons
on the offline-mode banner the vendoring existed to protect. Silently: the
CSS loads fine, only the font 404s.

This could not reproduce in development. The editable install every
developer and every CI job uses resolves assets from the source tree, where
the fonts are present. It appears only on the real install -- which is how a
field machine receives the software.

So this test builds an actual wheel and looks inside it. Asserting on the
glob string would not have caught the original defect, because the glob was
exactly what everyone had already read and believed.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import zipfile

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.slow]

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

#: Assets the app cannot render correctly without. The fonts are the ones
#: that were missing; the CSS files are here so a future packaging change
#: cannot drop them either.
REQUIRED_ASSETS = (
    "app/assets/00-bootstrap.min.css",
    "app/assets/01-bootstrap-icons.css",
    "app/assets/styles.css",
    "app/assets/fonts/bootstrap-icons.woff2",
    "app/assets/fonts/bootstrap-icons.woff",
)


_WHEEL_DIST = "nanometa_live/web/dist/"


def dist_drift(wheel_names, dist):
    """(extra, missing): paths under web/dist in the wheel vs files of the build."""
    in_wheel = {n[len(_WHEEL_DIST):] for n in wheel_names
                if n.startswith(_WHEEL_DIST) and not n.endswith("/")}
    built = {f.relative_to(dist).as_posix()
             for f in pathlib.Path(dist).rglob("*") if f.is_file()}
    return sorted(in_wheel - built), sorted(built - in_wheel)


@pytest.fixture(scope="module")
def wheel_contents(tmp_path_factory):
    """Build a wheel and return the set of paths inside it."""
    try:
        import build  # noqa: F401
    except ImportError:
        pytest.skip("the 'build' package is required to inspect a real wheel")

    outdir = tmp_path_factory.mktemp("wheel")
    result = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "-o", str(outdir)],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if result.returncode != 0:
        pytest.skip(f"wheel build failed in this environment:\n{result.stderr[-2000:]}")

    wheels = list(outdir.glob("*.whl"))
    assert wheels, "the build produced no wheel"
    with zipfile.ZipFile(wheels[0]) as zf:
        return set(zf.namelist())


class TestVendoredAssetsAreShipped:
    @pytest.mark.parametrize("asset", REQUIRED_ASSETS)
    def test_asset_is_in_the_wheel(self, wheel_contents, asset):
        expected = f"nanometa_live/{asset}"
        assert expected in wheel_contents, (
            f"{asset} is missing from the built wheel. A pip install will "
            f"serve a dashboard without it; for the icon fonts that means "
            f"every bi-* glyph renders as a missing-glyph box, including the "
            f"offline-mode banner icons."
        )

    def test_the_icon_css_never_ships_without_its_font(self, wheel_contents):
        """State the coupling directly, since that is what actually broke.

        The CSS shipping alone is worse than neither shipping: the page looks
        styled and its icons are silently blank.
        """
        css = "nanometa_live/app/assets/01-bootstrap-icons.css"
        font = "nanometa_live/app/assets/fonts/bootstrap-icons.woff2"

        if css in wheel_contents:
            assert font in wheel_contents, (
                "the icon stylesheet ships without the font it references"
            )


class TestFrontendBuild:
    """The built interface (nanometa_live/web/dist) ships in the wheel.

    package-data globs are not recursive, so web/dist/* alone would drop
    web/dist/assets/*, which holds the scripts, styles and fonts.
    """

    def test_both_globs_are_listed(self):
        import tomllib
        data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())[
            "tool"]["setuptools"]["package-data"]["nanometa_live"]
        assert "web/dist/*" in data and "web/dist/assets/*" in data

    def test_the_sdist_manifest_includes_the_build(self):
        manifest = (REPO_ROOT / "MANIFEST.in").read_text()
        assert "recursive-include nanometa_live/web/dist *" in manifest

    def test_every_built_file_is_in_the_wheel(self, wheel_contents):
        import os
        from nanometa_live.web import dist_dir, frontend_built
        if not frontend_built():
            if os.environ.get("NANOMETA_REQUIRE_FRONTEND") == "1":
                pytest.fail("the frontend build is required here and is absent")
            pytest.skip("no frontend build in this checkout")
        dist = dist_dir()
        for f in dist.rglob("*"):
            if f.is_file():
                rel = f.relative_to(dist).as_posix()
                assert f"nanometa_live/web/dist/{rel}" in wheel_contents, rel


class TestWheelHoldsExactlyTheCurrentBuild:
    """With NANOMETA_REQUIRE_FRONTEND=1 the wheel's web/dist equals the build.

    A stale build/lib directory once put two old hashed assets into a locally
    built wheel; "every built file is present" cannot see an extra file.
    """

    def test_an_extra_file_in_the_wheel_is_reported(self, tmp_path):
        (tmp_path / "assets").mkdir()
        (tmp_path / "index.html").write_text("x")
        (tmp_path / "assets" / "app-AAAA.js").write_text("x")
        wheel = {
            "nanometa_live/web/dist/index.html",
            "nanometa_live/web/dist/assets/app-AAAA.js",
            "nanometa_live/web/dist/assets/app-OLD1.js",
            "nanometa_live/app/assets/styles.css",
        }
        extra, missing = dist_drift(wheel, tmp_path)
        assert extra == ["assets/app-OLD1.js"] and missing == []

    def test_a_missing_file_in_the_wheel_is_reported(self, tmp_path):
        (tmp_path / "index.html").write_text("x")
        (tmp_path / "other.txt").write_text("x")
        wheel = {"nanometa_live/web/dist/index.html"}
        assert dist_drift(wheel, tmp_path) == ([], ["other.txt"])

    def test_an_identical_set_has_no_drift(self, tmp_path):
        (tmp_path / "index.html").write_text("x")
        wheel = {"nanometa_live/web/dist/index.html"}
        assert dist_drift(wheel, tmp_path) == ([], [])

    def test_the_built_wheel_matches_the_build(self, wheel_contents):
        import os
        from nanometa_live.web import dist_dir, frontend_built
        if os.environ.get("NANOMETA_REQUIRE_FRONTEND") != "1":
            pytest.skip("exact match is checked when NANOMETA_REQUIRE_FRONTEND=1")
        assert frontend_built(), "the frontend build is required here and is absent"
        extra, missing = dist_drift(wheel_contents, dist_dir())
        assert not extra and not missing, (
            f"the wheel's web/dist differs from the current build: "
            f"extra {extra}, missing {missing}")
