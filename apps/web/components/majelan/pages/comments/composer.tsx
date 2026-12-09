/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { CommentBox } from "@plane/blocks/comment-box";
import type { EditorRefApi } from "@plane/editor";
import { useTranslation } from "@plane/i18n";
import { isCommentEmpty } from "@plane/utils";
// components
import { LiteTextEditor } from "@/components/editor/lite-text";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";

type Props = {
  workspaceSlug: string;
  projectId: string;
  /** Distinguishes the editors of one page. */
  id: string;
  placeholder: string;
  submitLabel: string;
  initialValue?: string;
  /** Resolves to true when saved; the composer then clears itself. */
  onSubmit: (html: string) => Promise<boolean>;
  onCancel?: () => void;
};

/** A comment box with mentions over the workspace; Enter submits, Shift+Enter breaks the line. */
export const PageCommentComposer = observer(function PageCommentComposer(props: Props) {
  const {
    workspaceSlug,
    projectId,
    id,
    placeholder,
    submitLabel,
    initialValue = "<p></p>",
    onSubmit,
    onCancel,
  } = props;
  const { t } = useTranslation();
  const [html, setHtml] = useState(initialValue);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const editorRef = useRef<EditorRefApi>(null);
  const workspaceId = useWorkspace().getWorkspaceBySlug(workspaceSlug)?.id ?? "";
  const canSubmit = !isCommentEmpty(html) && !isSubmitting;

  const submit = async () => {
    if (!canSubmit) return;
    setIsSubmitting(true);
    const saved = await onSubmit(html);
    setIsSubmitting(false);
    if (!saved) return;
    editorRef.current?.clearEditor();
    setHtml("<p></p>");
  };

  return (
    <div>
      <CommentBox
        submitLabel={submitLabel}
        onSubmit={() => void submit()}
        canSubmit={canSubmit}
        isSubmitting={isSubmitting}
        editor={
          <LiteTextEditor
            editable
            ref={editorRef}
            id={id}
            workspaceId={workspaceId}
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            initialValue={initialValue}
            placeholder={placeholder}
            onEnterKeyPress={() => void submit()}
            onChange={(_json, nextHtml) => setHtml(nextHtml)}
            isSubmitting={isSubmitting}
            // Page comments carry text and mentions only.
            disabledExtensions={["image"]}
            uploadFile={() => Promise.reject(new Error("Uploads are not supported in page comments"))}
            duplicateFile={() => Promise.reject(new Error("Uploads are not supported in page comments"))}
            variant="none"
            parentClassName="w-full rounded-none border-0 p-0"
            containerClassName="min-h-min max-h-[160px] overflow-y-auto overscroll-contain"
            displayConfig={{ fontSize: "small-font" }}
          />
        }
      />
      {onCancel && (
        <button type="button" className="mt-1 text-body-xs-medium text-secondary hover:underline" onClick={onCancel}>
          {t("cancel")}
        </button>
      )}
    </div>
  );
});
