/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// Self-check of the project label rename (INFRA-134): `pnpm exec tsx scripts/project-label-check.ts`.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { renameProject, renameProjectInResource } from "../src/core/project-label";

const label = { en: { one: "Product", other: "Products" }, fr: { one: "Produit", other: "Produits" } };
const cases: [string, string, string][] = [
  ["en", "Projects", "Products"],
  ["en", "Create a project", "Create a product"],
  ["en", "PROJECT SETTINGS", "PRODUCT SETTINGS"],
  ["en", "Edit {project}", "Edit {project}"],
  ["en", "Synced to {project, select, other {x}}", "Synced to {project, select, other {x}}"],
  ["en", "{count, plural, one {Project} other {Projects}}", "{count, plural, one {Product} other {Products}}"],
  ["en", "{projectName} and project_id", "{projectName} and project_id"],
  ["fr", "Supprimer le projet {projectName}", "Supprimer le produit {projectName}"],
  ["fr", "Projets", "Produits"],
  ["fr", "projeté", "projeté"],
  ["de", "Projekte", "Projekte"],
];
for (const [language, input, expected] of cases) assert.equal(renameProject(input, language, label), expected, input);
assert.equal(renameProject("Projects", "en", {}), "Projects");
assert.equal(renameProject("the project", "en", { en: { one: "OKR", other: "OKRs" } }), "the OKR");

// Every en/fr string still parses the same ICU arguments after the rename.
const args = (text: string) =>
  [...text.matchAll(/(?<!(?:zero|one|two|few|many|other|=\d+)\s*)\{(\w+)[,}]/g)].map((m) => m[1]).sort();
const strings = (node: unknown): string[] =>
  typeof node === "string" ? [node] : node && typeof node === "object" ? Object.values(node).flatMap(strings) : [];
for (const language of ["en", "fr"]) {
  const dir = join(import.meta.dirname, "../src/locales", language);
  for (const file of readdirSync(dir)) {
    const before = JSON.parse(readFileSync(join(dir, file), "utf8"));
    const after = strings(renameProjectInResource(before, language, label));
    strings(before).forEach((text, i) => assert.deepEqual(args(after[i]), args(text), `${language}/${file}: ${text}`));
  }
}
console.log("project label: ok");
