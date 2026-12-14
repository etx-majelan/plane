# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import User, WorkspaceMember

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

URL = "/api/workspaces/{slug}/majelan/project-label/"
PRODUCT = {"en": {"one": "Product", "other": "Products"}, "fr": {"one": "Produit", "other": "Produits"}}


def test_no_label_by_default(session_client, workspace):
    response = session_client.get(URL.format(slug=workspace.slug))
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"label": {}}


def test_admin_sets_and_resets_the_label(session_client, workspace):
    url = URL.format(slug=workspace.slug)
    padded = {"en": {"one": " Product ", "other": "Products"}, "fr": PRODUCT["fr"]}
    response = session_client.put(url, {"label": padded}, format="json")
    assert response.status_code == status.HTTP_200_OK, response.content
    assert session_client.get(url).json() == {"label": PRODUCT}

    # Empty forms reset a language to its default word
    response = session_client.put(url, {"label": {"en": {"one": "", "other": ""}, "fr": PRODUCT["fr"]}}, format="json")
    assert response.json() == {"label": {"fr": PRODUCT["fr"]}}
    assert session_client.put(url, {"label": {}}, format="json").json() == {"label": {}}


@pytest.mark.parametrize(
    "label",
    [
        {"de": {"one": "Produkt", "other": "Produkte"}},
        {"en": {"one": "Product"}},
        {"en": {"one": "Product", "other": ""}},
        {"en": {"one": "{Product}", "other": "Products"}},
        {"en": {"one": "x" * 41, "other": "Products"}},
        {"en": {"one": 1, "other": "Products"}},
        "Products",
    ],
)
def test_invalid_labels_are_refused(session_client, workspace, label):
    response = session_client.put(URL.format(slug=workspace.slug), {"label": label}, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_members_read_but_cannot_write(workspace):
    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    url = URL.format(slug=workspace.slug)
    assert client.get(url).status_code == status.HTTP_200_OK
    assert client.put(url, {"label": PRODUCT}, format="json").status_code == status.HTTP_403_FORBIDDEN
