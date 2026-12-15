# Work item template

A new work item starts from a fixed template, so every item carries what a reader, person or AI agent, needs to act on it. This page holds the template and its writing rules; the template's first line links here.

## The template

Every work item body uses these sections, in this order, with these English headings.

| Section             | Content                                                                                                             |
| ------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Context             | Why this work exists, in 2-3 sentences a newcomer understands. Link the source: page, thread, incident, PR.         |
| Goal                | One sentence: what is true once this is done.                                                                       |
| Scope               | In: what this item changes. Out: what a reader might expect here but this item does not do (or which item does it). |
| Acceptance criteria | One checkable statement per line, observable from outside (a test, a screen, a command output).                     |
| Examples            | When I &lt;action&gt;, I see &lt;result&gt;.                                                                        |
| Notes               | Constraints, known pitfalls, related code, docs or work items. "None" if empty.                                     |
| Open questions      | The question, and who decides. "None" if empty.                                                                     |

For a bug, three sections replace Goal, Scope and Examples:

| Section            | Content                                                                                           |
| ------------------ | ------------------------------------------------------------------------------------------------- |
| What happens       | Steps to reproduce, numbered, with the environment (production, staging) and the version or date. |
| What should happen | The expected result.                                                                              |
| Evidence           | Error message, log line or request ID as text; a screenshot only in addition.                     |

## Writing rules

- Fields, not prose: type, priority, labels, estimate, parent, module, cycle and blocking relations go in Plane's fields. The body never repeats them.
- Fixed English headings, always present. An empty section says "None", so a reader (person or agent) knows it was considered.
- Self-contained: the item can be understood without opening the source page; the link is there to go further.
- One item, one outcome: delivered by one pull request or one operation. Larger work becomes an epic with sub-items.
- Text over pictures: anything that matters in a screenshot is also written as text.
- Name things exactly: work item keys (INFRA-12), repository names, file paths, URLs; no "the usual service" or "as discussed".
- Acceptance criteria can be checked by someone who did not write the item.

## Where the template is filled in

- Web app: the create work item modal (work items, epics, drafts) opens with the default template in the description. "Create more" puts it back after each save.
- API and every other creator: `POST` to the v1 `work-items/` route or the web app's `issues/` route (quick add in the list, kanban and spreadsheet layouts, intake, epics) with no description, or an empty one (`<p></p>`), stores the template. A description sent by the caller is kept as is, and so is any update: only the create fills it.
- Bug variant: a work item created with a label named `type Bug` (any case, the project label the Jira import created) gets the bug variant. The web modal shows the default template; if it is saved untouched (same text) on a `type Bug` item, the API swaps it for the bug variant. A template the author already started to fill is kept.

The template lives in `apps/api/plane/majelan/work_item_template.py` and, for the modal, `apps/web/components/majelan/work-items/template.ts`: change both together.
