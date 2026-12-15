/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { Checkbox } from "@makeplane/propel/components/checkbox";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { Button as ButtonElement } from "@makeplane/propel/elements/button";
import { AiStarOneOutline } from "@makeplane/propel/icons";
import { PriorityIcon } from "@plane/blocks/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// components
import { RichTextEditor } from "@/components/editor/rich-text/editor";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// local imports
import { usePageReviewers } from "./reviewers-control";
// services
import type { TMajelanServiceError } from "@/services/majelan/error";
import { PageWorkItemsService, pageWorkItemsKey } from "@/services/majelan/page-work-items.service";
import type { TPageWorkItemProposal, TPageWorkItems } from "@/services/majelan/page-work-items.service";
// store
import type { TPageInstance } from "@/store/pages/base-page";

const service = new PageWorkItemsService();

type ProposalProps = {
  id: string;
  workspaceSlug: string;
  proposal: TPageWorkItemProposal;
  checked: boolean;
  disabled: boolean;
  onToggle: () => void;
};

const Proposal = observer(function Proposal(props: ProposalProps) {
  const { id, workspaceSlug, proposal, checked, disabled, onToggle } = props;
  const { t } = useTranslation();
  const { getWorkspaceBySlug } = useWorkspace();
  const [isOpen, setIsOpen] = useState(false);

  return (
    <li className="flex flex-col gap-2 border-b border-subtle py-2 last:border-b-0">
      <div className="flex items-center gap-2">
        <Checkbox
          checked={checked || !!proposal.issue}
          disabled={disabled || !!proposal.issue}
          onCheckedChange={onToggle}
          aria-label={proposal.title}
        />
        <PriorityIcon priority={proposal.priority} className="size-4 shrink-0" />
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={() => setIsOpen((open) => !open)}
          className="min-w-0 flex-1 text-left text-body-xs-medium text-primary hover:underline"
        >
          {proposal.title}
        </button>
        {proposal.issue && (
          <Link
            href={`/${workspaceSlug}/browse/${proposal.issue.key}/`}
            target="_blank"
            className="shrink-0 text-body-xs-medium text-secondary hover:underline"
          >
            {proposal.issue.key}
          </Link>
        )}
      </div>
      {isOpen && (
        <div className="flex flex-col gap-2 pl-6">
          {proposal.labels.length > 0 && (
            <p className="text-caption-sm-regular text-tertiary">
              {t("page_work_items.labels", { labels: proposal.labels.join(", ") })}
            </p>
          )}
          <RichTextEditor
            editable={false}
            id={id}
            initialValue={proposal.description_html}
            workspaceSlug={workspaceSlug}
            workspaceId={getWorkspaceBySlug(workspaceSlug)?.id ?? ""}
            containerClassName="px-0"
          />
        </div>
      )}
    </li>
  );
});

/** On an Approved page: an AI agent proposes work items, the user picks those to create. */
export const PageWorkItemsControl = observer(function PageWorkItemsControl({ page }: { page: TPageInstance }) {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug?: string; projectId?: string }>();
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  // Positions the user unticked, for one attempt: a new run starts with everything ticked.
  const [unticked, setUnticked] = useState<{ attempt: number; indices: number[] }>({ attempt: 0, indices: [] });
  const { data: reviews } = usePageReviewers(page);

  const enabled =
    !!workspaceSlug && !!projectId && !!page.id && reviews?.status === "approved" && page.canCurrentUserEditPage;
  const { data, mutate } = useSWR<TPageWorkItems, TMajelanServiceError>(
    enabled ? pageWorkItemsKey(page.id!) : null,
    () => service.getRun(workspaceSlug!, projectId!, page.id!),
    {
      shouldRetryOnError: false,
      revalidateOnFocus: false,
      refreshInterval: (latest) => (isOpen && latest?.state === "running" ? 3000 : 0),
    }
  );

  if (!enabled || !data?.available) return null;

  const run = async (call: Promise<TPageWorkItems>) => {
    setIsSubmitting(true);
    try {
      const detail = await call;
      await mutate(detail, { revalidate: false });
      return detail;
    } catch (err) {
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: (err as TMajelanServiceError)?.error ?? t("page_work_items.request_failed"),
      });
      void mutate();
    } finally {
      setIsSubmitting(false);
    }
  };

  const start = () => run(service.start(workspaceSlug, projectId, page.id!));
  const open = () => {
    setIsOpen(true);
    if (data.state === null) void start();
    else void mutate();
  };

  const excluded = unticked.attempt === data.attempt ? unticked.indices : [];
  const toggle = (index: number) =>
    setUnticked({
      attempt: data.attempt,
      indices: excluded.includes(index) ? excluded.filter((i) => i !== index) : [...excluded, index],
    });
  const chosen = data.items.flatMap((item, index) => (item.issue || excluded.includes(index) ? [] : [index]));

  const create = async () => {
    const count = chosen.length;
    const detail = await run(service.accept(workspaceSlug, projectId, page.id!, data.attempt, chosen));
    if (detail) setToast({ type: "success", title: t("page_work_items.created", { count }) });
  };

  return (
    <>
      <ButtonElement variant="ghost" size="sm" stretch="auto" onClick={open}>
        <AiStarOneOutline className="size-4" />
        {t("page_work_items.button")}
      </ButtonElement>
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent size="lg">
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{t("page_work_items.title")}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody>
              <div className="flex flex-col gap-3 text-body-xs-regular">
                <p className="text-secondary" aria-live="polite">
                  {t(`page_work_items.${data.state ?? "running"}`)}
                </p>
                {data.state === "running" && data.steps.length > 0 && (
                  <ol className="flex flex-col gap-1 text-tertiary">
                    {data.steps.map((step, index) => (
                      // oxlint-disable-next-line react/no-array-index-key -- steps are only ever appended
                      <li key={index} className="truncate">
                        {step}
                      </li>
                    ))}
                  </ol>
                )}
                {data.state === "ready" && (
                  <ul className="flex flex-col">
                    {data.items.map((proposal, index) => (
                      <Proposal
                        // oxlint-disable-next-line react/no-array-index-key -- a proposal is its position in the attempt
                        key={`${data.attempt}-${index}`}
                        id={`page-work-item-${page.id}-${data.attempt}-${index}`}
                        workspaceSlug={workspaceSlug}
                        proposal={proposal}
                        checked={!excluded.includes(index)}
                        disabled={isSubmitting}
                        onToggle={() => toggle(index)}
                      />
                    ))}
                  </ul>
                )}
              </div>
            </DialogBody>
          </DialogMain>
          <DialogActions>
            {(data.state === "ready" || data.state === "failed") && (
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                onClick={() => void start()}
                disabled={isSubmitting}
                label={t("page_work_items.again")}
              />
            )}
            {data.state === "ready" && (
              <Button
                variant="primary"
                size="sm"
                stretch="auto"
                onClick={() => void create()}
                disabled={!chosen.length || isSubmitting}
                loading={isSubmitting}
                label={t("page_work_items.create", { count: chosen.length })}
              />
            )}
            {data.state !== "ready" && (
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                onClick={() => setIsOpen(false)}
                label={t("close")}
              />
            )}
          </DialogActions>
        </DialogContent>
      </Dialog>
    </>
  );
});
