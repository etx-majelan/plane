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
import { EntityDetailWidgetSection } from "@plane/blocks/entity-detail";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import { renderFormattedDate } from "@plane/utils";
// services
import { EpicMonthService, epicMonthKey } from "@/services/majelan/epic-month.service";

const epicMonthService = new EpicMonthService();

const NONE = "none";

const monthLabel = (month: string) => renderFormattedDate(`${month}-01`, "MMMM yyyy") ?? month;

/** YYYY-MM from 12 months back to 24 months ahead, plus the stored month when it is outside that window. */
function monthOptions(current: string | null) {
  const today = new Date();
  const months = Array.from({ length: 37 }, (_, index) => {
    const day = new Date(today.getFullYear(), today.getMonth() - 12 + index, 1);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}`;
  });
  if (current && !months.includes(current)) months.push(current);
  // oxlint-disable-next-line unicorn/no-array-sort
  return [NONE, ...months.sort()];
}

type Props = {
  workspaceSlug: string;
  projectId: string;
  epicId: string;
  disabled: boolean;
};

/** An epic's target month (INFRA-127), filled instead of or next to its dates; shows its quarter and monthly cycle. */
export const EpicMonthPanel = observer(function EpicMonthPanel(props: Props) {
  const { workspaceSlug, projectId, epicId, disabled } = props;
  const { t } = useTranslation();
  const [isOpen, setIsOpen] = useState(true);
  const { data, mutate } = useSWR(
    epicMonthKey(epicId),
    () => epicMonthService.getMonth(workspaceSlug, projectId, epicId),
    { shouldRetryOnError: false }
  );

  const handleChange = async (value: string) => {
    try {
      const month = value === NONE ? null : value;
      await mutate(await epicMonthService.setMonth(workspaceSlug, projectId, epicId, month), { revalidate: false });
    } catch {
      setToast({ type: "error", title: t("epic_month.title"), message: t("epic_month.error") });
    }
  };

  if (!data) return null;

  const label = (option: string) => (option === NONE ? t("common.none") : monthLabel(option));

  return (
    <EntityDetailWidgetSection
      title={t("epic_month.title")}
      isOpen={isOpen}
      onToggle={() => setIsOpen((open) => !open)}
    >
      <div className="flex flex-col gap-2 text-body-xs-regular">
        <div className="flex items-center justify-between gap-2">
          <span className="text-secondary">{t("epic_month.month")}</span>
          <Select<string>
            getValues={() => monthOptions(data.month)}
            value={data.month ?? NONE}
            onChange={(value) => void handleChange(value)}
            getOptionValue={(option) => option}
            getOptionLabel={label}
            disabled={disabled}
            pinSelected
          >
            <Select.Trigger<string>
              variant="select-ghost-md"
              disabled={disabled}
              label={() => label(data.month ?? NONE)}
            >
              {() => <span className="min-w-0 grow truncate text-left">{label(data.month ?? NONE)}</span>}
            </Select.Trigger>
          </Select>
        </div>
        {data.quarter && (
          <div className="flex items-center justify-between gap-2">
            <span className="text-secondary">{t("epic_month.quarter")}</span>
            <span>{data.quarter}</span>
          </div>
        )}
        {data.month && (
          <div className="flex items-center justify-between gap-2">
            <span className="text-secondary">{t("epic_month.cycle")}</span>
            {data.cycle ? (
              <Link
                href={`/${workspaceSlug}/projects/${projectId}/cycles/${data.cycle.id}`}
                className="truncate text-primary hover:underline"
              >
                {data.cycle.name}
              </Link>
            ) : (
              <span className="text-tertiary">
                {monthLabel(data.month)}, {t("epic_month.cycle_missing")}
              </span>
            )}
          </div>
        )}
        <span className="text-tertiary">{t("epic_month.hint")}</span>
      </div>
    </EntityDetailWidgetSection>
  );
});
