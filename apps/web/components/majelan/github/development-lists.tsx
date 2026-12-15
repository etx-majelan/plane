/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
// plane imports
import { Badge } from "@makeplane/propel/components/badge";
import type { BadgeVariant } from "@makeplane/propel/components/badge";
import { Icon } from "@makeplane/propel/components/icon";
import { Tooltip } from "@makeplane/propel/components/tooltip";
import {
  ClockOutline,
  CloseCircleOutline,
  GitBranchOutline,
  GitCommitOutline,
  GitMergeOutline,
  GitPullRequestOutline,
  RocketOutline,
  TickCircleOutline,
} from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
import type { TGithubCommit, TGithubDevelopment, TGithubPullRequest, TGithubStage } from "@plane/types";
import { renderFormattedDate } from "@plane/utils";

const STATE_VARIANT: Record<TGithubPullRequest["state"] | "approved", BadgeVariant> = {
  draft: "grey",
  open: "info",
  approved: "success",
  merged: "purple",
  closed: "danger",
};

const CHECKS = {
  success: { icon: TickCircleOutline, className: "text-success-primary" },
  failure: { icon: CloseCircleOutline, className: "text-danger-primary" },
  pending: { icon: ClockOutline, className: "text-warning-primary" },
};

function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="shrink-0 text-secondary hover:underline">
      {children}
    </a>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="text-caption-md-medium text-tertiary">{title}</span>
      <ul className="flex flex-col gap-2">{children}</ul>
    </div>
  );
}

function PullRequestRow({ pullRequest: pr }: { pullRequest: TGithubPullRequest }) {
  const { t } = useTranslation();
  const state = pr.approved ? "approved" : pr.state;
  const checks = pr.checks_conclusion ? CHECKS[pr.checks_conclusion] : null;
  const reviewers = [...new Set([...Object.keys(pr.reviews), ...pr.requested_reviewers])].map((login) => {
    if (pr.requested_reviewers.includes(login)) return `${login} (${t("development.review.requested")})`;
    if (pr.reviews[login] === "APPROVED") return `${login} (${t("development.review.approved")})`;
    if (pr.reviews[login] === "CHANGES_REQUESTED") return `${login} (${t("development.review.changes_requested")})`;
    return login;
  });

  return (
    <li className="flex flex-col gap-1 text-body-xs-regular">
      <div className="flex min-w-0 items-center gap-2">
        <Icon icon={pr.state === "merged" ? GitMergeOutline : GitPullRequestOutline} size="sm" tint="tertiary" />
        <ExternalLink href={pr.html_url}>
          {pr.repository}#{pr.number}
        </ExternalLink>
        <span className="truncate text-primary">{pr.title}</span>
        <Badge size="sm" variant={STATE_VARIANT[state]} label={t(`development.state.${state}`)} />
        {checks && pr.checks_conclusion && (
          <Tooltip label={t(`development.checks.${pr.checks_conclusion}`)}>
            <span
              role="img"
              aria-label={t(`development.checks.${pr.checks_conclusion}`)}
              className={`flex ${checks.className}`}
            >
              <Icon icon={checks.icon} size="sm" tint="inherit" />
            </span>
          </Tooltip>
        )}
      </div>
      <div className="flex flex-wrap gap-x-3 pl-6 text-tertiary">
        {pr.failing_required_checks.map((name) => (
          <span key={name} className="text-danger-primary">
            {t("development.checks.failing", { name })}
          </span>
        ))}
        {reviewers.length > 0 && <span>{reviewers.join(", ")}</span>}
        <span>{t("development.commits_count", { count: pr.commits_count })}</span>
      </div>
    </li>
  );
}

function CommitRow({ commit }: { commit: TGithubCommit }) {
  return (
    <li className="flex min-w-0 items-center gap-2 text-body-xs-regular">
      <Icon icon={GitCommitOutline} size="sm" tint="tertiary" />
      <ExternalLink href={commit.html_url}>
        <code>{commit.sha.slice(0, 7)}</code>
      </ExternalLink>
      <span className="truncate text-primary">{commit.message.split("\n")[0]}</span>
      <span className="shrink-0 text-tertiary">{commit.author_login}</span>
    </li>
  );
}

function StageChip({ stage }: { stage: TGithubStage }) {
  const { t } = useTranslation();
  return (
    <Tooltip label={t("development.deployment_tooltip")}>
      <a
        href={stage.html_url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center gap-1 rounded-sm border border-subtle px-1.5 py-0.5 text-caption-md-regular text-secondary hover:underline"
      >
        <Icon icon={RocketOutline} size="sm" tint="tertiary" />
        {stage.environment} · {renderFormattedDate(stage.reached_at)}
      </a>
    </Tooltip>
  );
}

/** The panel's body: pull requests, branches without one, commits linked on their own, environments reached. */
export function DevelopmentLists({ development }: { development: TGithubDevelopment }) {
  const { t } = useTranslation();
  const { pull_requests, branches, commits, stages } = development;

  if (!pull_requests.length && !branches.length && !commits.length && !stages.length)
    return <p className="text-body-xs-regular text-placeholder">{t("development.empty")}</p>;

  return (
    <div className="flex flex-col gap-4">
      {pull_requests.length > 0 && (
        <Section title={t("development.pull_requests")}>
          {pull_requests.map((pr) => (
            <PullRequestRow key={pr.id} pullRequest={pr} />
          ))}
        </Section>
      )}
      {branches.length > 0 && (
        <Section title={t("development.branches")}>
          {branches.map((branch) => (
            <li key={branch.id} className="flex min-w-0 items-center gap-2 text-body-xs-regular">
              <Icon icon={GitBranchOutline} size="sm" tint="tertiary" />
              <ExternalLink href={branch.html_url}>{branch.name}</ExternalLink>
              <span className="truncate text-tertiary">{branch.repository}</span>
            </li>
          ))}
        </Section>
      )}
      {commits.length > 0 && (
        <Section title={t("development.commits")}>
          {commits.map((commit) => (
            <CommitRow key={commit.id} commit={commit} />
          ))}
        </Section>
      )}
      {stages.length > 0 && (
        <Section title={t("development.environments")}>
          <li className="flex flex-wrap gap-2">
            {stages.map((stage) => (
              <StageChip key={stage.stage} stage={stage} />
            ))}
          </li>
        </Section>
      )}
    </div>
  );
}
