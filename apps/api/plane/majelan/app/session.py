# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.app.views.base import BaseAPIView as AppBaseAPIView
from plane.authentication.session import BaseSessionAuthentication


class SessionMixin:
    """Serves a v1 view to the web app: cookie session instead of an API key."""

    authentication_classes = [BaseSessionAuthentication]

    def get_throttles(self):
        # The v1 ApiKeyRateThrottle is keyed on the API key, which a session request does not carry.
        return AppBaseAPIView.get_throttles(self)
