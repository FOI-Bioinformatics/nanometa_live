"""Serve the built web interface at /v2.

Field machines are air-gapped and have no Node, so the build ships inside
the package (``nanometa_live/web/dist``). Every response carries the
content security policy; nothing outside the build directory is served.
The page (``index.html``, not the assets) is answered with the write
guard's cookie when it is requested through a loopback address
(``api/write_guard.py``). Methods other than GET and HEAD answer 405 here,
with the policy, rather than reaching the Dash mount at "/".
"""

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from nanometa_live.api.write_guard import WriteGuard
from nanometa_live.web import BUILD_COMMAND, dist_dir, frontend_built

CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "frame-src 'self'")

_IMMUTABLE = "public, max-age=31536000, immutable"
_HEADERS = {"Content-Security-Policy": CSP}

#: Methods /v2 does not answer (Correction R9): they reached the Dash mount
#: without the policy before.
_REFUSED_METHODS = ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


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


def _method_not_allowed() -> Response:
    return Response("Method not allowed", status_code=405,
                    media_type="text/plain",
                    headers={**_HEADERS, "Allow": "GET, HEAD",
                             "X-Content-Type-Options": "nosniff"})


def add_frontend_routes(app: FastAPI, dist: Optional[Path] = None,
                        write_guard: Optional[WriteGuard] = None) -> None:
    """Register /v2 and /v2/{path}; call before any mount at "/"."""
    root = Path(dist) if dist is not None else dist_dir()

    def page(base: Path, request: Request) -> Response:
        headers = {**_HEADERS, "Cache-Control": "no-cache"}
        # The token goes only to a page loaded through a loopback address:
        # a network-address page cannot write, and the token would cross
        # the network in clear text.
        if write_guard is not None and write_guard.host_allowed(
                request.headers.get("host")):
            headers["Set-Cookie"] = write_guard.cookie_header()
        return FileResponse(base / "index.html", headers=headers)

    def respond(path: str, request: Request) -> Response:
        if not frontend_built(root):
            return _missing_build_page()
        base = root.resolve()
        rel = path.replace("\\", "/").lstrip("/")
        if rel and "\x00" not in rel:
            found = _inside(base, base / rel)
            if found == base / "index.html":
                return page(base, request)
            if found is not None:
                # Hashed names live under assets/ only; any other file
                # must be revalidated.
                hashed = (base / "assets") in found.parents
                return FileResponse(found, headers={
                    **_HEADERS,
                    "Cache-Control": _IMMUTABLE if hashed else "no-cache"})
        if rel.startswith("assets/") or rel == "assets":
            return Response("Not found", status_code=404,
                            media_type="text/plain", headers=_HEADERS)
        return page(base, request)

    @app.api_route("/v2", methods=["GET", "HEAD"], include_in_schema=False)
    def v2_root(request: Request) -> Response:
        return respond("", request)

    @app.api_route("/v2/{path:path}", methods=["GET", "HEAD"],
               include_in_schema=False)
    def v2_path(path: str, request: Request) -> Response:
        return respond(path, request)

    @app.api_route("/v2", methods=_REFUSED_METHODS, include_in_schema=False)
    def v2_root_other_methods() -> Response:
        return _method_not_allowed()

    @app.api_route("/v2/{path:path}", methods=_REFUSED_METHODS,
                   include_in_schema=False)
    def v2_path_other_methods(path: str) -> Response:
        return _method_not_allowed()
