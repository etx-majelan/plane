# Workspace states

A workspace can impose one set of states on all its projects (INFRA-125, part 1 of 3), then the automations that point at them (part 2, [below](#automations)) and one estimate (part 3, [below](#estimates)). The workspace keeps a template of states, and each project keeps its own `State` rows, each one linked to a template state. Work items still point at their project's state, so nothing upstream changes for them.

## Behaviour

- Workspace admins edit the template in Workspace settings > States: add, rename, recolour, move to another group, reorder, mark as default. Each change reaches every project of the workspace (archived ones included) in the same request.
- Adding a template state links a project state of the same name (case-insensitive) when the project has one, otherwise it creates the state in the project.
- Deleting a template state is refused while any project still has work items in its copy (archived and draft items count), or a [workflow rule](workflow-rules.md) names it. Otherwise every copy is deleted with it. The default state cannot be deleted.
- A change that would break a project is refused with 400 and the project named: a rename onto the name of another state the project has, or linking a project state that holds work items in another group.
- A new project gets the template instead of Plane's default states (Triage stays, intake needs it).
- Once the workspace has a template, project state settings are read-only and link to the workspace page, and the project state routes refuse writes with 400 (`StateViewSet` create, update, mark default, delete; v1 `states/` POST, PATCH, DELETE). A workspace without a template keeps upstream behaviour.

Triage states are left out of the template, the sync and the lock.

## Data

`majelan_workspace_states` (`WorkspaceState`: name, description, color, group, sequence, default; name unique per workspace, case-insensitive) and `majelan_project_state_links` (`ProjectStateLink`: template, project, state; one link per state and per template and project). The pair (template, project) resolves a template state in a project, which is how the workspace automations below are keyed. Routes: `GET/POST /api/workspaces/<slug>/majelan/states/`, `PATCH/DELETE .../majelan/states/<id>/` (PATCH `{"default": true}` marks the default). Code: `plane/majelan/workspace_states.py`.

## Backfill

Existing workspaces have no template until the backfill runs, so nothing changes for them before it:

```bash
python manage.py workspace_states_backfill --workspace <slug> --from-project <IDENTIFIER>            # dry run, prints the plan
python manage.py workspace_states_backfill --workspace <slug> --from-project <IDENTIFIER> --as-user <email> --apply
```

It copies the source project's states into the template, then per project links states by name, aligns their colour, group, order and description, creates the missing ones and lists the extra ones, which stay in place (no state deleted, no item moved). It stops without writing on any conflict. New states can change which state is first in a group, which is the default target of the GitHub connector and the page status: the backfill stores the old targets of each project whose targets would move. A second run changes nothing.

## Automations

Once the workspace has states, admins set in Workspace settings > Automations what every project follows (part 2):

- the GitHub state mapping (event -> workspace state) and the page-status mapping (status -> workspace state);
- auto-archive and auto-close (months, 0 = off) and the auto-close state (a cancelled workspace state, or none for each project's first cancelled state).

The values live in the fork settings table at workspace scope (keys `github_state_mapping`, `page_status_mapping`, `automations`), so no migration. A mapping holds workspace state ids and is resolved per project through `ProjectStateLink(template, project)` each time it is read; a template state with no copy in a project resolves to no change. Auto-archive and auto-close are written onto every project's `archive_in`, `close_in` and `default_state` (archived projects included, new projects at creation), where upstream's daily task reads them.

There is no per-project override. Until the workspace stores a mapping, each project keeps its own (a workspace without states keeps upstream behaviour). Once it is stored, the project's mapping PATCH (GitHub `state_mapping`, page-status settings) answers 400 and the project settings show it read-only with a link; repositories stay per project. Once auto-archive/auto-close are stored, a project PATCH (app or v1) that changes `archive_in`, `close_in` or `default_state` answers 400; unchanged values and other fields go through. A template state used by a workspace mapping or as the auto-close state cannot be deleted. Route: `GET/PATCH /api/workspaces/<slug>/majelan/automations/` (PATCH by workspace admins, any of the three keys; a mapping is replaced whole). Code: `plane/majelan/workspace_automations.py`.

## Estimates

Workspace admins set one estimate system (points, categories or time in minutes) and 2 to 6 points in Workspace settings > Estimates (part 3). It does not need workspace states. The value lives in the fork settings table at workspace scope (key `estimate`, `{type, points: [{key, value}]}`, keys 1..n in order), so no migration.

Each project keeps its own `Estimate` and `EstimatePoint` rows, because work items point at them. Saving writes the workspace estimate onto every project (archived ones included) and new projects take it at creation: the project's active estimate (or a new one) gets the type, its points are matched by key, values are updated in place, missing keys are created and extra keys deleted. A work item therefore keeps its point row, and shows the new value when a point's value changes. Refused with 400: removing a point that a work item carries, and changing the system while any work item carries an estimate.

There is no per-project override. Once the workspace stores an estimate, the project estimate writes (app `BulkEstimatePointEndpoint` and `EstimatePointEndpoint`) and a project PATCH that changes `estimate` (app or v1, which is how the disable switch turns estimates off) answer 400; the project's estimate settings show a notice with a link and are read-only. The v1 estimate views carry the same guard, but upstream does not route them (404). A workspace without the setting keeps upstream behaviour. Route: `GET/PATCH /api/workspaces/<slug>/majelan/estimate/` (PATCH by workspace admins, body `{"estimate": {...}}`). Code: `plane/majelan/workspace_estimates.py`.
