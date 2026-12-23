"""The door to the network: letting a phone, or another device at home, use the Studio.

It is closed until somebody at the computer opens it. Then the Studio also answers at the
computer's address on the network, to whoever brings the key: the page shows it as a QR code.
On a server nobody is at the computer: it is open from the start, and every page shows the code.
"""

from __future__ import annotations

import io
import secrets
import socket
from urllib.parse import quote

from aiohttp import web

NOWHERE = "127.0.0.1"


def lan_address() -> str:
    """This computer's address on the network (nothing is sent to find it)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return NOWHERE


def listen(host: str, port: int, tries: int = 10) -> socket.socket:
    """A listening socket at `port`, or at one of the next ones if it is taken."""
    for p in range(port, port + tries) if port else (0,):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # On Windows SO_REUSEADDR would share the port with whoever has it.
        s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
        try:
            s.bind((host, p))
        except OSError:
            s.close()
            continue
        s.listen(64)
        s.setblocking(False)
        return s
    raise OSError(f"no free port from {port} to {port + tries - 1} at {host}")


class Door:
    """`outside`: HOST:PORT, where the others find it if that is not this computer's address and
    port (in a container). `always`: it is open from the start."""

    def __init__(self, port: int, key: str | None = None, address=lan_address, outside: str = "", always: bool = False):
        self.port, self.address, self.outside, self.always = port, address, outside, always
        self.key = key or secrets.token_urlsafe(9)
        self.runner: web.AppRunner | None = None        # set when the server runs
        self.site: web.SockSite | None = None
        self.url = ""                                   # with the key; "" while it is closed

    async def open(self) -> None:
        if self.site is not None:
            return
        host = self.address()
        if host == NOWHERE:
            raise ValueError("this computer is not on a network")
        try:
            sock = listen(host, self.port)
        except OSError as e:
            raise ValueError(str(e)) from None
        self.site = web.SockSite(self.runner, sock)
        await self.site.start()
        self.url = self.at(self.outside or f"{host}:{sock.getsockname()[1]}")

    def at(self, where: str) -> str:
        return f"http://{where}/?key={quote(self.key, safe='')}"

    async def close(self) -> None:
        """Close it; the key does not open it again."""
        site, self.site, self.url = self.site, None, ""
        if site is not None:
            await site.stop()
            self.key = secrets.token_urlsafe(9)

    @staticmethod
    def svg(url: str) -> bytes:
        """The address as a QR code."""
        import segno
        out = io.BytesIO()
        segno.make(url, error="m").save(out, kind="svg", border=2, xmldecl=False, svgns=True, dark="#000", light="#fff", omitsize=True)
        return out.getvalue()
