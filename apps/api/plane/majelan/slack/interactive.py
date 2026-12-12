# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack's /plane command, interactivity and select options: nothing touches the database before the signature"""

import json
from urllib.parse import parse_qs

from django.core.cache import cache
from django.db import InterfaceError, OperationalError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from slack_sdk import WebClient

from plane.majelan.slack import link, reply, unfurl
from plane.majelan.slack.config import env_bot_token, get_config
from plane.majelan.slack.create import NO_ACCOUNT, read, submit
from plane.majelan.slack.events import verify_signature
from plane.majelan.slack.identity import plane_user
from plane.majelan.slack.modals import CALLBACK_ID, LINK_ID, MAX_OPTIONS, choices, create_view, link_view, message_view
from plane.majelan.slack.modals import option
from plane.majelan.slack.modals import writable_projects
from plane.majelan.slack.tasks import FAILED
from plane.majelan.slack.text import plain, user_ids
from plane.utils.exception_logger import log_exception

SHORTCUT_ID = "issue_shortcut"
DB_DOWN = (OperationalError, InterfaceError)
OFFLINE_COPY = "Plane is offline at night (20:00–06:30) and on weekends; try again tomorrow morning."


def client_for(config) -> WebClient:
    # A trigger_id lasts 3 s, so a slow Slack call must not hold the request
    return WebClient(token=config.bot_token, timeout=2)


def offline_client() -> WebClient:
    # The database is down, so the stored installation token is out of reach
    return WebClient(token=env_bot_token(), timeout=2)


def user_projects(config, client, team_id: str, slack_user_id: str):
    user = plane_user(team_id, slack_user_id, client)
    return user, (writable_projects(user, config.workspace_slug) if user else None)


def cached_names(text: str) -> dict[str, str]:
    """Display names already cached by the ticket triggers: no Slack call inside the 3 s window"""
    found = {uid: cache.get(f"majelan:slack:name:{uid}") for uid in user_ids(text)}
    return {uid: name for uid, name in found.items() if name}


