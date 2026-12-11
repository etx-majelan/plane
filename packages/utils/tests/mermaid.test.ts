/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
// utils
import {
  formatMermaidError,
  getMermaidTheme,
  isMermaidLanguage,
  isMermaidSource,
  MERMAID_LANGUAGE,
} from "../src/editor/mermaid";

const FALLBACK = "Unable to render the diagram. Please check the Mermaid syntax.";

describe("isMermaidLanguage", () => {
  it("accepts the mermaid language in any case, with spaces", () => {
    expect(isMermaidLanguage("mermaid")).toBe(true);
    expect(isMermaidLanguage("MERMAID")).toBe(true);
    expect(isMermaidLanguage(" Mermaid ")).toBe(true);
  });

  it("rejects other languages", () => {
    expect(isMermaidLanguage("ts")).toBe(false);
    expect(isMermaidLanguage("markdown")).toBe(false);
    expect(isMermaidLanguage("mermaidjs")).toBe(false);
  });

  it("rejects values that are not strings", () => {
    expect(isMermaidLanguage(null)).toBe(false);
    expect(isMermaidLanguage(undefined)).toBe(false);
    expect(isMermaidLanguage(42)).toBe(false);
    expect(isMermaidLanguage({})).toBe(false);
  });

  it("matches the MERMAID_LANGUAGE constant", () => {
    expect(MERMAID_LANGUAGE).toBe("mermaid");
    expect(isMermaidLanguage(MERMAID_LANGUAGE)).toBe(true);
  });
});

describe("isMermaidSource", () => {
  it("accepts source that starts with a diagram type", () => {
    expect(isMermaidSource("sequenceDiagram\n    App->>Helix: GET")).toBe(true);
    expect(isMermaidSource("\n  flowchart LR\n  A --> B")).toBe(true);
    expect(isMermaidSource("%% a comment\ngraph TD\n  A --> B")).toBe(true);
    expect(isMermaidSource("stateDiagram-v2")).toBe(true);
  });

  it("rejects other code", () => {
    expect(isMermaidSource("")).toBe(false);
    expect(isMermaidSource("const graph = {};")).toBe(false);
    expect(isMermaidSource("graphql query")).toBe(false);
    expect(isMermaidSource("package main")).toBe(false);
  });
});

describe("getMermaidTheme", () => {
  it("returns dark for dark themes", () => {
    expect(getMermaidTheme("dark")).toBe("dark");
    expect(getMermaidTheme("dark-contrast")).toBe("dark");
  });

  it("returns default for light themes", () => {
    expect(getMermaidTheme("light")).toBe("default");
    expect(getMermaidTheme("light-contrast")).toBe("default");
  });

  it("returns default when the theme is missing or empty", () => {
    expect(getMermaidTheme(null)).toBe("default");
    expect(getMermaidTheme(undefined)).toBe("default");
    expect(getMermaidTheme("")).toBe("default");
  });
});

describe("formatMermaidError", () => {
  it("returns the message of an Error", () => {
    expect(formatMermaidError(new Error("Parse error on line 3"))).toBe("Parse error on line 3");
  });

  it("returns a string error as is", () => {
    expect(formatMermaidError("Syntax error in graph")).toBe("Syntax error in graph");
  });

  it("falls back to a generic message for anything else", () => {
    expect(formatMermaidError(null)).toBe(FALLBACK);
    expect(formatMermaidError(undefined)).toBe(FALLBACK);
    expect(formatMermaidError({})).toBe(FALLBACK);
    expect(formatMermaidError(new Error())).toBe(FALLBACK);
  });
});
