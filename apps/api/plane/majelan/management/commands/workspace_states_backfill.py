# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from crum import impersonate
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from plane.db.models import Project, State, User, Workspace
from plane.majelan.github import automation as github
from plane.majelan.github.models import GitProjectSettings
from plane.majelan.models import WorkspaceState
from plane.majelan.pages import automation as pages
from plane.majelan.pages.models import PageStatusSettings
from plane.majelan.workspace_states import SYNCED, apply_plan, plan_project


class Command(BaseCommand):
    help = (
        "Builds a workspace's state template from one project's states (INFRA-125), then links every project's "
        "states to it by name, creates the missing ones and reports the extra ones. Dry run unless --apply; "
        "rerunning it changes nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("--workspace", required=True, help="workspace slug")
        parser.add_argument("--from-project", required=True, help="identifier of the project whose states seed it")
        parser.add_argument("--as-user", help="email of the user recorded as author of the new rows")
        parser.add_argument("--apply", action="store_true", help="write the changes (default: print the plan)")

    def handle(self, *args, workspace, from_project, as_user, apply, **options):
        out = self.stdout.write
        workspace = Workspace.objects.get(slug=workspace)
        user = User.objects.get(email=as_user) if as_user else None
        with impersonate(user), transaction.atomic():
            templates = list(WorkspaceState.objects.filter(workspace=workspace))
            if templates:
                out(f"Template already set ({len(templates)} states); --from-project {from_project} not used")
            else:
                source = Project.objects.get(workspace=workspace, identifier=from_project)
                for state in State.objects.filter(project=source):
                    fields = {name: getattr(state, name) for name in SYNCED}
                    templates.append(
                        WorkspaceState.objects.create(workspace=workspace, default=state.default, **fields)
                    )
                    out(f"Template state: {state.name} ({state.group}, {state.color}, {state.sequence:g})")
            projects = list(Project.objects.filter(workspace=workspace).order_by("identifier"))
            before = {
                project.id: (github.effective_mapping(project), pages.effective_mapping(project))
                for project in projects
            }
            plans = [plan_project(project, templates) for project in projects]
            for plan in plans:
                out(
                    f"{plan.project.identifier}: link {len(plan.link)}, create {len(plan.create)}, "
                    f"update {len(plan.update)}, extra {len(plan.extra)}"
                )
                for template in plan.create:
                    out(f"  create {template.name}")
                for state, diff in plan.update:
                    out(
                        f"  update {state.name}: "
                        + ", ".join(f"{k} {getattr(state, k)!r} -> {v!r}" for k, v in diff.items())
                    )
                for state in plan.extra:
                    out(f"  EXTRA (left in place) {state.name} ({state.group})")
                for conflict in plan.conflicts:
                    out(f"  CONFLICT {conflict}")
            if any(plan.conflicts for plan in plans):
                raise CommandError("Conflicts above: nothing written")
            for plan in plans:
                apply_plan(plan)
            # New states can change which state a group's default automation target picks: keep today's targets
            for project in projects:
                git_before, page_before = before[project.id]
                if github.effective_mapping(project) != git_before:
                    GitProjectSettings.objects.update_or_create(project=project, defaults={"state_mapping": git_before})
                    out(f"{project.identifier}: GitHub state mapping stored as it was")
                if pages.effective_mapping(project) != page_before:
                    PageStatusSettings.objects.update_or_create(
                        project=project, defaults={"state_mapping": page_before}
                    )
                    out(f"{project.identifier}: page status mapping stored as it was")
            if not apply:
                transaction.set_rollback(True)
                out("Dry run: nothing written (pass --apply)")
            else:
                out("Applied")
