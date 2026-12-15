/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Switch } from "@makeplane/propel/components/switch";
import { setToast } from "@plane/blocks/toast";
import { EntityDetailWidgetSection } from "@plane/blocks/entity-detail";
import { useTranslation } from "@plane/i18n";
// services
import { EpicDiscoveryService, epicDiscoveryKey } from "@/services/majelan/epic-discovery.service";

const epicDiscoveryService = new EpicDiscoveryService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  epicId: string;
  disabled: boolean;
};

/** Tech discovery toggle of an epic (INFRA-132): turning it on files a Discovery work item whose page an agent drafts. */
export const EpicDiscoveryPanel = observer(function EpicDiscoveryPanel(props: Props) {
  const { workspaceSlug, projectId, epicId, disabled } = props;
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const { data, mutate } = useSWR(
    epicDiscoveryKey(epicId),
    () => epicDiscoveryService.getDiscovery(workspaceSlug, projectId, epicId),
    { shouldRetryOnError: false }
  );

  const handleToggle = async (enabled: boolean) => {
    setIsSaving(true);
    try {
      await mutate(await epicDiscoveryService.setDiscovery(workspaceSlug, projectId, epicId, enabled), {
        revalidate: false,
      });
    } catch {
      setToast({ type: "error", title: t("epic_discovery.title"), message: t("epic_discovery.error") });
    } finally {
      setIsSaving(false);
    }
  };

  if (!data) return null;

  return (
    <EntityDetailWidgetSection
      title={t("epic_discovery.title")}
      isOpen={isOpen}
      onToggle={() => setIsOpen((open) => !open)}
    >
      <div className="flex flex-col gap-2 text-body-xs-regular">
        <div className="flex items-center justify-between gap-2">
          <span className="text-secondary">{t("epic_discovery.description")}</span>
          <Switch
            size="sm"
            checked={data.enabled}
            onCheckedChange={(value) => void handleToggle(value)}
            disabled={disabled || isSaving}
            aria-label={t("epic_discovery.title")}
          />
        </div>
        {data.issue && (
          <div className="flex min-w-0 items-center gap-2">
            <Link
              href={`/${workspaceSlug}/browse/${data.issue.key}/`}
              className="truncate text-primary hover:underline"
            >
              {data.issue.key} {data.issue.name}
            </Link>
            {data.page_id ? (
              <Link
                href={`/${workspaceSlug}/projects/${projectId}/pages/${data.page_id}`}
                className="shrink-0 text-primary hover:underline"
              >
                {t("epic_discovery.page")}
              </Link>
            ) : (
              <span className="shrink-0 text-tertiary">{t("epic_discovery.drafting")}</span>
            )}
          </div>
        )}
      </div>
    </EntityDetailWidgetSection>
  );
});
