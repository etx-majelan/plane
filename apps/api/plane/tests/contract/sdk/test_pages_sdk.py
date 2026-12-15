# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from .test_epics_initiatives_sdk import client, project, sdk  # noqa: F401
from plane.tests.contract.api.majelan.test_pages import BODY, NEW_HTML, live  # noqa: F401


@pytest.fixture(autouse=True)
def no_side_effects(mock_celery):
    yield


@pytest.mark.contract
@pytest.mark.django_db(transaction=True)
def test_pages(client, workspace, project, live, create_user):  # noqa: F811
    slug, pid = workspace.slug, str(project.id)

    page = client.pages.create_project_page(slug, pid, sdk.CreatePage(name="P", description_html=BODY))
    assert (page.name, page.description_html, page.projects) == ("P", BODY, [pid])
    assert page.owned_by == str(create_user.id)
    with pytest.raises(sdk.HttpError) as error:
        client.pages.create_workspace_page(slug, sdk.CreatePage(name="P", description_html=BODY))
    assert error.value.status_code == 400

    assert client.pages.retrieve_workspace_page(slug, page.id).id == page.id
    assert [p.id for p in client.pages.list_workspace_pages(slug).results] == [page.id]
    assert client.pages.list_project_pages(slug, pid).total_count == 1

    changes = sdk.UpdatePage(name="P2", description_html=NEW_HTML)
    assert client.pages.update_project_page(slug, pid, page.id, changes).description_html == NEW_HTML
    assert client.pages.update_workspace_page(slug, page.id, sdk.UpdatePage(name="P3")).name == "P3"

    client.pages.archive_project_page(slug, pid, page.id)
    client.pages.unarchive_project_page(slug, pid, page.id)
    assert client.pages.retrieve_project_page(slug, pid, page.id).archived_at is None
    client.pages.archive_workspace_page(slug, page.id)
    client.pages.delete_workspace_page(slug, page.id)
    assert client.pages.list_project_pages(slug, pid).results == []
