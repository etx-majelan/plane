/**
 * Copyright (c) 2026-present majelanX and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** What a failed call of the fork's services throws: the HTTP status and the body, whose `error` is the server's reason. */
export type TMajelanServiceError = { status?: number; error?: string; open_threads?: number };

export const rethrow = (err: { response?: { status?: number; data?: object } }): never => {
  throw { status: err?.response?.status, ...err?.response?.data } as TMajelanServiceError;
};

/** Whether an issue service error is the API's refusal of a work item without a label (INFRA-117). */
export const isLabelRequiredError = (err: unknown): boolean => {
  const body = err as { label_ids?: unknown; labels?: unknown } | null | undefined;
  return !!body && (Array.isArray(body.label_ids) || Array.isArray(body.labels));
};

/** The source of a state lock when an issue service error is the API's refusal to change that state (INFRA-123). */
export const stateLockSource = (err: unknown): string | undefined => {
  const body = err as { state_lock?: unknown } | null | undefined;
  return Array.isArray(body?.state_lock) ? String(body.state_lock[0]) : undefined;
};
