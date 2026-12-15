# Work items from an Approved page

The header of an Approved [page](page-status.md) shows a "Generate work items" button to the project members and admins who can edit the page. An AI agent reads the page and proposes work items; you pick the ones to create. Nothing is created before that, and nothing is written in the page.

## Using it

1. Click the button. The first click starts the agent, and the window shows what it is doing. A run takes a few minutes: you can close the window and come back, and anyone else who opens it sees the same run.
2. Review the proposals. Click a title to read its description and labels, and untick the ones you don't want.
3. Create the ticked ones. They are created in your name, with a link to the page, and the window shows their keys. The proposals you left stay there for later.

"Generate again" replaces the proposals with new ones. The agent is told which work items already came from the page, so that it does not propose them again.

Each created work item gets:

- the proposed title, description (the sections of the [work item template](work-item-template.md)) and priority;
- the proposed labels that exist in the project or the workspace, or the label `Page` when none does;
- as parent, the epic named in the page title, or the parent epic of the work item named there, when it is in the same project;
- the modules that have a link to the page.

Taking the page out of Approved hides the button and blocks creation; the proposals come back when it is approved again.

## What the agent gets

The agent `ai-agent-plane-work-items` of the [AI agents controller](https://github.com/etx-majelan/ai-agents-controller) gets the page body, the text of its comment threads with their authors' display names, the names of the labels it can use, and the work items that already link to the page. It reads no repository and no shared memory. Its instructions are in [etx-majelan/ai-agent-plane](https://github.com/etx-majelan/ai-agent-plane) (`work-items/`).

## Configuration

It uses the same `MX_AI_AGENTS_URL` and `MX_AI_AGENTS_TOKEN` as [Tech discovery](epic-discovery.md#configuration). Without either one the button does not show, which is the case on staging.

## How it works

The run is the fork setting `page_work_items:<page id>` on the project (`attempt`, `state`, `run_id`, `started_at`, `items`). No migration and no Celery task: the open window asks every 3 seconds, and that request reads the controller. Every write takes the row lock a page status change takes, and a late answer never replaces a newer attempt or a finished run. A run still going after 40 minutes is cancelled the next time someone opens the window.

Routes, under `/api/workspaces/<slug>/projects/<id>/pages/<page id>/` (admins and members):

| Route                     | Does                                                                                                                      |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `GET work-items/`         | the run's `state` (`running`, `ready`, `failed` or null), `steps`, `attempt` and `items`, and whether it is `available`   |
| `POST work-items/`        | starts a run, or returns the one in progress                                                                              |
| `POST work-items/accept/` | `{"attempt": 1, "indices": [0, 2]}` creates those proposals: all or none, skipping the ones that already have a work item |

Code: `plane/majelan/pages/work_items.py` and `work_item_views.py`, web `components/majelan/pages/work-items-control.tsx`. Tests: `plane/tests/contract/app/majelan/test_page_work_items.py`.
