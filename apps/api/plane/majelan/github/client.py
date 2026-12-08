# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The only module that calls the GitHub API, as the App (JWT) or as its installation (token)"""

import time
from collections.abc import Iterator
from datetime import datetime, timedelta

import jwt
import requests
from django.core.cache import cache
from django.utils import timezone

from plane.majelan.github.config import GithubConfig

API = "https://api.github.com"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
TIMEOUT = 10
INSTALLATION_ID_KEY = "majelan:github:installation_id"
INSTALLATION_TOKEN_KEY = "majelan:github:installation_token"


class GithubError(Exception):
    def __init__(self, status: int, body: dict | str):
        super().__init__(f"GitHub API answered {status}: {body}")
        self.status = status
        self.body = body


def app_jwt(config: GithubConfig, now: int | None = None) -> str:
    now = int(time.time()) if now is None else now
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": config.app_id}, config.private_key, algorithm="RS256")


def _request(method, url, *, token, params=None, json=None) -> requests.Response:
    headers = {**HEADERS, "Authorization": f"Bearer {token}"}
    response = requests.request(method, url, headers=headers, params=params, json=json, timeout=TIMEOUT)
    if response.status_code >= 400:
        try:
            body = response.json()
        except ValueError:
            body = response.text
        raise GithubError(response.status_code, body)
    return response


def installation_token(config: GithubConfig) -> str:
    cached = cache.get(INSTALLATION_TOKEN_KEY)
    if cached and cached["expires_at"] - timedelta(minutes=5) > timezone.now():
        return cached["token"]
    installation_id = cache.get(INSTALLATION_ID_KEY)
    if installation_id is None:
        installation_id = _request("GET", f"{API}/orgs/{config.org}/installation", token=app_jwt(config)).json()["id"]
        cache.set(INSTALLATION_ID_KEY, installation_id, timeout=None)
    data = _request("POST", f"{API}/app/installations/{installation_id}/access_tokens", token=app_jwt(config)).json()
    expires_at = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
    cache.set(INSTALLATION_TOKEN_KEY, {"token": data["token"], "expires_at": expires_at}, timeout=None)
    return data["token"]


def gh(
    method: str,
    path: str,
    *,
    config: GithubConfig,
    app: bool = False,
    params: dict | None = None,
    json: dict | None = None,
) -> requests.Response:
    """One API call; path is relative to the API root, or a full URL (a Link header's)"""
    token = app_jwt(config) if app else installation_token(config)
    url = path if path.startswith("https://") else API + path
    return _request(method, url, token=token, params=params, json=json)


def paginate(
    path: str,
    *,
    config: GithubConfig,
    app: bool = False,
    params: dict | None = None,
    item_key: str | None = None,
) -> Iterator[dict]:
    url, params = path, {**(params or {}), "per_page": 100}
    while url:
        response = gh("GET", url, config=config, app=app, params=params)
        data = response.json()
        yield from data[item_key] if item_key else data
        # The next URL carries every query parameter.
        url, params = response.links.get("next", {}).get("url"), None
