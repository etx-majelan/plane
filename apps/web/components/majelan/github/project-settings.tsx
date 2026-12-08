/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { sortBy } from "lodash-es";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { CloseOutline } from "@makeplane/propel/icons";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TGithubAutomationEvent, TGithubProjectSettings, TGithubRepository } from "@plane/types";
// components
import { StateSelect } from "@/components/dropdowns/state/state-select";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useProjectState } from "@/hooks/store/use-project-state";
// services
import { GithubService, githubProjectSettingsKey, githubRepositoriesKey } from "@/services/majelan/github.service";
import type { TGithubServiceError } from "@/services/majelan/github.service";

const githubService = new GithubService();
const SWR_OPTIONS = { shouldRetryOnError: false, revalidateOnFocus: false };

export const GITHUB_AUTOMATION_EVENTS: TGithubAutomationEvent[] = [
  "opened",
  "review_requested",
  "changes_requested",
  "approved",
  "merged",
  "staging",
  "production",
];

type Props = {
  workspaceSlug: string;
  projectId: string;
};

/** The project's repositories and the state each GitHub event moves its work items to (project admins). */
export const ProjectGithubSettings = observer(function ProjectGithubSettings(props: Props) {
  const { workspaceSlug, projectId } = props;
  const { t } = useTranslation();
  const { getProjectStateIds } = useProjectState();
  const {
    data: settings,
    error,
    mutate,
  } = useSWR<TGithubProjectSettings, TGithubServiceError>(
    githubProjectSettingsKey(projectId),
    () => githubService.getProjectSettings(workspaceSlug, projectId),
    SWR_OPTIONS
  );
  const { data: repositories } = useSWR(
    settings ? githubRepositoriesKey(workspaceSlug) : null,
    () => githubService.getRepositories(workspaceSlug),
    SWR_OPTIONS
  );

  if (error)
    return (
      <p className="text-body-sm-regular text-secondary">
        {t(error.status === 404 ? "project_settings.github.not_configured" : "project_settings.github.load_failed")}
      </p>
    );
  if (!settings) return null;

  // Sends only the changed field; PATCH replaces state_mapping, so it always carries the whole mapping.
  const update = (data: Partial<TGithubProjectSettings>) =>
    mutate(githubService.updateProjectSettings(workspaceSlug, projectId, data), {
      optimisticData: { ...settings, ...data },
      rollbackOnError: true,
      revalidate: true,
    }).catch((err: TGithubServiceError) =>
      setToast({
        type: "error",
        title: t("common.error.label"),
        message: err?.error ?? t("project_settings.github.update_failed"),
      })
    );
  // A deleted state stays in the stored mapping and the PATCH refuses it: show and send it as no change.
  const stateIds = getProjectStateIds(projectId);
  const mapping = Object.fromEntries(
    GITHUB_AUTOMATION_EVENTS.map((event) => {
      const stateId = settings.state_mapping[event];
      return [event, stateId && stateIds && !stateIds.includes(stateId) ? null : stateId];
    })
  ) as TGithubProjectSettings["state_mapping"];
  const setState = (event: TGithubAutomationEvent, stateId: string | null) =>
    void update({ state_mapping: { ...mapping, [event]: stateId } });
  const options = sortBy(repositories ?? [], "full_name");

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-3">
        <SettingsHeading
          variant="h5"
          title={t("project_settings.github.repositories.title")}
          description={t("project_settings.github.repositories.description")}
        />
        <Select<TGithubRepository>
          multiple
          value={options.filter((repo) => settings.repository_ids.includes(repo.id))}
          onChange={(ids) => void update({ repository_ids: ids.map(Number) })}
          getValues={() => options}
          getOptionValue={(repo) => String(repo.id)}
          getOptionLabel={(repo) => repo.full_name}
          placeholder={t("project_settings.github.repositories.placeholder")}
        >
          <Select.Trigger<TGithubRepository> variant="select-xl">
            {(selected) => (
              <span className="grow truncate text-left">
                {selected.length > 0 ? (
                  selected.map((repo) => repo.full_name).join(", ")
                ) : (
                  <span className="text-placeholder">{t("project_settings.github.repositories.placeholder")}</span>
                )}
              </span>
            )}
          </Select.Trigger>
        </Select>
      </div>
      <div className="flex flex-col gap-3">
        <SettingsHeading
          variant="h5"
          title={t("project_settings.github.state_mapping.title")}
          description={t("project_settings.github.state_mapping.description")}
        />
        <ul className="flex flex-col divide-y divide-subtle">
          {GITHUB_AUTOMATION_EVENTS.map((event) => (
            <li key={event} className="flex items-center justify-between gap-4 py-3">
              <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-body-sm-medium text-primary">
                  {t(`project_settings.github.events.${event}.label`)}
                </span>
                <span className="text-body-xs-regular text-tertiary">
                  {t(`project_settings.github.events.${event}.hint`)}
                </span>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <StateSelect
                  projectId={projectId}
                  value={mapping[event]}
                  onChange={(stateId) => setState(event, stateId)}
                  variant="select-md"
                  placeholder={t("project_settings.github.no_change")}
                />
                {mapping[event] && (
                  <IconButton
                    variant="ghost"
                    size="sm"
                    aria-label={t("project_settings.github.no_change")}
                    icon={<Icon icon={CloseOutline} />}
                    onClick={() => setState(event, null)}
                  />
                )}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
});
