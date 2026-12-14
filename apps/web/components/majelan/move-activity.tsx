/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { TransferWorkItemOutline } from "@makeplane/propel/icons";
// components
import { IssueActivityBlockComponent } from "@/components/issues/issue-detail/issue-activity/activity/actions";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";

type Props = { activityId: string; ends: "top" | "bottom" | undefined };

// The "project" history row written by a move (INFRA-133): old_value and new_value are the old and new keys.
export const IssueMoveActivity = observer(function IssueMoveActivity(props: Props) {
  const { activityId, ends } = props;
  const {
    activity: { getActivityById },
  } = useIssueDetail();

  const activity = getActivityById(activityId);
  if (!activity) return <></>;

  return (
    <IssueActivityBlockComponent
      icon={<TransferWorkItemOutline className="h-3.5 w-3.5 text-secondary" aria-hidden="true" />}
      activityId={activityId}
      ends={ends}
    >
      <>
        moved the work item from <span className="font-medium text-primary">{activity.old_value}</span> to{" "}
        <span className="font-medium text-primary">{activity.new_value}</span>.
      </>
    </IssueActivityBlockComponent>
  );
});
