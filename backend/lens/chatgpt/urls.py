"""Discovery, OAuth and MCP routes for the ChatGPT integration."""

from django.urls import path

from . import mcp, oauth

oauth_path = oauth.OAUTH_PATH.lstrip("/")

urlpatterns = [
    path(oauth.META_PATH.lstrip("/"), oauth.resource_metadata),
    path(oauth.ISSUER_PATH.lstrip("/"), oauth.issuer_metadata),
    path(f"{oauth_path}/authorize", oauth.authorize),
    path(f"{oauth_path}/consent/<uuid:request_id>", oauth.consent),
    path(f"{oauth_path}/token", oauth.token),
    path(f"{oauth_path}/revoke", oauth.revoke),
    path(oauth.MCP_PATH.lstrip("/"), mcp.endpoint),
]
