"""Serve the built web interface at /v2.

Field machines are air-gapped and have no Node, so the build ships inside
the package (``nanometa_live/web/dist``). Every response carries the
content security policy; nothing outside the build directory is served.
"""

from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, Response

from nanometa_live.web import BUILD_COMMAND, dist_dir, frontend_built

CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "frame-src 'self'")

_IMMUTABLE = "public, max-age=31536000, immutable"
_HEADERS = {"Content-Security-Policy": CSP}


def _missing_build_page() -> HTMLResponse:
    body = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>Interface not built</title></head><body>"
        "<h1>The new interface is not built in this installation</h1>"
        "<p>The dashboard at <a href=\"/\">/</a> is unaffected. To build "
        "the interface from a source checkout, run:</p>"
        f"<pre>{BUILD_COMMAND}</pre></body></html>")
    return HTMLResponse(body, status_code=404, headers=_HEADERS)


def _inside(dist: Path, target: Path) -> Optional[Path]:
    """The resolved file when it is a regular file inside ``dist``."""
    # Every filesystem call on a request-derived path is inside the try: an
    # over-long name or a very deep path raises OSError, never a 500.
    try:
        resolved = target.resolve()
        if dist not in resolved.parents or not resolved.is_file():
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved


def add_frontend_routes(app: FastAPI, dist: Optional[Path] = None) -> None:
    """Register /v2 and /v2/{path}; call before any mount at "/"."""
    root = Path(dist) if dist is not None else dist_dir()

    def respond(path: str) -> Response:
        if not frontend_built(root):
            return _missing_build_page()
        base = root.resolve()
        rel = path.replace("\\", "/").lstrip("/")
        if rel and "\x00" not in rel:
            found = _inside(base, base / rel)
            if found is not None:
                # Hashed names live under assets/ only; any other file
                # (index.html by name included) must be revalidated.
                hashed = (base / "assets") in found.parents
                return FileResponse(found, headers={
                    **_HEADERS,
                    "Cache-Control": _IMMUTABLE if hashed else "no-cache"})
        if rel.startswith("assets/") or rel == "assets":
            return Response("Not found", status_code=404,
                            media_type="text/plain", headers=_HEADERS)
        return FileResponse(
            base / "index.html",
            headers={**_HEADERS, "Cache-Control": "no-cache"})

    @app.api_route("/v2", methods=["GET", "HEAD"], include_in_schema=False)
    def v2_root() -> Response:
        return respond("")

    @app.api_route("/v2/{path:path}", methods=["GET", "HEAD"],
               include_in_schema=False)
    def v2_path(path: str) -> Response:
        return respond(path)
