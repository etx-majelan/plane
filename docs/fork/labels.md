# Labels

## Workspace labels

A label with no project is a workspace label. Every project of the workspace lists it next to its own labels: the label pickers and filters, `GET /api/v1/workspaces/<slug>/projects/<id>/labels/` and the app's `projects/<id>/issue-labels/`. A work item in any project can carry it. The project's label settings list only its own labels.

Workspace admins manage them in Workspace settings > Labels, through `POST /api/workspaces/<slug>/majelan/labels/` and `PATCH`/`DELETE .../majelan/labels/<id>/`. A duplicate name answers 400 `{"name": ["LABEL_NAME_ALREADY_EXISTS"]}`. Members see the list. The project routes answer 404 on a workspace label, so a project admin cannot rename or delete one.

Upstream already allows `project = NULL` on `Label`, with a name unique across every NULL-project label of the instance (not per workspace). We run one workspace, so the fork keeps that constraint and has no migration.

## Who can create project labels

Project admins and members create labels: in the pickers (type a name that does not exist), in the project's label settings, and through `POST .../issue-labels/` (app) or `POST .../labels/` (v1). Guests get a 403. Renaming, recoloring, reordering, grouping and deleting stay with project admins, and so does the bulk creation route. Upstream keeps creation for admins too.

## A work item needs a label

Creating a work item without a label, or updating one so it ends with none, answers 400 with the field name: `{"label_ids": ["A work item needs at least one label"]}` on the app routes, `{"labels": [...]}` on v1. An update that does not send labels is checked against the labels the item already has, so a PATCH of the state on an old item with no label is refused until someone labels it.

Exempt: intake requests (and the state group `triage`), and drafts. The web modal asks for a label before it sends anything, so a draft saved from it needs one too.

Writes that skip the serializers are not checked: the GitHub and page-status automations, and the Django shell.

Automatic creators bring their own label:

- Slack: the modal's Labels field is required. `:ticket:` and `@Plane` add the project label named `Slack`, else the workspace label `Slack`, created on first use. An Edit from a link preview on an item with no label tells the person to label it in Plane first.
- Kiln: an item it files with no label, sub-tickets included, gets `Kiln`. Kiln finds the workspace label `Kiln`; without it, Kiln creates a project label of that name.

The rule lives in `plane/majelan/labels.py` (`check_has_label`, `usable_labels`, `fallback_label`).
