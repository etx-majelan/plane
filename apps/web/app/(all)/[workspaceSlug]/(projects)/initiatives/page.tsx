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
import { InitiativeList } from "@/components/majelan/initiatives/list";

function WorkspaceInitiativesPage() {
  const { workspaceSlug } = useParams();
  const { t } = useTranslation();

  return (
    <>
      <PageHead title={t("initiative.label")} />
      <InitiativeList workspaceSlug={workspaceSlug?.toString() ?? ""} />
    </>
  );
}

export default observer(WorkspaceInitiativesPage);
