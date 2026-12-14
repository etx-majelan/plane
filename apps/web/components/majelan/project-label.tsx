/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { setProjectLabel, useTranslation } from "@plane/i18n";
// components
import { SettingsHeading } from "@/components/settings/heading";
// services
import { ProjectLabelService } from "@/services/majelan/project-label.service";

const service = new ProjectLabelService();
const swrKey = (workspaceSlug: string) => `MAJELAN_PROJECT_LABEL_${workspaceSlug}`;

// Default words, shown as placeholders; the form never goes through the rename.
const FIELDS = [
  { language: "en", form: "one", placeholder: "Project" },
  { language: "en", form: "other", placeholder: "Projects" },
  { language: "fr", form: "one", placeholder: "Projet" },
  { language: "fr", form: "other", placeholder: "Projets" },
] as const;

type TFieldKey = `${(typeof FIELDS)[number]["language"]}_${(typeof FIELDS)[number]["form"]}`;

/** Loads the workspace's word for "project" into the UI strings (empty: the default words). */
export function useProjectLabel(workspaceSlug: string | undefined) {
  return useSWR(workspaceSlug ? swrKey(workspaceSlug) : null, () => service.retrieve(workspaceSlug!), {
    revalidateOnFocus: false,
    onSuccess: (label) => void setProjectLabel(label),
  });
}

export function ProjectLabelSettings({ workspaceSlug }: { workspaceSlug: string }) {
  const { t, currentLocale } = useTranslation();
  const { data, mutate } = useProjectLabel(workspaceSlug);
  const [values, setValues] = useState<Record<TFieldKey, string>>({
    en_one: "",
    en_other: "",
    fr_one: "",
    fr_other: "",
  });
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (!data) return;
    setValues({
      en_one: data.en?.one ?? "",
      en_other: data.en?.other ?? "",
      fr_one: data.fr?.one ?? "",
      fr_other: data.fr?.other ?? "",
    });
  }, [data]);

  const handleSave = async () => {
    setIsSaving(true);
    try {
      const label = await service.update(workspaceSlug, {
        en: { one: values.en_one, other: values.en_other },
        fr: { one: values.fr_one, other: values.fr_other },
      });
      await mutate(label, { revalidate: false });
      await setProjectLabel(label);
      setToast({ type: "success", title: t("success"), message: t("workspace_settings.project_label.saved") });
    } catch (error) {
      const message = (error as { error?: string } | undefined)?.error;
      setToast({
        type: "error",
        title: t("workspace_settings.project_label.save_failed"),
        message: message ?? t("error"),
      });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="mt-10 flex flex-col gap-6">
      <SettingsHeading
        title={t("workspace_settings.project_label.title")}
        description={t("workspace_settings.project_label.description", {
          singular: currentLocale === "fr" ? "projet" : "project",
          plural: currentLocale === "fr" ? "projets" : "projects",
        })}
      />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {FIELDS.map(({ language, form, placeholder }) => {
          const key: TFieldKey = `${language}_${form}`;
          return (
            <InputField
              key={key}
              size="lg"
              orientation="vertical"
              id={`project-label-${key}`}
              name={key}
              type="text"
              maxLength={40}
              value={values[key]}
              onChange={(e) => setValues((prev) => ({ ...prev, [key]: e.target.value }))}
              label={t(`workspace_settings.project_label.${key}`)}
              placeholder={placeholder}
            />
          );
        })}
      </div>
      <div className="flex items-center py-2">
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          label={t("workspace_settings.project_label.save")}
          onClick={() => void handleSave()}
          loading={isSaving}
        />
      </div>
    </div>
  );
}
