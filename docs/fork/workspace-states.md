# Workspace states

A workspace can impose one set of states on all its projects (INFRA-125, part 1 of 3; automations, the GitHub mapping and estimates come next). The workspace keeps a template of states, and each project keeps its own `State` rows, each one linked to a template state. Work items still point at their project's state, so nothing upstream changes for them.

## Behaviour

- Workspace admins edit the template in Workspace settings > States: add, rename, recolour, move to another group, reorder, mark as default. Each change reaches every project of the workspace (archived ones included) in the same request.
- Adding a template state links a project state of the same name (case-insensitive) when the project has one, otherwise it creates the state in the project.
- Deleting a template state is refused while any project still has work items in its copy (archived and draft items count). Otherwise every copy is deleted with it. The default state cannot be deleted.
- A change that would break a project is refused with 400 and the project named: a rename onto the name of another state the project has, or linking a project state that holds work items in another group.
- A new project gets the template instead of Plane's default states (Triage stays, intake needs it).
- Once the workspace has a template, project state settings are read-only and link to the workspace page, and the project state routes refuse writes with 400 (`StateViewSet` create, update, mark default, delete; v1 `states/` POST, PATCH, DELETE). A workspace without a template keeps upstream behaviour.

Triage states are left out of the template, the sync and the lock.

## Data

`majelan_workspace_states` (`WorkspaceState`: name, description, color, group, sequence, default; name unique per workspace, case-insensitive) and `majelan_project_state_links` (`ProjectStateLink`: template, project, state; one link per state and per template and project). The pair (template, project) resolves a template state in a project, which is how part 2 will key the workspace GitHub mapping. Routes: `GET/POST /api/workspaces/<slug>/majelan/states/`, `PATCH/DELETE .../majelan/states/<id>/` (PATCH `{"default": true}` marks the default). Code: `plane/majelan/workspace_states.py`.

## Backfill

Existing workspaces have no template until the backfill runs, so nothing changes for them before it:

```bash
python manage.py workspace_states_backfill --workspace <slug> --from-project <IDENTIFIER>            # dry run, prints the plan
python manage.py workspace_states_backfill --workspace <slug> --from-project <IDENTIFIER> --as-user <email> --apply
```

It copies the source project's states into the template, then per project links states by name, aligns their colour, group, order and description, creates the missing ones and lists the extra ones, which stay in place (no state deleted, no item moved). It stops without writing on any conflict. New states can change which state is first in a group, which is the default target of the GitHub connector and the page status: the backfill stores the old targets of each project whose targets would move. A second run changes nothing.
