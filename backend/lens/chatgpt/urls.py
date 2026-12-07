"""Discovery, OAuth and MCP routes for the ChatGPT integration."""

from django.urls import path

from . import mcp, oauth

urlpatterns = [
    path(oauth.META_PATH.lstrip("/"), oauth.resource_metadata),
    path(oauth.ISSUER_PATH.lstrip("/"), oauth.issuer_metadata),
    path("api/chatgpt/oauth/authorize", oauth.authorize),
    path("api/chatgpt/oauth/consent/<uuid:request_id>", oauth.consent),
    path("api/chatgpt/oauth/token", oauth.token),
    path("api/chatgpt/oauth/revoke", oauth.revoke),
    path(oauth.MCP_PATH.lstrip("/"), mcp.endpoint),
]
