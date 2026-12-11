/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source-level checks for the Mermaid renderer port (makeplane/plane#9787).
const editorRoot = path.resolve(import.meta.dirname, "../../..");
const repoRoot = path.resolve(editorRoot, "../..");
const read = (...p: string[]) => readFileSync(path.join(repoRoot, ...p), "utf8");
const code = (file: string) => read("packages/editor/src/extensions/code", file);

describe("mermaid dependency", () => {
  it("pins mermaid in the catalog and uses it from the editor", () => {
    expect(read("pnpm-workspace.yaml")).toMatch(/^\s+["']?mermaid["']?:\s*["']?12\.4\.1["']?\s*$/m);
    const pkg = JSON.parse(read("packages/editor/package.json"));
    expect(pkg.dependencies.mermaid).toBe("catalog:");
  });
});

describe("mermaid diagram component", () => {
  it("loads mermaid with a dynamic import", () => {
    expect(existsSync(path.join(editorRoot, "src/extensions/code/mermaid-diagram.tsx"))).toBe(true);
    expect(code("mermaid-diagram.tsx")).toMatch(/import\(\s*["']mermaid["']\s*\)/);
  });

  it("keeps the strict security level", () => {
    const src = code("mermaid-diagram.tsx");
    expect(src).toContain("mermaid.initialize");
    expect(src).not.toMatch(/securityLevel/);
  });

  it("leaves no error SVG under <body> when a render fails", () => {
    expect(code("mermaid-diagram.tsx")).toMatch(/mermaid\.initialize\(\{[^}]*suppressErrorRendering: true/);
  });

  it("follows data-theme and reports errors through the helpers", () => {
    const src = code("mermaid-diagram.tsx");
    expect(src).toContain("getMermaidTheme");
    expect(src).toContain("data-theme");
    expect(src).toContain("MutationObserver");
    expect(src).toContain("formatMermaidError");
  });

  it("is rendered by the code block node view for mermaid blocks", () => {
    const src = code("code-block-node-view.tsx");
    expect(src).toContain("isMermaidLanguage(");
    expect(src).toContain("MermaidDiagram");
    expect(src).toContain("isMermaidSource(node.textContent)");
  });

  it("shows a mermaid block as its diagram or its code, switched from the block's toolbar", () => {
    const src = code("code-block-node-view.tsx");
    expect(src).toContain('aria-label="Show diagram"');
    expect(src).toContain('aria-label="Show code"');
    expect(src).toMatch(/hidden: !showCode/);
    expect(src).toContain('editor.on("selectionUpdate"');
  });

  it("draws the diagram at its natural width", () => {
    expect(code("mermaid-diagram.tsx")).toContain("viewBox.baseVal.width");
    expect(read("packages/editor/src/styles/mermaid-diagram.css")).toMatch(
      /\.mermaid-diagram-canvas \{[^}]*width: max-content/
    );
  });

  it("stays out of the server-side code block extension", () => {
    expect(code("without-props.tsx")).not.toMatch(/mermaid/i);
    expect(code("code-block.ts")).not.toMatch(/mermaid/i);
  });
});

describe("diagram slash command", () => {
  it("runs toggleCodeBlock with the mermaid language", () => {
    const src = read("packages/editor/src/extensions/slash-commands/command-items-list.tsx");
    expect(src).toMatch(/key:\s*"diagram"/);
    expect(src).toMatch(/toggleCodeBlock\(\s*\{\s*language:\s*"mermaid"\s*\}\s*\)/);
  });

  it("is part of TEditorCommands", () => {
    const src = read("packages/editor/src/types/editor.ts");
    const block = /TEditorCommands\s*=([\s\S]*?);/.exec(src)?.[1] ?? "";
    expect(block).toContain('"diagram"');
  });
});

describe("mermaid styles", () => {
  it("has a stylesheet imported by the editor styles index", () => {
    expect(existsSync(path.join(editorRoot, "src/styles/mermaid-diagram.css"))).toBe(true);
    expect(read("packages/editor/src/styles/index.css")).toContain("mermaid-diagram.css");
  });
});

const find = (node: unknown, key: string): Record<string, unknown> | undefined => {
  if (!node || typeof node !== "object") return undefined;
  const obj = node as Record<string, unknown>;
  if (obj[key] && typeof obj[key] === "object") return obj[key] as Record<string, unknown>;
  for (const v of Object.values(obj)) {
    const hit = find(v, key);
    if (hit) return hit;
  }
  return undefined;
};

describe("diagram translations", () => {
  const localesDir = path.join(repoRoot, "packages/i18n/src/locales");
  const locales = readdirSync(localesDir);

  it("covers the fork locales", () => {
    expect(locales).toEqual(expect.arrayContaining(["bg", "ka-ge", "nl"]));
  });

  it.each(locales)("%s has slash_commands.diagram", (locale) => {
    const dir = path.join(localesDir, locale);
    let diagram: Record<string, unknown> | undefined;
    for (const f of readdirSync(dir).filter((n) => n.endsWith(".json"))) {
      const slash = find(JSON.parse(readFileSync(path.join(dir, f), "utf8")), "slash_commands");
      if (slash?.diagram) diagram = slash.diagram as Record<string, unknown>;
    }
    expect(typeof diagram?.title).toBe("string");
    expect(typeof diagram?.description).toBe("string");
  });
});

describe("live server", () => {
  const walk = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
      if (["node_modules", "dist", "tests"].includes(e.name)) return [];
      const p = path.join(dir, e.name);
      if (e.isDirectory()) return walk(p);
      return /\.(ts|tsx|json)$/.test(e.name) ? [p] : [];
    });

  it("does not import mermaid", () => {
    const hits = walk(path.join(repoRoot, "apps/live")).filter((f) => /mermaid/.test(readFileSync(f, "utf8")));
    expect(hits).toEqual([]);
  });
});

describe("fork patch notes", () => {
  it("links upstream PR 9787 in upstream-patches.md", () => {
    expect(read("docs/fork/upstream-patches.md")).toContain("https://github.com/makeplane/plane/pull/9787");
  });
});