class SlackEndpoint(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        config = get_config()
        if config is None:
            return Response(status=404)
        # Slack signs the raw form body, so it is read before request.data parses it
        body = request.body
        if not verify_signature(
            config.signing_secret,
            request.headers.get("X-Slack-Request-Timestamp"),
            body,
            request.headers.get("X-Slack-Signature"),
        ):
            return Response(status=401)
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        return self.handle(config, form)


class SlackCommandEndpoint(SlackEndpoint):
    """/plane opens the Create a Work Item modal"""

    def handle(self, config, form):
        meta = {"team": form.get("team_id"), "channel": form.get("channel_id"), "user": form.get("user_id")}
        meta["source"] = "command"
        try:
            client = client_for(config)
            user, projects = user_projects(config, client, meta["team"], meta["user"])
            if user is None:
                return Response({"response_type": "ephemeral", "text": NO_ACCOUNT})
            view = create_view(list(projects), private_metadata=meta)
        except DB_DOWN:
            return Response({"response_type": "ephemeral", "text": OFFLINE_COPY})
        try:
            client.views_open(trigger_id=form.get("trigger_id"), view=view)
        except Exception as e:
            log_exception(e)
            return Response({"response_type": "ephemeral", "text": FAILED})
        return Response(status=200)


class SlackActionEndpoint(SlackEndpoint):
    """Message shortcuts, modal actions and modal submissions"""

    def handle(self, config, form):
        try:
            payload = json.loads(form.get("payload", ""))
        except ValueError:
            return Response(status=400)
        kind = payload.get("type")
        view = payload.get("view") or {}
        action_id = (payload.get("actions") or [{}])[0].get("action_id")
        # Message and DM buttons carry no view, so they are matched before the modal callbacks
        if kind == "block_actions" and action_id == "reply":
            self.reply(config, payload)
        elif kind == "block_actions" and action_id == "add_me":
            self.add_me(payload)
        elif kind == "block_actions" and action_id == "edit":
            self.open(config, payload, unfurl.open_edit, unfurl.TITLE)
        elif kind == "block_actions" and action_id == "create_from_card":
            self.create_from_card(config, payload)
        elif kind == "message_action" and payload.get("callback_id") == SHORTCUT_ID:
            self.shortcut(config, payload)
        elif kind == "message_action" and payload.get("callback_id") == LINK_ID:
            self.link_shortcut(config, payload)
        elif kind == "block_actions" and view.get("callback_id") == CALLBACK_ID:
            self.refresh(config, payload)
        elif kind == "view_submission" and view.get("callback_id") == CALLBACK_ID:
            answer = submit(payload)
            if answer:
                return Response(answer)
        elif kind == "view_submission" and view.get("callback_id") == LINK_ID:
            answer = link.submit(payload)
            if answer:
                return Response(answer)
        elif kind == "view_submission" and view.get("callback_id") == reply.REPLY_ID:
            answer = reply.submit(payload)
            if answer:
                return Response(answer)
        elif kind == "view_submission" and view.get("callback_id") == unfurl.EDIT_ID:
            answer = unfurl.submit_edit(payload)
            if answer:
                return Response(answer)
        return Response(status=200)

    def shortcut(self, config, payload):
        message, channel = payload["message"], payload["channel"]
        meta = {
            "team": payload["team"]["id"],
            "channel": channel["id"],
            "channel_name": channel.get("name"),
            "ts": message["ts"],
            "thread_ts": message.get("thread_ts") or message["ts"],
            "user": payload["user"]["id"],
            "author": message.get("user"),
            "source": "shortcut",
            "permalink": None,
        }
        try:
            client = client_for(config)
            user, projects = user_projects(config, client, meta["team"], meta["user"])
            if user is None:
                view = message_view(NO_ACCOUNT)
            else:
                text = message.get("text") or ""
                view = create_view(list(projects), message_text=plain(text, cached_names(text)), private_metadata=meta)
        except DB_DOWN:
            client, view = offline_client(), message_view(OFFLINE_COPY)
        try:
            client.views_open(trigger_id=payload["trigger_id"], view=view)
        except Exception as e:
            log_exception(e)

    def link_shortcut(self, config, payload):
        message = payload["message"]
        meta = {
            "team": payload["team"]["id"],
            "channel": payload["channel"]["id"],
            "user": payload["user"]["id"],
            "ts": message["ts"],
            "thread_ts": message.get("thread_ts") or message["ts"],
        }
        title = "Link Work Item"
        try:
            client = client_for(config)
            user = plane_user(meta["team"], meta["user"], client)
            view = link_view(meta) if user else message_view(link.NO_ACCOUNT, title)
        except DB_DOWN:
            client, view = offline_client(), message_view(OFFLINE_COPY, title)
        try:
            client.views_open(trigger_id=payload["trigger_id"], view=view)
        except Exception as e:
            log_exception(e)

    def reply(self, config, payload):
        try:
            client = client_for(config)
            view = reply.open_view(config, client, payload)
        except DB_DOWN:
            client, view = offline_client(), message_view(OFFLINE_COPY, reply.TITLE)
        try:
            client.views_open(trigger_id=payload["trigger_id"], view=view)
        except Exception as e:
            log_exception(e)

    def add_me(self, payload):
        try:
            unfurl.add_me(payload)
        except Exception as e:
            # Broker down: Slack shows its own error for an unanswered click
            log_exception(e)

    def open(self, config, payload, build, title):
        try:
            client = client_for(config)
            view = build(config, client, payload)
        except DB_DOWN:
            client, view = offline_client(), message_view(OFFLINE_COPY, title)
        try:
            client.views_open(trigger_id=payload["trigger_id"], view=view)
        except Exception as e:
            log_exception(e)

    def create_from_card(self, config, payload):
        """Create Work Item on a project, cycle or module preview: the create modal with that project chosen"""
        channel = (payload.get("container") or {}).get("channel_id") or (payload.get("channel") or {}).get("id")
        meta = {"team": payload["team"]["id"], "channel": channel, "user": payload["user"]["id"], "source": "card"}
        try:
            client = client_for(config)
            user, projects = user_projects(config, client, meta["team"], meta["user"])
            if user is None:
                view = message_view(NO_ACCOUNT)
            else:
                project = projects.filter(pk=payload["actions"][0]["value"]).first()
                view = create_view(list(projects), project=project, private_metadata=meta)
        except DB_DOWN:
            client, view = offline_client(), message_view(OFFLINE_COPY)
        try:
            client.views_open(trigger_id=payload["trigger_id"], view=view)
        except Exception as e:
            log_exception(e)

    def refresh(self, config, payload):
        """A project or Add as change rebuilds the fields of that project"""
        view, action = payload["view"], payload["actions"][0]
        if action["action_id"] not in ("project", "add_as"):
            return
        meta = json.loads(view["private_metadata"])
        values = read(view["state"]["values"])
        values[action["action_id"]] = (action.get("selected_option") or {}).get("value")
        try:
            client = client_for(config)
            user, projects = user_projects(config, client, meta["team"], meta["user"])
            if user is None:
                new = message_view(NO_ACCOUNT)
            else:
                project = projects.filter(pk=values["project"]).first() if values.get("project") else None
                new = create_view(
                    list(projects),
                    project=project,
                    message_text=values.get("description") or "",
                    private_metadata=meta,
                    add_as=values.get("add_as") or "work_item",
                )
        except DB_DOWN:
            client, new = offline_client(), message_view(OFFLINE_COPY)
        try:
            client.views_update(view_id=view["id"], hash=view.get("hash"), view=new)
        except Exception as e:
            log_exception(e)


class SlackOptionsEndpoint(SlackEndpoint):
    """Options of the selects that hold more than Slack's 100 inline options"""

    def handle(self, config, form):
        try:
            payload = json.loads(form.get("payload", ""))
            meta = json.loads(payload["view"]["private_metadata"])
        except (ValueError, KeyError, TypeError):
            return Response(status=400)
        query = (payload.get("value") or "").lower()
        if payload.get("action_id") == "work_item":
            return self.search(config, meta, query)
        try:
            user, projects = user_projects(config, client_for(config), meta["team"], meta["user"])
            items = []
            if user:
                project = projects.filter(pk=meta["project"]).first() if meta.get("project") else None
                if payload.get("action_id") == "project" or project:
                    items = choices(payload.get("action_id"), project=project, projects=projects)
        except DB_DOWN:
            items = []
        options = [option(*i) for i in items if query in i[0].lower()][:MAX_OPTIONS]
        return Response({"options": options})

    def search(self, config, meta, query):
        """Link Work Item: the work items the user can read, searched in the database"""
        try:
            user = plane_user(meta["team"], meta["user"], client_for(config))
            items = link.search(user, config.workspace_slug, query) if user and query.strip() else []
        except DB_DOWN:
            items = []
        return Response({"options": [option(*i) for i in items]})
