# Monthly cycles

Every project plans by calendar month: one cycle per month, a work phase, then a buffer week for the retro.

A daily beat task, `check-every-day-to-create-monthly-cycles` at 16:10 UTC, does two things in every project that is not archived:

- it turns cycles on (`cycle_view`), including in a project where an admin turned them off;
- it creates the current and the next month's cycle when they are missing, so next month's cycle exists all month long.

A cycle is named after its month ("February 2027") and runs from the 1st at 00:00 to the last day at 23:59 in the project's timezone, so a year's cycles cover 1 January to 31 December with no gap and no overlap. The project's timezone, not Europe/Paris: the web shows the date part of the value the API converts to the project's timezone, and all our projects are on UTC, so a cycle starting at midnight Paris time would show as starting on the last day of the previous month.

The description gives both phases, e.g. `Work: 1-21 Feb. Buffer: 22-28 Feb.` The buffer is the month's last 5 working days and runs from the first of them to the last day of the month; the work phase is everything before it (14 to 18 working days from 2027 to 2030). Working days are Monday to Friday minus French public holidays; Whit Monday is worked (solidarity day). A Plane cycle has one start and one end date, so the buffer lives in the description, not in a second cycle.

The task owns the cycles it creates through `external_source = "majelan-monthly"` and `external_id = "YYYY-MM"`. It skips a month when another cycle of the project overlaps it (the same rule as the cycle API's date check) and logs it, and it does not recreate a monthly cycle someone deleted. Owner and author: the project lead, else the workspace owner.

Code: `plane/majelan/cycles.py`. Tests: `plane/tests/unit/majelan/test_monthly_cycles.py`, which checks the 2027 dates agreed on 2026-12-14.

## Target month on epics

An epic can be planned by month (INFRA-127). Its Planning section, in the detail page and the peek view, has a target month picker next to the epic's start and due dates, which stay: the team fills one or the other (decision of 2026-12-15). The section shows:

- the quarter, `Q1 2027`, taken from the target month, else from the start date, else from the due date;
- the project's monthly cycle for that month, linked, or "not created yet" until the daily task creates it (a month's cycle exists from the start of the previous month).

The epic list groups epics by quarter, oldest first, with the epics that have no quarter last, as soon as one epic has a quarter.

Setting the month does not add the epic to the cycle and does not record a history entry. The month is the fork setting `target_month` on the epic (`"YYYY-MM"`, or null once cleared); no migration.

API: `GET` and `POST {"month": "2027-03" | null}` on `/api/workspaces/<slug>/projects/<id>/epics/<epic id>/target-month/` (POST: admins and members; 400 for anything but `YYYY-MM` or null; 404 for a work item that is not an epic), answering `{"month", "quarter", "cycle": {"id", "name"} | null}`. The epic list (`epics-progress/`, and the v1 `epics/` endpoints) carries `target_month` and `quarter` on each epic.

Code: `plane/majelan/epic_month.py`, web `components/majelan/epics/month-panel.tsx` and `epic-list.tsx`. Tests: `plane/tests/contract/app/majelan/test_epic_target_month.py`.
