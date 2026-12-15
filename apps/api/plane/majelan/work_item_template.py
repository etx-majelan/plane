# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.utils.html import strip_tags

from plane.db.models import Label

RULES_URL = "https://github.com/etx-majelan/plane/blob/main/docs/fork/work-item-template.md"
SECTIONS = ("Context", "Goal", "Scope", "Acceptance criteria", "Examples", "Notes", "Open questions")
BUG_SECTIONS = tuple(
    {"Goal": "What happens", "Scope": "What should happen", "Examples": "Evidence"}.get(s, s) for s in SECTIONS
)
BUG_LABEL = "type Bug"


def template_html(sections):
    # Keep in sync with apps/web/components/majelan/work-items/template.ts
    intro = f'<p>Fill every section, or write None. <a href="{RULES_URL}">Writing rules</a></p>'
    return intro + "".join(f"<h2>{section}</h2><p></p>" for section in sections)


DEFAULT_HTML = template_html(SECTIONS)
BUG_HTML = template_html(BUG_SECTIONS)


def _text(html):
    return " ".join(strip_tags(html or "").split())


def apply_template(validated_data, label_ids):
    """Called by the create serializers: an empty body, or the untouched default template on a bug, gets one."""
    if validated_data.get("description_binary"):
        return
    html = validated_data.get("description_html")
    if html and html.strip() != "<p></p>" and _text(html) != _text(DEFAULT_HTML):
        return
    is_bug = bool(label_ids) and Label.objects.filter(id__in=label_ids, name__iexact=BUG_LABEL).exists()
    validated_data["description_html"] = BUG_HTML if is_bug else DEFAULT_HTML
