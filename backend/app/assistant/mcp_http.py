"""The ``/mcp`` endpoint inside the API: starts the MCP server with the app and passes requests to it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.assistant.mcp_oauth import SCOPE, StockwireTokenVerifier, mcp_issuer_url
from app.assistant.mcp_server import build_server

MCP_PATH = "/mcp"


class McpEndpoint:
    """An MCP server can only be started once, so every start of the app builds a new one."""

    def __init__(self) -> None:
        self._app: ASGIApp | None = None

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        server = build_server(
            token_verifier=StockwireTokenVerifier(),
            auth=AuthSettings(
                issuer_url=mcp_issuer_url(),
                resource_server_url=f"{mcp_issuer_url()}{MCP_PATH}",
                client_registration_options=ClientRegistrationOptions(enabled=True),
                required_scopes=[SCOPE],
                # The access token is our own JWT; the verifier validates it without a
                # separate RFC 8707 resource indicator, so do not require one.
                validate_token_resource=False,
            ),
        )
        app = server.streamable_http_app(
            streamable_http_path="/",
            # Every request brings its own token, and any copy of the backend can answer it.
            stateless_http=True,
            # By default only localhost is accepted as host name. The check protects servers
            # without sign-in against web pages; here every request needs a token.
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        async with server.session_manager.run():
            self._app = app
            try:
                yield
            finally:
                self._app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._app is None:
            await JSONResponse({"detail": "The MCP server is not running"}, status_code=503)(scope, receive, send)
            return
        if scope["path"].endswith(MCP_PATH):
            # Reached without a slash at the end. A redirect would lose the request in some apps.
            scope = {
                **scope,
                "path": f"{scope['path']}/",
                "root_path": f"{scope.get('root_path', '')}{MCP_PATH}",
            }
        await self._app(scope, receive, send)
