/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useLayoutEffect, useRef, useState } from "react";
// plane utils
import { formatMermaidError, getMermaidTheme, cn } from "@plane/utils";

type Props = {
  source: string;
  clearOnSourceChange: boolean;
};

// debounce delay (ms) before re-rendering the diagram while the source is being edited
const RENDER_DEBOUNCE_MS = 400;

// mermaid is dynamically imported on the client to keep it out of the initial bundle
let mermaidModulePromise: Promise<typeof import("mermaid").default> | undefined;
const loadMermaid = () => {
  mermaidModulePromise ??= import("mermaid").then((module) => module.default);
  return mermaidModulePromise;
};

let initializedTheme: string | undefined;
let renderIdCounter = 0;

const getThemeAttribute = (element: HTMLElement | null): string | null => {
  const themedAncestor = element?.closest("[data-theme]");
  if (themedAncestor) return themedAncestor.getAttribute("data-theme");
  return document.documentElement.getAttribute("data-theme");
};

export function MermaidDiagram({ source, clearOnSourceChange }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const previousSource = useRef(source);
  // states
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [themeAttribute, setThemeAttribute] = useState<string | null>(null);

  // track the active `data-theme` (set by next-themes) so the diagram re-renders on theme changes
  useEffect(() => {
    const resolveTheme = () => setThemeAttribute(getThemeAttribute(containerRef.current));
    resolveTheme();
    const observer = new MutationObserver(resolveTheme);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const hasSource = !!source.trim();
    // Clear editable previews before paint so leaving the block cannot show the previous source's SVG.
    if (!hasSource || (clearOnSourceChange && source !== previousSource.current)) {
      container.replaceChildren();
      setError(null);
    }
    previousSource.current = source;
    setIsLoading(hasSource && !container.firstChild);
    if (!hasSource) return;

    let cancelled = false;

    const renderTimer = setTimeout(() => {
      void (async () => {
        try {
          const mermaid = await loadMermaid();
          if (cancelled) return;

          const theme = getMermaidTheme(themeAttribute);
          if (initializedTheme !== theme) {
            // without suppressErrorRendering, a failed render leaves its error SVG under <body>
            mermaid.initialize({ startOnLoad: false, theme, suppressErrorRendering: true });
            initializedTheme = theme;
          }

          const { svg } = await mermaid.render(`mermaid-diagram-${++renderIdCounter}`, source);
          if (cancelled) return;

          container.innerHTML = svg;
          // mermaid sizes the svg at 100% of its parent, which shrinks to fit it: use its natural width
          const svgElement = container.querySelector("svg");
          const naturalWidth = svgElement?.viewBox.baseVal.width;
          if (svgElement && naturalWidth) {
            svgElement.style.maxWidth = "";
            svgElement.style.width = `${naturalWidth}px`;
          }
          setError(null);
          setIsLoading(false);
        } catch (err) {
          if (cancelled) return;
          setError(formatMermaidError(err));
          setIsLoading(false);
        }
      })();
    }, RENDER_DEBOUNCE_MS);

    return () => {
      cancelled = true;
      clearTimeout(renderTimer);
    };
  }, [clearOnSourceChange, source, themeAttribute]);

  // keep the canvas mounted in every state — unmounting it on error would leave
  // containerRef null on the next render pass, so the diagram could never recover
  const state = error ? "error" : isLoading ? "loading" : "rendered";
  return (
    <div className={cn("mermaid-diagram", { "mermaid-diagram-error": error })} data-mermaid-state={state}>
      {error && (
        <>
          <p className="mermaid-diagram-error-message">{error}</p>
          <pre className="mermaid-diagram-source">
            <code>{source}</code>
          </pre>
        </>
      )}
      {!error && isLoading && <div className="mermaid-diagram-loading">Rendering diagram…</div>}
      <div ref={containerRef} className="mermaid-diagram-canvas" hidden={!!error} />
    </div>
  );
}
