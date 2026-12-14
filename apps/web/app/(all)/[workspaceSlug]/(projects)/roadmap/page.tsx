/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { useTranslation } from "@plane/i18n";
// components
import { PageHead } from "@/components/core/page-title";
import { WorkspaceRoadmap } from "@/components/majelan/roadmap/root";

function WorkspaceRoadmapPage() {
  const { workspaceSlug } = useParams();
  const { t } = useTranslation();

  return (
    <>
      <PageHead title={t("roadmap.label")} />
      <WorkspaceRoadmap workspaceSlug={workspaceSlug?.toString() ?? ""} />
    </>
  );
}

export default observer(WorkspaceRoadmapPage);
