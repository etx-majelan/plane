# Page status

A project page has a status: Draft, In review, Changes requested, Approved or Rejected. Put a work item's key in the title of the page that holds its plan or spec, and the page's status moves that work item, as a pull request does with the [GitHub integration](github-integration.md). Plane Community Edition has no link between pages and work items ("Link pages" is a paid feature).

## Using it

- Write the work item's key in the page title, for example "OPS-42 Backup plan for the build cache". The page header then shows the status menu next to the lock, and a link to each work item the title names.
- Change the status from the menu when the page is ready for review, approved or rejected. Project admins and members can change it on any page they can edit. A locked page can change status; an archived one cannot.
- A page with open [comment threads](page-comments.md) cannot be set to Approved: resolve them first. The menu says how many are open and opens the Comments tab.
- An Approved page can give its work items: "Generate work items" in its header ([page-work-items.md](page-work-items.md)).
- A key written in the page body only links the page: it shows in that work item's Pages section and moves nothing, so a plan can cite the work items it plans without moving them.
- Each work item has a Pages section, after Development, listing the pages of its project that cite its key and that you can open, with their status. Pages whose title names the work item come first, marked "Moves this work item". Guests do not see the section.
- The Pages list filters on modules and epics (Filters menu). A page belongs to a module when the module has a link to the page, and to an epic when it cites the epic's key, title or body, as in the epic's Pages section. Pages tied only to the epic's child work items do not match. "Add page" opens the creation form, whose optional Module field adds that link for you.

## Categories and tags

Pages of a project can be filed in categories and tagged (INFRA-130).

- A category is a list of its own, per project, not a parent page. A page has at most one. The page header shows a Category menu next to the status: project admins and members pick the category there, and project admins also create one (type its name in the search and press Enter) or delete the page's current one. Deleting a category keeps its pages, without a category.
- In the sidebar, under each project's Pages entry, the categories that hold pages you can open are listed as a tree: click a category to show its pages. Pages without a category and archived pages are only in the Pages list.
- Tags are the project's labels, the ones work items use. The page header shows a Labels menu next to the category, and the Pages list filters on them (Filters menu > Labels; a page matches when it carries one of the selected labels).
- Neither changes on a locked or archived page. Guests see both menus but cannot change them.

## What moves, and when

Only a status change moves work items. It moves every work item the title names, in those of the page's projects where you are a member or an admin, to the state the project maps to the new status:

| Status            | Default state             |
| ----------------- | ------------------------- |
| Draft             | the first Started state   |
| In review         | no change                 |
| Changes requested | no change                 |
| Approved          | the first Completed state |
| Rejected          | the first Cancelled state |

- A work item only moves forward: by state group (Triage, Backlog, Unstarted, Started, Completed), then by position in Project settings > States.
- A page sent back from In review to Draft is the exception: its work items leave the In review state for the Draft state. A page going from Changes requested back to In review likewise takes its work items out of the Changes requested state. With the default mapping In review has no state, so nothing moves back, but a work item not started yet still moves forward to the first Started state.
- Rejected cancels a work item that is still open. A completed work item stays completed, so a page approved and then rejected leaves its work item done.
- A work item or epic in the Discovery state waits for its discovery page. Approved moves it to the first Unstarted state (Todo), whatever the project maps Approved to; Rejected cancels it as above; Draft, In review and Changes requested leave it in Discovery. The state is found by its name, so keep it named "Discovery". Every project has it: new projects get it with the default states (Backlog group, between Backlog and Todo).
- Renaming a page, duplicating it or editing its body moves nothing: a half-typed key would move the wrong work item. A key added to the title moves its work item at the page's next status change. The header's links follow the title a second after you stop typing, and a status change moves the work items of the title on screen, even if Plane has not saved it yet.
- The work item's history names the person who changed the status, and Plane notifies its subscribers as for any state change.

By default Approved closes the work item, which fits a work item that only asks for the plan. When the same work item also covers the implementation, map Approved to No change or to a Started state.

## Reviewers

A page can name reviewers, as a pull request does. A reviewer is an active member or admin of the project; guests cannot review. The reviewers popover next to the status badge lists each one as pending, approved or changes requested.

- Add reviewers from the popover while the page is Draft, In review or Changes requested. Reviewers added to a Draft are not notified until someone clicks "Ready for review".
- "Ready for review" puts the page In review and asks every reviewer who has not approved. It also adds the creator of each work item named in the title, unless that is you, or they are not a member of the project. It needs at least one reviewer.
- A reviewer approves or requests changes from the popover. One request for changes makes the page Changes requested. When every reviewer has approved, the page becomes Approved and its work items move.
- "Re-request review" returns a Changes requested page to In review: those reviewers become pending, and approvals stay.
- Open [comment threads](page-comments.md) hold the page In review even after every reviewer approved; resolving the last thread approves it, as the person who resolved it.
- An approval survives later edits to the page. The popover marks it "Edited since approval" when the title or text changed after the reviewer approved.
- Notifications: a reviewer is told when a review is requested; the page owner and the person who marked it ready are told of an approval, a request for changes, and the final approval.
- A reviewer who left the project is still listed and can be removed, but no longer counts toward approval.
- Anyone who can edit reviewers can remove one, except a reviewer whose state is "changes requested": only that reviewer or a project admin can remove that veto.
- A private page accepts only its owner as a reviewer, and "Ready for review" skips a work item creator who could not be added on that rule. A page made private after reviewers were added keeps them; remove them by hand.

Once a page has active reviewers the reviews set the status. The status menu then offers Draft to everyone, which keeps the reviews and clears "ready". Only project admins can set Approved (open threads still block it) or Rejected, and the page records the forced change. Approved and Rejected end the review: add or remove reviewers and reviews are refused until the page goes back to Draft. A page sent back to Draft and marked ready again is approved at once when every kept review is an approval.

Reviews are stored in `PageReviewer` rows and new `PageStatus` fields (migration `majelan/0005`). A page without reviewers works as before.

## Project settings

Project admins set the mapping in Project settings > Page status: a state for each status, or No change. These settings are separate from the GitHub ones, and page status works without the GitHub integration.

A project can add a review state, for example "Waiting review" in the Started group after In Progress, and map In review to it. Changes requested can have a state of its own in the same way; it must sort after the In review state (state sequence), or work items do not move. If GitHub's "Review requested" maps to the same state, a page sent back to Draft takes its work item out of review even while the pull request still waits for review.
