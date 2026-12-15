# Workflow rules

Project admins write rules in Project settings > Automations: when a work item's state changes or a label is added, set a state, assign someone or add a label. A project starts with no rules. Rules belong to one project; the workspace imposes none.

## A rule

| Part    | Choices                                                                                                 |
| ------- | ------------------------------------------------------------------------------------------------------- |
| When    | the state changed (to one state, or any), or a label was added (one label, or any)                      |
| Only if | the work item has a given type (or none), and carries a given label. Both are optional                  |
| Then    | set the state of the work item or of its parent, assign one project member, add one label. At least one |

The assignee is added to the existing ones. Guests and deactivated members cannot be picked, the same rule as the assignee picker.

A rule that sets the parent's state runs as soon as one sub-work item matches. There is no "when all sub-work items are done" condition.

## When rules run

Upstream's `issue_activity` task writes the history rows of every change, and the rules hang off it. They run a moment after the change, in their own task, so a failing rule never undoes or delays the change itself.

| Change                                          | Runs rules                                                             |
| ----------------------------------------------- | ---------------------------------------------------------------------- |
| Web app, API v1, MCP, epics                     | yes                                                                    |
| GitHub integration, page status, Slack          | yes                                                                    |
| Auto-close of inactive work items               | yes                                                                    |
| Creating a work item with labels                | yes, as labels added. The first state does not count as a state change |
| A change made by a rule                         | no                                                                     |
| Accepting an intake request                     | no: upstream writes no state row for it                                |
| Moving a work item to another project           | no                                                                     |
| Triage requests, drafts and archived work items | no                                                                     |
| Django shell, seeds and SQL                     | no                                                                     |

Matching rules run from top to bottom. When two of them set the same state, the last one wins. A rule looks at the work item as it is when the rule runs: if someone moved it again or removed the label in the meantime, the rule does nothing.

What a rule changes never starts a rule, in the same project or on the parent. Two rules that send a work item from A to B and from B to A move it once.

A rule leaves the state alone when GitHub drives it ([state lock](github-integration.md#state-lock)), on the work item or on its parent; it still assigns and labels. It does not touch a parent in another project.

## Credit

Each rule has its own bot user, named `Rule: <rule name>`, which signs the history rows, the notifications and the Slack posts. The bot is created the first time the rule changes something and follows the rule's name after that.

## Deleted states, labels, types and members

The API checks that everything a rule names belongs to the project. When one of them is deleted later, or the assignee leaves the project, the whole rule stops running and the settings page flags it. A workspace state that a rule uses cannot be deleted: the API answers 400 and names the projects ([workspace-states.md](workspace-states.md)).

## Data and code

The rules are the fork setting `workflow_rules` on the project, a JSON list, so there is no table or migration. Routes, for project admins: `GET/POST /api/workspaces/<slug>/projects/<id>/workflow-rules/`, `PUT/DELETE .../workflow-rules/<rule_id>/`.

Code: `plane/majelan/workflow_rules.py`, `plane/majelan/app/workflow_rules.py`, `apps/web/components/majelan/workflow-rules.tsx`. Tests: `plane/tests/contract/app/majelan/test_workflow_rules.py`.
