"""Responses compressed for other computers.

The verdict of a large run is about 130 kB of JSON and Dash's scripts are
several MB; over a field network that is waiting time, and both compress well.
A page on this machine gets them as they are: there the transfer costs
nothing and compressing would only take processor time from the pipeline.
The event stream and data already compressed (images, fonts) are left alone by
Starlette's middleware, also in the versions before its content-type argument.
"""
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from nanometa_live.app.utils.same_origin import address_is_loopback

MINIMUM_BYTES = 1024
#: zlib's level: 5 is within a few percent of 9 in size on this JSON.
LEVEL = 5


class RemoteGZipMiddleware:
    """``GZipMiddleware`` for a peer that is not this machine."""

    def __init__(self, app: ASGIApp) -> None:
        self._plain = app
        self._gzip = GZipMiddleware(app, minimum_size=MINIMUM_BYTES,
                                    compresslevel=LEVEL)

    async def __call__(self, scope: Scope, receive: Receive,
                       send: Send) -> None:
        peer = scope.get("client") if scope["type"] == "http" else None
        remote = peer is not None and not address_is_loopback(peer[0])
        await (self._gzip if remote else self._plain)(scope, receive, send)
