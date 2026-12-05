/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { EpicOutline, WorkItemsOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
// components
import { IssueActivityBlockComponent } from "@/components/issues/issue-detail/issue-activity/activity/actions";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";

type Props = { activityId: string; ends: "top" | "bottom" | undefined };

// The "type" history row written by a switch: new_value is the type name ("Epic"), or null for a plain work item.
export const IssueTypeActivity = observer(function IssueTypeActivity(props: Props) {
  const { activityId, ends } = props;
  const { t } = useTranslation();
  const {
    activity: { getActivityById },
  } = useIssueDetail();

  const activity = getActivityById(activityId);
  if (!activity) return <></>;

  const isEpic = !!activity.new_value;
  const Icon = isEpic ? EpicOutline : WorkItemsOutline;
  return (
    <IssueActivityBlockComponent
      icon={<Icon className="h-3.5 w-3.5 text-secondary" aria-hidden="true" />}
      activityId={activityId}
      ends={ends}
    >
      <>
        changed the type to{" "}
        <span className="font-medium text-primary">
          {isEpic ? t("epic.label", { count: 1 }) : t("issue.label", { count: 1 })}
        </span>
        .
      </>
    </IssueActivityBlockComponent>
  );
});
