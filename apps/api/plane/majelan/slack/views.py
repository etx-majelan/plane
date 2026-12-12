# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Session routes of the web: the project's Slack channel links"""

from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response
from slack_sdk import WebClient

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Project
from plane.majelan.slack import slack_user_id
from plane.majelan.slack.config import SlackConfig, get_config
from plane.majelan.slack.models import SlackChannelLink

CHANNELS_TTL = 600


def config_for(slug: str) -> SlackConfig | None:
    """The configuration when the module is on, maps this workspace and has a bot token"""
    config = get_config()
    return config if config is not None and config.workspace_slug == slug and config.bot_token else None


def not_found() -> Response:
    return Response({"error": "Slack is not configured for this workspace"}, status=status.HTTP_404_NOT_FOUND)


def _row(link: SlackChannelLink) -> dict:
    return {"id": str(link.id), "channel_id": link.channel_id, "channel_name": link.channel_name}


def _project(project) -> dict:
    return {"id": str(project.id), "identifier": project.identifier, "name": project.name}


def _pages(call, key: str, **kwargs):
    cursor = ""
    while True:
        data = call(cursor=cursor or None, limit=200, **kwargs)
        yield from data[key]
        cursor = (data.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return


def visible_channels(config: SlackConfig, slug: str, user) -> list[dict]:
    """Public channels, plus the private ones the bot and the admin are both in; cached per admin"""
    key = f"majelan:slack:channels:{slug}:{user.id}"
    channels = cache.get(key)
    if channels is None:
        client = WebClient(token=config.bot_token)
        slack_id = slack_user_id(user.email)
        channels = []
        for channel in _pages(
            client.conversations_list, "channels", types="public_channel,private_channel", exclude_archived=True
        ):
            if channel.get("is_private"):
                members = _pages(client.conversations_members, "members", channel=channel["id"])
                if not (channel.get("is_member") and slack_id and slack_id in members):
                    continue
            channels.append(
                {"id": channel["id"], "name": channel["name"], "is_private": bool(channel.get("is_private"))}
            )
        cache.set(key, channels, timeout=CHANNELS_TTL)
    return channels


class ChannelsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN])
    def get(self, request, slug, project_id):
        if config_for(slug) is None:
            return not_found()
        links = SlackChannelLink.objects.filter(workspace__slug=slug, project_id=project_id).order_by("channel_name")
        return Response([_row(link) for link in links])

    @allow_permission([ROLE.ADMIN])
    def post(self, request, slug, project_id):
        config = config_for(slug)
        if config is None:
            return not_found()
        channel_id = request.data.get("channel_id")
        # The name and the right to link come from Slack's list, never from the client.
        channel = next((c for c in visible_channels(config, slug, request.user) if c["id"] == channel_id), None)
        if channel is None:
            return Response({"error": "Unknown channel"}, status=status.HTTP_400_BAD_REQUEST)
        existing = (
            SlackChannelLink.objects.select_related("project")
            .filter(workspace__slug=slug, channel_id=channel_id)
            .first()
        )
        if existing is None:
            link = SlackChannelLink.objects.create(
                workspace=Project.objects.get(pk=project_id).workspace,
                project_id=project_id,
                channel_id=channel_id,
                channel_name=channel["name"][:255],
            )
            return Response(_row(link), status=status.HTTP_201_CREATED)
        if str(existing.project_id) != str(project_id):
            return Response({"project": _project(existing.project)}, status=status.HTTP_409_CONFLICT)
        return Response(_row(existing))


class ChannelEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN])
    def delete(self, request, slug, project_id, link_id):
        if config_for(slug) is None:
            return not_found()
        link = SlackChannelLink.objects.filter(pk=link_id, workspace__slug=slug, project_id=project_id).first()
        if link is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        link.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AvailableChannelsEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN])
    def get(self, request, slug, project_id):
        config = config_for(slug)
        if config is None:
            return not_found()
        channels = visible_channels(config, slug, request.user)
        links = {
            link.channel_id: link
            for link in SlackChannelLink.objects.select_related("project").filter(workspace__slug=slug)
        }
        names = {channel["id"]: channel["name"] for channel in channels}
        for channel_id, link in links.items():
            if channel_id in names and link.channel_name != names[channel_id]:
                link.channel_name = names[channel_id]
                link.save(update_fields=["channel_name", "updated_at"])
        return Response(
            [{**c, "project": _project(links[c["id"]].project) if c["id"] in links else None} for c in channels]
        )
