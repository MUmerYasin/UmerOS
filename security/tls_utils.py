# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""security.tls_utils
~~~~~~~~~~~~~~~~~~~~~~
Utility module providing a **single source of truth** for all security-related
operations used across the UmerOS code-base.

Features
--------
* :func:`create_ssl_context` - returns a hardened ``ssl.SSLContext`` that
  requires **TLS 1.3** by default (TLS 1.2 is opt-in via ``min_version``),
  enforces strict certificate and hostname verification, and configures a
  modern cipher list for TLS 1.2 peers.
* :func:`load_secret` - thin wrapper around ``os.getenv`` that optionally reads
  secrets from a file (useful when the deployment platform injects secrets via
  mounted files).
* :class:`SecureHTTPClient` - thin ``httpx.AsyncClient`` wrapper that re-uses
  the shared ``SSLContext`` and logs every request/response through ``loguru``.
* :func:`run_uvicorn_secure` - convenience helper to start a FastAPI/Starlette
  app with TLS termination inside the same process (useful for local testing or
  when the reverse proxy is not available).  It binds to loopback
  (``127.0.0.1``) by default; pass ``host="0.0.0.0"`` explicitly to expose it.

Security policy
---------------
* Protocol floor: TLS 1.3 by default.  Callers that must interoperate with
  TLS 1.2-only peers can pass ``min_version=ssl.TLSVersion.TLSv1_2``; TLS 1.0
  and 1.1 are never accepted (``minimum_version`` enforces the floor without
  the deprecated ``OP_NO_TLSv1*`` options).
* Trust: system CA store by default, or an explicit ``cafile``/``capath``/
  ``cadata``; ``strict=True`` (the default) requires a trusted certificate and
  a matching hostname.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import os
import ssl
import pathlib
from typing import Optional, List

import httpx
from loguru import logger

# ---------------------------------------------------------------------------
# TLS context creation
# ---------------------------------------------------------------------------

def create_ssl_context(
    *,
    strict: bool = True,
    min_version: ssl.TLSVersion = ssl.TLSVersion.TLSv1_3,
    ciphers: Optional[List[str]] = None,
    cafile: Optional[str] = None,
    capath: Optional[str] = None,
    cadata: Optional[bytes] = None,
) -> ssl.SSLContext:
    """Return a hardened :class:`ssl.SSLContext`.

    Parameters
    ----------
    strict:
        When ``True`` (the default) the context enforces **certificate
        verification** and hostname checking.  When ``False`` the context
        skips certificate/hostname verification - useful only for isolated
        test environments; the protocol floor from *min_version* still
        applies.
    min_version:
        The minimum TLS version the server/client will accept.  Defaults to
        ``TLSv1_3``; pass ``ssl.TLSVersion.TLSv1_2`` explicitly to allow
        TLS 1.2 peers.  TLS 1.0/1.1 are never permitted.
    ciphers:
        A list of OpenSSL cipher suite strings to allow for TLS 1.2.  TLS 1.3
        suites are negotiated by the underlying OpenSSL library and cannot be
        overridden via ``set_ciphers``.  If ``None`` a safe TLS 1.2 subset is
        configured (TLS 1.3 suites come from OpenSSL's defaults).
    cafile / capath / cadata:
        Alternate trust store locations.  By default the system CA bundle is
        loaded via ``load_default_certs``.

    Returns
    -------
    ssl.SSLContext
        A ready-to-use context that can be passed to ``uvicorn``, ``httpx`` or
        custom ``socket`` wrappers.
    """

    # ``create_default_context`` selects the highest protocol version
    # supported by the linked OpenSSL and enables safe defaults.
    context = ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH)

    # Enforce the protocol floor (TLS 1.3 unless the caller opts in to 1.2).
    # ``minimum_version`` also excludes TLS 1.0/1.1, so the deprecated
    # ``OP_NO_TLSv1``/``OP_NO_TLSv1_1`` option flags are not used (they emit
    # DeprecationWarning on modern Python and add nothing here).
    context.minimum_version = min_version

    if strict:
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
    else:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

    # Load custom CA locations if supplied.
    if cafile or capath or cadata:
        context.load_verify_locations(cafile=cafile, capath=capath, cadata=cadata)
    else:
        context.load_default_certs()

    # Default safe cipher list for TLS 1.2 (TLS 1.3 suites come from OpenSSL).
    if ciphers is None:
        ciphers = [
            "ECDHE-ECDSA-AES256-GCM-SHA384",
            "ECDHE-RSA-AES256-GCM-SHA384",
            "ECDHE-ECDSA-CHACHA20-POLY1305",
            "ECDHE-RSA-CHACHA20-POLY1305",
            "ECDHE-ECDSA-AES128-GCM-SHA256",
            "ECDHE-RSA-AES128-GCM-SHA256",
        ]
    context.set_ciphers(":".join(ciphers))

    logger.debug(
        "SSLContext created - strict={}, min_version={}, ciphers={}",
        strict,
        min_version.name,
        ciphers,
    )
    return context

