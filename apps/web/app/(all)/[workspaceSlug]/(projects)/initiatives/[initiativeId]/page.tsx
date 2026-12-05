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
import { InitiativeDetail } from "@/components/majelan/initiatives/detail";
// hooks
import { useInitiatives } from "@/hooks/store/use-initiatives";

function InitiativeDetailPage() {
  const { workspaceSlug, initiativeId } = useParams();
  const { t } = useTranslation();
  const { getInitiativeById } = useInitiatives();
  const id = initiativeId?.toString() ?? "";

  return (
    <>
      <PageHead title={getInitiativeById(id)?.name ?? t("initiative.label")} />
      <InitiativeDetail workspaceSlug={workspaceSlug?.toString() ?? ""} initiativeId={id} />
    </>
  );
}

export default observer(InitiativeDetailPage);
