/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// Workspace label replacing the word "project" in the UI strings (INFRA-134).
export type TProjectLabelForms = { one: string; other: string };
export type TProjectLabel = Partial<Record<"en" | "fr", TProjectLabelForms>>;

// The word each locale renames; other locales keep theirs.
const WORDS: Record<keyof TProjectLabel, TProjectLabelForms> = {
  en: { one: "project", other: "projects" },
  fr: { one: "projet", other: "projets" },
};

let current: TProjectLabel = {};

export const getProjectLabel = (): TProjectLabel => current;
export const setProjectLabelValue = (label: TProjectLabel | null | undefined) => {
  current = label ?? {};
};

// Keeps the case of the replaced word: project -> product, Project -> Product, PROJECT -> PRODUCT.
// An acronym label (OKR) is left as typed in lower-case text.
const withCase = (word: string, label: string) => {
  if (word === word.toUpperCase()) return label.toUpperCase();
  if (word[0] === word[0].toUpperCase()) return label[0].toUpperCase() + label.slice(1);
  const isAcronym = label.length > 1 && label[1] === label[1].toUpperCase() && label[1] !== label[1].toLowerCase();
  return isAcronym ? label : label[0].toLowerCase() + label.slice(1);
};

// `{project}` is an ICU argument and must keep its name; `one {Project}` is plural text.
const isArgument = (text: string, start: number, end: number) =>
  text[start - 1] === "{" &&
  /[},]/.test(text[end] ?? "") &&
  !/(?:zero|one|two|few|many|other|=\d+)\s*$/.test(text.slice(0, start - 1));

export const renameProject = (text: string, language: string, label: TProjectLabel = current): string => {
  const forms = label[language as keyof TProjectLabel];
  const words = WORDS[language as keyof TProjectLabel];
  if (!forms || !words) return text;
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}_])(${words.one})(s?)(?![\\p{L}\\p{N}_])`, "giu");
  return text.replace(pattern, (match: string, _word: string, plural: string, offset: number) =>
    isArgument(text, offset, offset + match.length) ? match : withCase(match, plural ? forms.other : forms.one)
  );
};

// Applied to each namespace file as it loads, so strings added upstream are renamed too.
export const renameProjectInResource = (
  resource: unknown,
  language: string,
  label: TProjectLabel = current
): unknown => {
  if (!label[language as keyof TProjectLabel]) return resource;
  if (typeof resource === "string") return renameProject(resource, language, label);
  if (Array.isArray(resource)) return resource.map((item) => renameProjectInResource(item, language, label));
  if (resource && typeof resource === "object")
    return Object.fromEntries(
      Object.entries(resource).map(([key, value]) => [key, renameProjectInResource(value, language, label)])
    );
  return resource;
};
