/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useTranslation } from "@plane/i18n";
import { InputField } from "@makeplane/propel/components/input-field";

type TEstimateTimeInputProps = {
  value?: string;
  size?: "lg" | "xl";
  handleEstimateInputValue: (value: string) => void;
};

// Time estimates are stored in minutes; the fields keep the raw text so partial input like "1." survives.
export function EstimateTimeInput(props: TEstimateTimeInputProps) {
  const { value, handleEstimateInputValue, size = "xl" } = props;
  const { t } = useTranslation();
  const total = value ? Number(value) : NaN;
  const [hours, setHours] = useState(Number.isFinite(total) ? String(Math.floor(total / 60)) : "");
  const [minutes, setMinutes] = useState(Number.isFinite(total) ? String(total % 60) : "");

  const update = (nextHours: string, nextMinutes: string) => {
    setHours(nextHours);
    setMinutes(nextMinutes);
    handleEstimateInputValue(
      nextHours || nextMinutes ? String(Math.round(Number(nextHours || 0) * 60 + Number(nextMinutes || 0))) : ""
    );
  };

  return (
    <div className="flex w-full gap-2">
      <InputField
        size={size}
        orientation="vertical"
        type="number"
        min={0}
        step="any"
        value={hours}
        onChange={(e) => update(e.target.value, minutes)}
        placeholder={t("project_settings.estimates.systems.time.hours")}
        aria-label={t("project_settings.estimates.systems.time.hours")}
        endIcon={<span className="text-tertiary">h</span>}
        autoFocus
      />
      <InputField
        size={size}
        orientation="vertical"
        type="number"
        min={0}
        step={1}
        value={minutes}
        onChange={(e) => update(hours, e.target.value)}
        placeholder={t("project_settings.estimates.systems.time.minutes")}
        aria-label={t("project_settings.estimates.systems.time.minutes")}
        endIcon={<span className="text-tertiary">m</span>}
      />
    </div>
  );
}
