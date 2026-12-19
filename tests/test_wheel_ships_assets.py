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

import os
import pathlib
import subprocess
import sys
import tarfile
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


def _required() -> bool:
    """True when NANOMETA_REQUIRE_FRONTEND=1: nothing in this module may skip."""
    return os.environ.get("NANOMETA_REQUIRE_FRONTEND") == "1"


def _unavailable(reason: str):
    """Skip, or fail when the release check is required."""
    if _required():
        pytest.fail(reason)
    pytest.skip(reason)


_BUILT: dict = {}


def _build_in(outdir: pathlib.Path) -> subprocess.CompletedProcess:
    """The documented recipe for a wheel by hand: ``python -m build``, no flag.

    Without ``--wheel`` the build makes the sdist first and then the wheel
    from that sdist, in a temporary directory. A wheel built straight from
    the source tree (``--wheel``) reuses the git-ignored ``build/lib`` that an
    earlier build left, and carries the hashed frontend files of that build.
    """
    return subprocess.run(
        [sys.executable, "-m", "build", "-o", str(outdir)],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )


def _build(kind: str, tmp_path_factory) -> pathlib.Path:
    """The wheel or sdist of one build (made once per test run)."""
    try:
        import build  # noqa: F401
    except ImportError:
        _unavailable("the 'build' package is required to inspect a real distribution")
    if "outdir" not in _BUILT:
        outdir = tmp_path_factory.mktemp("dist")
        result = _build_in(outdir)
        if result.returncode != 0:
            _unavailable(f"build failed:\n{result.stderr[-2000:]}")
        _BUILT["outdir"] = outdir
    found = list(_BUILT["outdir"].glob("*.whl" if kind == "wheel" else "*.tar.gz"))
    assert found, f"the build produced no {kind}"
    return found[0]


def _artifact(env_name: str, kind: str, tmp_path_factory) -> pathlib.Path:
    """The file named by the environment variable, else a fresh build."""
    named = os.environ.get(env_name)
    if named:
        path = pathlib.Path(named)
        assert path.is_file(), f"{env_name} names {path}, which is not a file"
        return path
    return _build(kind, tmp_path_factory)


@pytest.fixture(scope="module")
def wheel_contents(tmp_path_factory):
    """The set of paths inside the wheel.

    NANOMETA_WHEEL names the wheel to inspect (the release job sets it to the
    file it uploads); without it a wheel is built here.
    """
    with zipfile.ZipFile(_artifact("NANOMETA_WHEEL", "wheel", tmp_path_factory)) as zf:
        return set(zf.namelist())


@pytest.fixture(scope="module")
def sdist_contents(tmp_path_factory):
    """The set of paths inside the sdist (NANOMETA_SDIST, else built here)."""
    with tarfile.open(_artifact("NANOMETA_SDIST", "sdist", tmp_path_factory)) as tf:
        return set(tf.getnames())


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


class TestEveryPackageFileIsShipped:
    """Every tracked file of the package that is not Python source or a
    README is in the wheel. The report template was not: on the air-gapped
    rig of 2026-12-18 (an install from the wheel) the run-end report and
    every Export Results failed with "'report.html' not found in search
    path", which no editable install can show."""

    def test_every_tracked_data_file_is_in_the_wheel(self, wheel_contents):
        listed = subprocess.run(
            ["git", "ls-files", "nanometa_live"], cwd=REPO_ROOT,
            capture_output=True, text=True)
        if listed.returncode != 0:
            _unavailable("git ls-files is needed to list the package's files")
        data = [f for f in listed.stdout.split()
                if not f.endswith(".py") and pathlib.Path(f).name != "README.md"]
        assert "nanometa_live/core/export/templates/report.html" in data
        missing = [f for f in data if f not in wheel_contents]
        assert not missing, f"not in the wheel: {missing}"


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
        from nanometa_live.web import dist_dir, frontend_built
        if os.environ.get("NANOMETA_REQUIRE_FRONTEND") != "1":
            pytest.skip("exact match is checked when NANOMETA_REQUIRE_FRONTEND=1")
        assert frontend_built(), "the frontend build is required here and is absent"
        extra, missing = dist_drift(wheel_contents, dist_dir())
        assert not extra and not missing, (
            f"the wheel's web/dist differs from the current build: "
            f"extra {extra}, missing {missing}")

    def test_the_sdist_holds_the_build(self, sdist_contents):
        import os
        from nanometa_live.web import dist_dir, frontend_built
        if os.environ.get("NANOMETA_REQUIRE_FRONTEND") != "1":
            pytest.skip("checked when NANOMETA_REQUIRE_FRONTEND=1")
        assert frontend_built(), "the frontend build is required here and is absent"
        dist = dist_dir()
        built = {f"web/dist/{f.relative_to(dist).as_posix()}"
                 for f in dist.rglob("*") if f.is_file()}
        # Members are "<name>-<version>/nanometa_live/web/dist/...".
        in_sdist = {n.split("/nanometa_live/", 1)[1] for n in sdist_contents
                    if "/nanometa_live/" in n}
        assert "web/dist/index.html" in in_sdist, "the sdist lacks web/dist/index.html"
        assert not (built - in_sdist), f"the sdist lacks {sorted(built - in_sdist)}"


class TestLeftoverBuildDirectoryIsIgnored:
    """A stale build/lib in the checkout must not reach a hand-built wheel."""

    def test_a_stale_file_in_build_lib_is_not_in_the_wheel(self, tmp_path):
        try:
            import build  # noqa: F401
        except ImportError:
            _unavailable("the 'build' package is required")
        import shutil
        build_dir = REPO_ROOT / "build"
        aside = tmp_path / "build-aside"
        had_build = build_dir.exists()
        if had_build:
            shutil.move(str(build_dir), str(aside))
        stale_dir = build_dir / "lib" / "nanometa_live" / "web" / "dist" / "assets"
        try:
            stale_dir.mkdir(parents=True)
            (stale_dir / "Stale-AAAAAAAA.js").write_text("x")
            out = tmp_path / "out"
            result = _build_in(out)
            assert result.returncode == 0, result.stderr[-2000:]
            with zipfile.ZipFile(next(out.glob("*.whl"))) as zf:
                names = zf.namelist()
            assert not [n for n in names if "Stale-AAAAAAAA" in n], (
                "the wheel carries a file that only the leftover build/lib held")
        finally:
            shutil.rmtree(build_dir, ignore_errors=True)
            if had_build:
                shutil.move(str(aside), str(build_dir))


class TestRequiredModeNeverSkips:
    def test_an_unavailable_check_fails_when_required(self, monkeypatch):
        monkeypatch.setenv("NANOMETA_REQUIRE_FRONTEND", "1")
        with pytest.raises(pytest.fail.Exception, match="wheel build failed"):
            _unavailable("wheel build failed: boom")

    def test_an_unavailable_check_skips_otherwise(self, monkeypatch):
        monkeypatch.delenv("NANOMETA_REQUIRE_FRONTEND", raising=False)
        with pytest.raises(pytest.skip.Exception):
            _unavailable("no build package")

    def test_the_named_wheel_is_used_instead_of_a_build(self, monkeypatch, tmp_path):
        wheel = tmp_path / "x.whl"
        wheel.write_text("")
        monkeypatch.setenv("NANOMETA_WHEEL", str(wheel))
        assert _artifact("NANOMETA_WHEEL", "wheel", None) == wheel