# ---------------------------------------------------------------------------
# Secret handling
# ---------------------------------------------------------------------------

def load_secret(name: str, default: Optional[str] = None) -> str:
    """Load a secret value.

    Looks for an environment variable ``name``; if missing, reads from
    ``/run/secrets/<name>``.  Returns ``default`` if provided, otherwise raises.

    ``name`` must be a single path component: path separators and ``..`` are
    rejected with :class:`ValueError`, so the secret-file fallback cannot be
    pointed at an arbitrary file.
    """

    if (
        not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or pathlib.PurePosixPath(name).name != name
    ):
        raise ValueError(f"Invalid secret name: {name!r}")

    value = os.getenv(name)
    if value is not None:
        logger.debug("Secret {} obtained from environment", name)
        return value

    secret_path = pathlib.Path("/run/secrets") / name
    if secret_path.is_file():
        try:
            secret = secret_path.read_text(encoding="utf-8").strip()
            logger.debug("Secret {} loaded from {}", name, secret_path)
            return secret
        except OSError as exc:
            logger.error("Unable to read secret file {}: {}", secret_path, exc)
            if default is not None:
                return default
            raise RuntimeError(f"Failed to read secret file {secret_path}") from exc

    if default is not None:
        logger.warning("Secret {} not found - using provided default", name)
        return default

    raise RuntimeError(f"Secret '{name}' not defined in environment or /run/secrets")

# ---------------------------------------------------------------------------
# HTTP client wrapper with TLS support
# ---------------------------------------------------------------------------

class SecureHTTPClient:
    """Async HTTP client that enforces the shared TLS configuration."""

    def __init__(self, *, ssl_context: Optional[ssl.SSLContext] = None, timeout: float = 10.0):
        self._ssl_context = ssl_context or create_ssl_context()
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "SecureHTTPClient":
        # httpx takes the pre-built SSLContext through ``verify`` (there is no
        # ``ssl`` keyword on AsyncHTTPTransport).
        transport = httpx.AsyncHTTPTransport(verify=self._ssl_context)
        self._client = httpx.AsyncClient(transport=transport, timeout=self._timeout)
        logger.debug("SecureHTTPClient session started")
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()
            logger.debug("SecureHTTPClient session closed")
        self._client = None

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        if self._client is None:
            raise RuntimeError("SecureHTTPClient must be used as an async context manager")
        logger.info("Outgoing {} request to {}", method.upper(), url)
        response = await self._client.request(method, url, **kwargs)
        logger.info("Response {} - {} bytes", url, len(response.content))
        response.raise_for_status()
        return response

    async def get(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("POST", url, **kwargs)

# ---------------------------------------------------------------------------
# Uvicorn helper for running FastAPI with TLS (local development)
# ---------------------------------------------------------------------------

def run_uvicorn_secure(app, *, host: str = "127.0.0.1", port: int = 8443, ssl_certfile: str, ssl_keyfile: str, **uvicorn_kwargs):
    """Run a FastAPI app with TLS using ``uvicorn``.

    Binds to loopback (``127.0.0.1``) by default; pass ``host="0.0.0.0"``
    explicitly when the server must be reachable from other hosts.
    """
    import uvicorn
    logger.info("Starting secure Uvicorn server on {}:{} with cert {}", host, port, ssl_certfile)
    uvicorn.run(
        app,
        host=host,
        port=port,
        ssl_certfile=ssl_certfile,
        ssl_keyfile=ssl_keyfile,
        **uvicorn_kwargs,
    )

# ---------------------------------------------------------------------------
# Compatibility shim
# ---------------------------------------------------------------------------

def get_ssl_context() -> ssl.SSLContext:
    """Legacy alias for :func:`create_ssl_context`."""
    return create_ssl_context()

# End of module
