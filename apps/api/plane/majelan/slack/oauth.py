# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack OAuth in the user's browser: install the bot (admin) or connect a personal account (member)"""

from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import HttpResponseRedirect
from rest_framework import status
from rest_framework.response import Response
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from plane.app.views.base import BaseAPIView
from plane.db.models import Workspace, WorkspaceMember
from plane.majelan.slack.config import enabled, env_bot_token, oauth
from plane.majelan.slack.models import SlackInstallation, SlackUserConnection
from plane.majelan.slack.tokens import decrypt, encrypt
from plane.utils.exception_logger import log_exception

AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
STATE_SALT = "majelan-slack-oauth"
STATE_MAX_AGE = 600
ADMIN, MEMBER = 20, 15

# Same lists as docs/fork/slack-app-manifest.json
BOT_SCOPES = [
    "app_mentions:read",
    "channels:join",
    "channels:read",
    "users:read",
    "users:read.email",
    "chat:write",
    "chat:write.customize",
    "channels:history",
    "groups:history",
    "mpim:history",
    "im:history",
    "links:read",
    "links:write",
    "groups:read",
    "im:read",
    "mpim:read",
    "reactions:read",
    "reactions:write",
    "files:read",
    "files:write",
    "im:write",
    "commands",
]
USER_SCOPES = ["chat:write", "identify", "im:read", "im:write", "links:write", "links:read"]

# kind -> (minimum workspace role, authorize parameter, scopes)
KINDS = {"team": (ADMIN, "scope", BOT_SCOPES), "user": (MEMBER, "user_scope", USER_SCOPES)}


def redirect_uri(kind: str) -> str:
    return f"{(settings.WEB_URL or '').rstrip('/')}/api/majelan/slack/{kind}/auth/callback/"


def settings_page(slug: str | None, error: str | None = None) -> HttpResponseRedirect:
    base = (settings.WEB_URL or "").rstrip("/")
    url = f"{base}/{slug}/settings/integrations/slack" if slug else f"{base}/"
    return HttpResponseRedirect(url + (f"?{urlencode({'slack_error': error})}" if error else ""))


def has_role(user, slug: str, min_role: int) -> bool:
    return WorkspaceMember.objects.filter(
        member=user, workspace__slug=slug, is_active=True, role__gte=min_role
    ).exists()


def revoke(token_enc: str) -> None:
    """Best effort: the token is deleted on our side even when Slack cannot be reached"""
    try:
        token = decrypt(token_enc) if token_enc else ""
        # Revoking MX_SLACK_BOT_TOKEN would also kill the env fallback
        if token and token != env_bot_token():
            WebClient(token=token).auth_revoke()
    except Exception as e:
        log_exception(e, warning=True)


class OAuthStartEndpoint(BaseAPIView):
    kind = "team"

    def get(self, request):
        slug = request.GET.get("workspace", "")
        min_role, scope_param, scopes = KINDS[self.kind]
        credentials = oauth()
        if not enabled(slug) or credentials is None:
            return Response({"error": "Slack is not configured for this workspace"}, status=status.HTTP_404_NOT_FOUND)
        if not has_role(request.user, slug, min_role):
            return Response({"error": "You don't have the required permissions."}, status=status.HTTP_403_FORBIDDEN)
        state = signing.dumps({"u": str(request.user.id), "w": slug, "k": self.kind}, salt=STATE_SALT)
        query = {
            "client_id": credentials[0],
            scope_param: ",".join(scopes),
            "redirect_uri": redirect_uri(self.kind),
            "state": state,
        }
        return HttpResponseRedirect(f"{AUTHORIZE_URL}?{urlencode(query)}")


class OAuthCallbackEndpoint(BaseAPIView):
    kind = "team"

    def get(self, request):
        try:
            state = signing.loads(request.GET.get("state", ""), salt=STATE_SALT, max_age=STATE_MAX_AGE)
        except signing.BadSignature:
            return settings_page(None, "bad_state")
        slug = state.get("w")
        # A state is only valid for the user who started the flow, and for its own kind
        if state.get("u") != str(request.user.id) or state.get("k") != self.kind:
            return settings_page(slug, "bad_state")
        if request.GET.get("error"):
            return settings_page(slug, request.GET["error"])
        credentials = oauth()
        if not enabled(slug) or credentials is None:
            return settings_page(slug, "not_configured")
        if not has_role(request.user, slug, KINDS[self.kind][0]):
            return settings_page(slug, "forbidden")
        try:
            data = WebClient().oauth_v2_access(
                client_id=credentials[0],
                client_secret=credentials[1],
                code=request.GET.get("code", ""),
                redirect_uri=redirect_uri(self.kind),
            )
        except SlackApiError as e:
            log_exception(e, warning=True)
            return settings_page(slug, e.response.get("error") or "oauth_failed")
        except Exception as e:
            log_exception(e)
            return settings_page(slug, "oauth_failed")
        workspace = Workspace.objects.get(slug=slug)
        team = data.get("team") or {}
        if self.kind == "team":
            SlackInstallation.objects.update_or_create(
                workspace=workspace,
                defaults={
                    "team_id": team.get("id", ""),
                    "team_name": (team.get("name") or "")[:255],
                    "bot_user_id": data.get("bot_user_id", ""),
                    "bot_token_enc": encrypt(data["access_token"]),
                    "installed_by": request.user,
                },
            )
        else:
            installation = SlackInstallation.objects.filter(workspace=workspace).first()
            if installation and installation.team_id != team.get("id"):
                return settings_page(slug, "wrong_team")
            authed = data["authed_user"]
            SlackUserConnection.objects.update_or_create(
                workspace=workspace,
                user=request.user,
                defaults={
                    "slack_user_id": authed["id"],
                    "user_token_enc": encrypt(authed["access_token"]) if authed.get("access_token") else "",
                },
            )
        return settings_page(slug)
