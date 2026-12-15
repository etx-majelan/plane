/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// Keep in sync with apps/api/plane/majelan/work_item_template.py (the API turns it into the bug variant on a type Bug item)
const RULES_URL = "https://github.com/etx-majelan/plane/blob/main/docs/fork/work-item-template.md";
const SECTIONS = ["Context", "Goal", "Scope", "Acceptance criteria", "Examples", "Notes", "Open questions"];

export const WORK_ITEM_TEMPLATE_HTML =
  `<p>Fill every section, or write None. <a href="${RULES_URL}">Writing rules</a></p>` +
  SECTIONS.map((section) => `<h2>${section}</h2><p></p>`).join("");
