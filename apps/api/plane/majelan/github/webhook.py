# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json

from django.db import InterfaceError, OperationalError, transaction
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.majelan.github.config import get_config
from plane.majelan.github.models import GithubDelivery
from plane.majelan.github.tasks import process_github_delivery

EVENTS = frozenset(
    {"pull_request", "pull_request_review", "create", "delete", "push", "check_suite", "deployment_status"}
)


def verify_signature(secret: bytes, body: bytes, header: str | None) -> bool:
    if not secret or not header:
        return False
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


class GithubWebhookEndpoint(APIView):
    """GitHub App deliveries: nothing touches the database before the signature is verified"""

    authentication_classes = []
    permission_classes = [AllowAny]
    # GitHub sends bursts; the anonymous throttle would refuse them.
    throttle_classes = []

    def post(self, request):
        config = get_config()
        if config is None:
            return Response(status=404)
        body = request.body
        if not verify_signature(config.webhook_secret, body, request.headers.get("X-Hub-Signature-256")):
            return Response(status=401)
        event = request.headers.get("X-GitHub-Event", "")
        if event not in EVENTS:
            return Response(status=202)
        # The signature covers the raw bytes, so parse them rather than request.data.
        payload = json.loads(body)
        try:
            delivery, created = GithubDelivery.objects.get_or_create(
                guid=request.headers.get("X-GitHub-Delivery", ""),
                defaults={"event": event, "action": payload.get("action") or "", "payload": payload},
            )
        except (OperationalError, InterfaceError):
            # GitHub records the failure; the night replay asks for it again.
            return Response(status=503)
        if created:
            transaction.on_commit(lambda: process_github_delivery.delay(str(delivery.id)))
        return Response(status=202)
