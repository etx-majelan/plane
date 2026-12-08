# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
import requests
from cryptography.hazmat.primitives import serialization

from plane.majelan.github import client
from plane.majelan.github.config import get_config


def response(status=200, body=None, headers=None):
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(body if body is not None else {}).encode()
    r.headers = requests.structures.CaseInsensitiveDict(headers or {})
    return r


def expiry(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def request_mock(mocker):
    return mocker.patch("plane.majelan.github.client.requests.request")


def routes(token_minutes=60):
    def route(method, url, **kwargs):
        if url.endswith("/orgs/example-org/installation"):
            return response(body={"id": 99})
        if url.endswith("/app/installations/99/access_tokens"):
            return response(201, {"token": "t1", "expires_at": expiry(token_minutes)})
        return response(body={"ok": True})

    return route


def calls(request_mock, method, suffix):
    return [c for c in request_mock.call_args_list if c.args[0] == method and c.args[1].endswith(suffix)]


def test_app_jwt_claims(private_key_pem):
    config = get_config()
    now = int(time.time())
    token = client.app_jwt(config, now=now)
    public_key = (
        serialization.load_pem_private_key(private_key_pem.encode(), password=None)
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    claims = jwt.decode(token, public_key, algorithms=["RS256"])
    assert claims["iss"] == "12345"
    assert claims["iat"] == now - 60
    assert claims["exp"] - claims["iat"] == 600


def test_installation_token_cached(request_mock):
    request_mock.side_effect = routes()
    config = get_config()
    client.gh("GET", "/repos/example-org/app", config=config)
    client.gh("GET", "/repos/example-org/app", config=config)
    assert len(calls(request_mock, "POST", "/access_tokens")) == 1
    assert len(calls(request_mock, "GET", "/installation")) == 1
    api_call = calls(request_mock, "GET", "/repos/example-org/app")[-1]
    assert api_call.args[1] == "https://api.github.com/repos/example-org/app"
    assert api_call.kwargs["headers"]["Authorization"] == "Bearer t1"
    assert api_call.kwargs["headers"]["X-GitHub-Api-Version"] == "2022-11-28"
    assert api_call.kwargs["timeout"] == 10


def test_installation_token_refreshed_near_expiry(request_mock):
    request_mock.side_effect = routes(token_minutes=4)
    config = get_config()
    client.gh("GET", "/repos/example-org/app", config=config)
    client.gh("GET", "/repos/example-org/app", config=config)
    assert len(calls(request_mock, "POST", "/access_tokens")) == 2
    assert len(calls(request_mock, "GET", "/installation")) == 1


def test_app_call_uses_jwt(request_mock):
    request_mock.side_effect = routes()
    client.gh("GET", "/app/hook/deliveries", config=get_config(), app=True)
    assert len(calls(request_mock, "POST", "/access_tokens")) == 0
    assert request_mock.call_args.kwargs["headers"]["Authorization"].startswith("Bearer ey")


def test_paginate_follows_link_header(request_mock):
    next_url = "https://api.github.com/app/hook/deliveries?per_page=100&cursor=abc"
    request_mock.side_effect = [
        response(body=[{"id": 1}, {"id": 2}], headers={"Link": f'<{next_url}>; rel="next"'}),
        response(body=[{"id": 3}]),
    ]
    items = list(client.paginate("/app/hook/deliveries", config=get_config(), app=True))
    assert [item["id"] for item in items] == [1, 2, 3]
    first, second = request_mock.call_args_list
    assert first.kwargs["params"]["per_page"] == 100
    assert second.args[1] == next_url
    assert second.kwargs["params"] is None


def test_paginate_item_key(request_mock):
    request_mock.side_effect = lambda method, url, **kwargs: (
        response(body={"total_count": 1, "repositories": [{"id": 7}]})
        if url.endswith("/installation/repositories")
        else routes()(method, url, **kwargs)
    )
    items = list(client.paginate("/installation/repositories", config=get_config(), item_key="repositories"))
    assert items == [{"id": 7}]


def test_error_raises_github_error(request_mock):
    request_mock.return_value = response(422, {"message": "Reference already exists"})
    with pytest.raises(client.GithubError) as error:
        client.gh("POST", "/repos/example-org/app/git/refs", config=get_config(), app=True, json={})
    assert error.value.status == 422
    assert error.value.body == {"message": "Reference already exists"}
