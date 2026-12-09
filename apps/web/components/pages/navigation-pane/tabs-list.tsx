/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// plane imports
import { observer } from "mobx-react";
import { Tab, TabsList } from "@makeplane/propel/components/tabs";
import { useTranslation } from "@plane/i18n";
// plane web components
import { useOpenThreadCount } from "@/components/majelan/pages/comments/root";
import type { TPageInstance } from "@/store/pages/base-page";
import { ORDERED_PAGE_NAVIGATION_TABS_LIST } from "@/components/pages/navigation-pane/tab-panels";

export const PageNavigationPaneTabsList = observer(function PageNavigationPaneTabsList({
  page,
}: {
  page: TPageInstance;
}) {
  // translation
  const { t } = useTranslation();
  const openComments = useOpenThreadCount(page);

  return (
    <div className="w-full px-3.5">
      <TabsList>
        {ORDERED_PAGE_NAVIGATION_TABS_LIST.map((tab) => (
          <Tab
            key={tab.key}
            value={tab.key}
            label={
              tab.key === "comments" && openComments ? `${t(tab.i18n_label)} (${openComments})` : t(tab.i18n_label)
            }
          />
        ))}
      </TabsList>
    </div>
  );
});
