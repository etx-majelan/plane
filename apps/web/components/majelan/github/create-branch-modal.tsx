/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { sortBy } from "lodash-es";
import { observer } from "mobx-react";
import useSWR, { mutate } from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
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
import { InputField } from "@makeplane/propel/components/input-field";
import { Select } from "@plane/blocks/select";
import { useTranslation } from "@plane/i18n";
import type { TGithubRepository, TIssueServiceType } from "@plane/types";
import { copyTextToClipboard } from "@plane/utils";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// services
import {
  GithubService,
  githubDevelopmentKey,
  githubProjectSettingsKey,
  githubRepositoriesKey,
} from "@/services/majelan/github.service";
import type { TGithubServiceError } from "@/services/majelan/github.service";

const githubService = new GithubService();
const SWR_OPTIONS = { shouldRetryOnError: false, revalidateOnFocus: false };
const BRANCH_TYPES = ["feat", "fix", "chore", "docs", "refactor", "test", "ci"];

type Props = {
  isOpen: boolean;
  onClose: () => void;
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  branchSuffix: string;
  issueServiceType: TIssueServiceType;
};

/** Creates `<type>/<KEY>-<slug>` from a repository's default branch, then shows its link and a checkout command. */
export const CreateBranchModal = observer(function CreateBranchModal(props: Props) {
  const { isOpen, onClose, workspaceSlug, projectId, issueId, branchSuffix, issueServiceType } = props;
  const { t } = useTranslation();
  const {
    issue: { fetchIssue },
  } = useIssueDetail(issueServiceType);
  const [repositoryId, setRepositoryId] = useState<number | null>(null);
  const [type, setType] = useState("feat");
  // null until the user edits the name; until then it follows the type.
  const [customName, setCustomName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [created, setCreated] = useState<{ name: string; html_url: string } | null>(null);
  const [isCopied, setIsCopied] = useState(false);
  // State updates are async: without this flag a double click sends two POSTs.
  const inFlight = useRef(false);

  const { data: repositories } = useSWR(
    isOpen ? githubRepositoriesKey(workspaceSlug) : null,
    () => githubService.getRepositories(workspaceSlug),
    SWR_OPTIONS
  );
  const { data: settings } = useSWR(
    isOpen ? githubProjectSettingsKey(projectId) : null,
    () => githubService.getProjectSettings(workspaceSlug, projectId),
    SWR_OPTIONS
  );

  const projectRepositoryIds = settings?.repository_ids ?? [];
  // The project's repositories first (false sorts before true), then by name.
  const options = sortBy(repositories ?? [], [(repo) => !projectRepositoryIds.includes(repo.id), "full_name"]);
  const name = customName ?? `${type}/${branchSuffix}`;
  const command = created ? `git fetch origin && git switch ${created.name}` : "";

  const handleClose = () => {
    setRepositoryId(null);
    setType("feat");
    setCustomName(null);
    setError(null);
    setCreated(null);
    setIsCopied(false);
    onClose();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || repositoryId === null || !name.trim()) return;
    inFlight.current = true;
    setIsSubmitting(true);
    setError(null);
    try {
      const branch = await githubService.createBranch(workspaceSlug, projectId, issueId, {
        repository_id: repositoryId,
        name: name.trim(),
      });
      setCreated(branch);
      // The backend may have moved the state; fetchIssue reloads the activity too.
      void mutate(githubDevelopmentKey(issueId));
      void fetchIssue(workspaceSlug, projectId, issueId).catch(() => undefined);
    } catch (err) {
      const { status, error: reason } = err as TGithubServiceError;
      const message =
        status === 409
          ? t("development.create_branch.error.exists")
          : t(status === 400 ? "development.create_branch.error.invalid" : "development.create_branch.error.failed");
      setError(status !== 409 && reason ? `${message} (${reason})` : message);
    } finally {
      inFlight.current = false;
      setIsSubmitting(false);
    }
  };

  const handleCopy = async () => {
    await copyTextToClipboard(command);
    setIsCopied(true);
  };

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) handleClose();
      }}
    >
      <DialogContent size="md">
        <form onSubmit={(event) => void handleSubmit(event)} className="flex min-h-0 flex-1 flex-col">
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{t("development.create_branch.title")}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody>
              {created ? (
                <div className="flex flex-col gap-3 text-body-xs-regular">
                  <span className="text-body-sm-medium text-primary">{t("development.create_branch.created")}</span>
                  <a
                    href={created.html_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="truncate text-accent-primary hover:underline"
                  >
                    {created.html_url}
                  </a>
                  <span className="text-secondary">{t("development.create_branch.run")}</span>
                  <div className="flex items-center gap-2 rounded-md border border-subtle bg-layer-1 px-2 py-1.5">
                    <code className="grow truncate">{command}</code>
                    <Button
                      variant="secondary"
                      size="sm"
                      stretch="auto"
                      label={t(isCopied ? "development.create_branch.copied" : "development.create_branch.copy")}
                      onClick={() => void handleCopy()}
                    />
                  </div>
                </div>
              ) : (
                <div className="flex flex-col gap-4">
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="mx-github-branch-repository" className="text-body-xs-medium text-secondary">
                      {t("development.create_branch.repository")}
                    </label>
                    <Select<TGithubRepository>
                      value={options.find((repo) => repo.id === repositoryId) ?? null}
                      onChange={(id) => setRepositoryId(Number(id))}
                      getValues={() => options}
                      getOptionValue={(repo) => String(repo.id)}
                      getOptionLabel={(repo) => repo.full_name}
                      placeholder={t("development.create_branch.repository_placeholder")}
                    >
                      <Select.Trigger<TGithubRepository> id="mx-github-branch-repository" variant="select-xl">
                        {(selected) => (
                          <span className="grow truncate text-left">
                            {selected[0]?.full_name ?? (
                              <span className="text-placeholder">
                                {t("development.create_branch.repository_placeholder")}
                              </span>
                            )}
                          </span>
                        )}
                      </Select.Trigger>
                    </Select>
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="mx-github-branch-type" className="text-body-xs-medium text-secondary">
                      {t("development.create_branch.type")}
                    </label>
                    <Select<string>
                      value={type}
                      onChange={setType}
                      getValues={() => BRANCH_TYPES}
                      getOptionValue={(value) => value}
                      getOptionLabel={(value) => value}
                      showSearch={false}
                      pinSelected={false}
                    >
                      <Select.Trigger<string> id="mx-github-branch-type" variant="select-xl">
                        {(selected) => <span className="grow truncate text-left">{selected[0]}</span>}
                      </Select.Trigger>
                    </Select>
                  </div>
                  <InputField
                    id="mx-github-branch-name"
                    label={t("development.create_branch.name")}
                    value={name}
                    onChange={(event) => {
                      setCustomName(event.target.value);
                      setError(null);
                    }}
                    size="xl"
                    orientation="vertical"
                    error={error ?? undefined}
                  />
                </div>
              )}
            </DialogBody>
          </DialogMain>
          <DialogActions>
            {created ? (
              <Button variant="secondary" size="md" stretch="auto" label={t("close")} onClick={handleClose} />
            ) : (
              <>
                <Button variant="secondary" size="md" stretch="auto" label={t("common.cancel")} onClick={handleClose} />
                <Button
                  variant="primary"
                  size="md"
                  stretch="auto"
                  type="submit"
                  label={t("development.create_branch.create")}
                  loading={isSubmitting}
                  disabled={repositoryId === null || !name.trim()}
                />
              </>
            )}
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
});
