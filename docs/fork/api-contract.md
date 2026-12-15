# Plane client contract: work item types, custom properties, worklogs

In short: the official MCP server v0.3.7 only calls v1 endpoints for work item types, custom properties and worklogs, so the fork implements those v1 paths and payloads (work item types today, properties and worklogs once built) and both clients work unchanged. The v2 endpoints exist in the SDK only and are optional. The rest of this page is the endpoint-by-endpoint contract, read from the tagged sources.

Sources, pinned: `plane-python-sdk` tag v0.3.3 (commit 89b5a8a) and `plane-mcp-server` tag v0.3.7 (commit 78abc8e).
MCP `pyproject.toml` pins `plane-sdk==0.3.3` and `fastmcp==3.4.11`.
Read from the tagged sources on GitHub.
Nothing was installed or run; everything below comes from reading the code. Cites are `sdk:` = `plane/…` in the SDK, `mcp:` = `plane_mcp/…`.

## 0. Key finding

**The MCP server v0.3.7 uses only the v1 SDK surface for the three features in scope.**

- `grep client.v2` in `plane_mcp` only matches: `workitem_subscriber.py:54`, `member.py:135`, `dashboard.py:246`, `view.py:63`. None concerns types, properties or worklogs.
- The v2 API (`/api/v2`) for these features exists in the SDK but no MCP tool calls it. It is nice-to-have only.
- Besides the three features, MCP also depends on workspace and project **feature flags** (section 5), otherwise `workitem_type resolve` and the scope guards break.

## 1. Transport, auth, URL shape, pagination, errors

### 1.1 URL prefix

| Item           | v1                                                                                                                                                                                                                                           | v2                                                                                                |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Prefix         | `base_url + "/api/v1"` (`sdk:config.py:41`)                                                                                                                                                                                                  | `base_url + "/api/v2"` (`sdk:api/v2/_kernel/transport.py:12,39`)                                  |
| Path style     | `/api/v1/workspaces/{slug}/…`                                                                                                                                                                                                                | `/api/v2/workspaces/{slug}/…`                                                                     |
| Trailing slash | **Always added** by `_build_url`: `endpoint.strip("/")` then `f"{base}{endpoint}/"` (`sdk:api/base_resource.py:97-100`). So the server must serve the trailing-slash form of every v1 path, even where the SDK source writes it without one. | Always trailing slash (`_collection_url`/`_detail_url`, `sdk:api/v2/_kernel/resource.py:122-131`) |
| Query on list  | arbitrary `params` dict                                                                                                                                                                                                                      | `fields, order_by, per_page, offset, paginate, cursor, count, expand`, plus per-resource filters  |

### 1.2 Auth

- `X-Api-Key: <key>` when an API key is configured; `Authorization: Bearer <token>` for OAuth. Exactly one must be set (`sdk:api/base_resource.py:80-85`, `sdk:api/v2/_kernel/transport.py:50-56`, `sdk:config.py:22-27`).
- Always `Content-Type: application/json` (v2 also `Accept: application/json`).
- Self-hosted MCP behaviour with an API key: `mcp:client.py` and `mcp:auth/plane_header_auth_provider.py` (not read in detail; presumably pass `X-API-KEY`). **Not verified.**

### 1.3 v1 response handling (`sdk:api/base_resource.py:104-117`)

- 204 -> `None`. 2xx with empty body -> `None`. 2xx with `application/json` -> parsed JSON. 2xx otherwise -> raw text.
- Writes send `data.model_dump(exclude_none=True)`, so **absent fields are omitted, never sent as null**.
- Retry: 3 tries on 429/500/502/503/504 for GET, PUT, DELETE, PATCH (not POST) (`sdk:config.py:7-12`). Only applies if a `RetryConfig` is passed; the default in `PlaneClient` is `retry=None`.

### 1.4 Pagination

| Surface                                            | What the SDK expects                                                                                                                                                                                                                                                                                    |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **v1, all list endpoints of these three features** | A **bare JSON array** (`[WorkItemType.model_validate(i) for i in response]`). No envelope. `params` is passed straight to the query string (MCP sends `cursor` and `per_page` when given: `mcp:toolkit/runtime.py:106-118`). The server may ignore them.                                                |
| v1, other endpoints (work items, projects, …)      | Envelope `PaginatedResponse` (`sdk:models/pagination.py`): `grouped_by?, sub_grouped_by?, total_count:int, next_cursor:str, prev_cursor:str, next_page_results:bool, prev_page_results:bool, count:int, total_pages:int, total_results:int, extra_stats?, results:[…]`. Not used by our three features. |
| v2 offset (default)                                | `{"data":[…], "pagination":{"style":"offset"}, "next":int\|null, "previous":int\|null, "total_count":int\|null}` (`sdk:models/v2/common.py:21-37`). Params `per_page`, `offset`, `count=false` suppresses `total_count`.                                                                                |
| v2 keyset (when `?paginate=cursor`)                | `{"data":[…], "pagination":{"style":"cursor"}, "has_more":bool, "next_cursor":str\|null}`; next page via `?cursor=`.                                                                                                                                                                                    |
| Discrimination                                     | SDK reads `pagination.style` to pick the model (`sdk:api/v2/_kernel/pagination.py:30-35`); missing style = offset.                                                                                                                                                                                      |

MCP says in `mcp:tools/README.md:49`: v2 lists request `paginate="cursor"`. Irrelevant for our scope since MCP uses v1.

### 1.5 Errors

- **v1**: any non-2xx raises `HttpError(status_code, response)`; `response` is the parsed JSON body (dict) or text. The message is `HTTP <code>: <reason>` plus a detail extracted from the first of `detail`, `error`, `message`, else `field: msg` pairs from `{"field":["msg"]}` (`sdk:errors/errors.py`, `_extract_detail`). Any JSON object body works.
- **MCP depends on specific error body shapes** (`mcp:toolkit/governance.py`):
  - **402**, or **400** whose text contains `"upgrade your plan"` -> treated as "feature not on this plan" (`plan_required`, lines ~100-105). Regex `upgrade your plan to enable (?P<feature>[^."']+)`.
  - 400 with `{"code": "workspace_managed"}` or a body containing the key named by the caller (e.g. `work_item_types`) -> "workspace owns this resource" (`workspace_owns`).
  - 400 with `{"code": "workspace_not_managed"}` or `error` matching `workspace work item type.*not enabled` -> "this workspace keeps it per project" (`project_owns`).
  - 400 with `{"code": "governance_migration_in_progress"}` -> retryable.
  - 400 with text `"Rich text value must be an object"` for property values (`mcp:tools/workitem_property.py:_wants_rich_text`).
  - 404 on property list endpoints is swallowed and treated as "empty" (`_absent`).
- **v2**: RFC 9457 `application/problem+json`: `{"type","code","detail","title"?,"status","errors":[{"field","message"}]}` -> `PlaneAPIError` (`sdk:api/v2/_kernel/errors.py`). A non-dict body is tolerated.

## 2. v1 endpoints (used by SDK and by MCP)

Every path below is relative to `/api/v1`, listed with the SDK form (the SDK appends a trailing slash). `{ws}` = workspace slug.
"Project-level" = path contains `/projects/{project_id}`. "Workspace-level" = no project.

### 2.1 Work item types

| Method | Path                                                                  | Body                           | Response                               | SDK cite                                             |
| ------ | --------------------------------------------------------------------- | ------------------------------ | -------------------------------------- | ---------------------------------------------------- |
| GET    | `/workspaces/{ws}/projects/{pid}/work-item-types`                     | query `params` (free)          | `[WorkItemType]`                       | `sdk:api/work_item_types.py:89`                      |
| POST   | `/workspaces/{ws}/projects/{pid}/work-item-types`                     | `CreateWorkItemType`           | `WorkItemType`                         | `:25`                                                |
| GET    | `…/work-item-types/{type_id}`                                         | –                              | `WorkItemType`                         | `:41`                                                |
| PATCH  | `…/work-item-types/{type_id}`                                         | `UpdateWorkItemType`           | `WorkItemType`                         | `:61`                                                |
| DELETE | `…/work-item-types/{type_id}`                                         | –                              | 204                                    | `:75`                                                |
| POST   | `/workspaces/{ws}/projects/{pid}/import-work-item-types`              | `{"work_item_types":[uuid,…]}` | ignored (SDK returns None)             | `:110`                                               |
| GET    | `/workspaces/{ws}/work-item-types` (**workspace-level**)              | –                              | `[WorkItemType]` (no params)           | `sdk:api/workspace_work_item_types/base.py:23`       |
| POST   | `/workspaces/{ws}/work-item-types`                                    | `CreateWorkItemType`           | `WorkItemType`                         | `:34`                                                |
| GET    | `/workspaces/{ws}/work-item-types/{type_id}`                          | –                              | `WorkItemType`                         | `:46`                                                |
| PATCH  | `/workspaces/{ws}/work-item-types/{type_id}`                          | `UpdateWorkItemType`           | `WorkItemType`                         | `:60`                                                |
| DELETE | `/workspaces/{ws}/work-item-types/{type_id}`                          | –                              | 204                                    | `:72`                                                |
| GET    | `/workspaces/{ws}/work-item-types/{type_id}/properties`               | –                              | **bare `[uuid string]`** (not objects) | `sdk:api/workspace_work_item_types/properties.py:26` |
| POST   | `/workspaces/{ws}/work-item-types/{type_id}/properties`               | `{"properties":[uuid,…]}`      | ignored                                | `:40`                                                |
| DELETE | `/workspaces/{ws}/work-item-types/{type_id}/properties/{property_id}` | –                              | 204                                    | `:53`                                                |

Models (`sdk:models/work_item_types.py`):

`WorkItemType` (response, `extra="allow"`, only `name` required, so the server must at least return `name`):
`id:str, deleted_at:str, project_ids:[str], created_at:str, updated_at:str, name:str(required), description:str, logo_props:any, is_epic:bool, is_default:bool, is_active:bool, level:int, external_source:str, external_id:str, created_by:str, updated_by:str, workspace:str` (all optional except `name`).

`CreateWorkItemType` / `UpdateWorkItemType` (update: all optional): `project_ids:[str], name:str (required on create), description:str, logo_props:any, is_epic:bool, is_active:bool, level:int, external_source:str, external_id:str`.

- MCP build only fills `name, description, project_ids, is_active, external_source, external_id` (`mcp:tools/workitem_type.py:~176-215`).
- Note: the MCP code passes `project_ids=coerce_list("")`, which is probably `None`, so it is omitted. **Not verified.**

Scope notes (from MCP `workitem_type.py`):

- Two governance modes. `workspace_owns_resource` reads the workspace feature flag `work_item_types` (`mcp:toolkit/governance.py:~60`). When the workspace owns types, creating at project level is rejected with the 400 shapes in 1.5, and the client falls back to workspace create + `import-work-item-types`.
- When the workspace does not own types, project-level create is used, after `PATCH project features {work_item_types:true}` if the project flag is off.
- `list` at project level is expected to return the types joined to the project, even workspace-owned ones (comment `workitem_type.py:114`).

### 2.2 Custom work item properties (definitions)

| Method | Path                                                                             | Body                      | Response                                                                  | SDK cite                                            |
| ------ | -------------------------------------------------------------------------------- | ------------------------- | ------------------------------------------------------------------------- | --------------------------------------------------- |
| GET    | `/workspaces/{ws}/projects/{pid}/work-item-types/{type_id}/work-item-properties` | params                    | `[WorkItemProperty]`                                                      | `sdk:api/work_item_properties/base.py:224` (list)   |
| POST   | same                                                                             | `CreateWorkItemProperty`  | `WorkItemProperty`                                                        | `:36`                                               |
| GET    | `…/work-item-types/{type_id}/work-item-properties/{prop_id}`                     | –                         | `WorkItemProperty`                                                        | `:53`                                               |
| PATCH  | same                                                                             | `UpdateWorkItemProperty`  | `WorkItemProperty`                                                        | `:75`                                               |
| DELETE | same                                                                             | –                         | 204                                                                       | `:92`                                               |
| GET    | `/workspaces/{ws}/projects/{pid}/work-item-properties` (project-flat)            | params                    | `[WorkItemProperty]`                                                      | `:109`                                              |
| POST   | same                                                                             | `CreateWorkItemProperty`  | `WorkItemProperty`                                                        | `:125`                                              |
| GET    | `…/projects/{pid}/work-item-properties/{prop_id}`                                | –                         | `WorkItemProperty`                                                        | `:141`                                              |
| PATCH  | same                                                                             | `UpdateWorkItemProperty`  | `WorkItemProperty`                                                        | `:157`                                              |
| DELETE | same                                                                             | –                         | 204                                                                       | `:173`                                              |
| POST   | `…/projects/{pid}/work-item-types/{type_id}/properties` (attach)                 | `{"properties":[uuid,…]}` | **`{"properties":[uuid,…]}`** (SDK does `response.get("properties", [])`) | `:188`                                              |
| DELETE | `…/work-item-types/{type_id}/properties/{prop_id}` (detach)                      | –                         | 204                                                                       | `:205`                                              |
| GET    | `/workspaces/{ws}/work-item-properties` (**workspace-level**)                    | –                         | `[WorkItemProperty]` (no params)                                          | `sdk:api/workspace_work_item_properties/base.py:27` |
| POST   | same                                                                             | `CreateWorkItemProperty`  | `WorkItemProperty`                                                        | `:40`                                               |
| GET    | `/workspaces/{ws}/work-item-properties/{prop_id}`                                | –                         | `WorkItemProperty`                                                        | `:68`                                               |
| PATCH  | same                                                                             | `UpdateWorkItemProperty`  | `WorkItemProperty`                                                        | `:56`                                               |
| DELETE | same                                                                             | –                         | 204                                                                       | `:78`                                               |

`WorkItemProperty` (response, `sdk:models/work_item_properties.py`; `extra="allow"`; required: `display_name`, `property_type`):
`id, deleted_at, relation_type:RelationType, created_at, updated_at, name, display_name:str(req), description, logo_props:any, sort_order:float, property_type:PropertyType(req), is_required:bool, default_value:[str], settings:{display_format}|dict|null, is_active, is_multi, validation_rules:any, external_source, external_id, created_by, updated_by, workspace, project, issue_type:str, options:[WorkItemPropertyOption]`.
Serialised enums are plain strings.

`CreateWorkItemProperty` (request): `relation_type?, display_name (req), description?, property_type (req), is_required?, default_value?:[str], settings?, is_active?, is_multi?, validation_rules?, external_source?, external_id?, options?:[CreateWorkItemPropertyOption]`. Client-side validators: TEXT and DATETIME require `settings`; RELATION requires `relation_type`.
`UpdateWorkItemProperty`: same fields, all optional (validators run only if `property_type` is sent).

**Enums**

- `PropertyType` (`sdk:models/enums.py:69-82`): `TEXT, DATETIME, DECIMAL, BOOLEAN, OPTION, RELATION, URL, EMAIL, FILE, FORMULA, CASCADING`. (v2 literal list omits `CASCADING`: `sdk:models/v2/work_item_properties.py:15-26`.) MCP builds its allowed list from this enum, so the server must accept all 11 or MCP offers values it rejects.
- `RelationType` (`:85-91`): `ISSUE, USER, RELEASE, RICH_TEXT`.
- `settings` shapes (`sdk:models/work_item_property_configurations.py`):
  - TEXT: `{"display_format": "single-line" | "multi-line" | "readonly"}`
  - DATETIME: `{"display_format": "MMM dd, yyyy" | "dd/MM/yyyy" | "MM/dd/yyyy" | "yyyy/MM/dd"}`
  - All other types: no settings (null).
  - MCP defaults `single-line` / `MMM dd, yyyy` when none given (`mcp:tools/workitem_property.py:_settings`).
- `IconKey` (`AlignLeft, Hash, CircleChevronDown, ToggleLeft, Calendar, UsersRound, Link2`) and `SettingsConfigurations`/`ConfigurationDetails` are "optional UI helpers", never sent over HTTP by the SDK. Not part of the wire contract.
- A rich-text property is `property_type=RELATION` + `relation_type=RICH_TEXT` (`mcp:workitem_property.py:~150`).

### 2.3 Property options

| Method           | Path                                                                            | Body                           | Response                   | SDK cite                                                  |
| ---------------- | ------------------------------------------------------------------------------- | ------------------------------ | -------------------------- | --------------------------------------------------------- |
| GET              | `/workspaces/{ws}/projects/{pid}/work-item-properties/{prop_id}/options`        | params                         | `[WorkItemPropertyOption]` | `sdk:api/work_item_properties/options.py:32`              |
| POST             | same                                                                            | `CreateWorkItemPropertyOption` | option                     | `:69`                                                     |
| GET              | `…/options/{opt_id}`                                                            | –                              | option                     | `:49`                                                     |
| PATCH            | `…/options/{opt_id}`                                                            | `UpdateWorkItemPropertyOption` | option                     | `:92`                                                     |
| DELETE           | `…/options/{opt_id}`                                                            | –                              | 204                        | `:109`                                                    |
| GET/POST         | `/workspaces/{ws}/work-item-properties/{prop_id}/options` (**workspace-level**) | – / create                     | `[option]` / option        | `sdk:api/workspace_work_item_properties/options.py:25,43` |
| GET/PATCH/DELETE | `…/options/{opt_id}`                                                            | – / update / –                 | option / option / 204      | `:80,64,93`                                               |

`WorkItemPropertyOption` (response, `extra="allow"`, required: `name`): `id, deleted_at, created_at, updated_at, name, sort_order:float, description, logo_props, is_active, is_default, external_source, external_id, created_by, updated_by, workspace, project, property, parent`.
`CreateWorkItemPropertyOption`: `name (req), description?, is_active?, is_default?, external_source?, external_id?, parent?`. `Update…`: all optional.
Note: MCP's `create_option` passes a `color` arg in its tool signature but the SDK model has **no `color` field** (`extra="ignore"`), and MCP's `CreateWorkItemPropertyOption(name=…, color=…)` therefore drops it silently. The `options` JSON given at property create also goes through this model. Color is not persisted in the contract.

### 2.4 Property values (per work item)

Project-level only; there is no workspace-level variant and no v2 variant.

| Method | Path                                                                                       | Body                                   | Response                                                         | SDK cite                                    |
| ------ | ------------------------------------------------------------------------------------------ | -------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------- |
| GET    | `/workspaces/{ws}/projects/{pid}/work-items/{wi_id}/work-item-properties/{prop_id}/values` | –                                      | `WorkItemPropertyValueDetail` or `[WorkItemPropertyValueDetail]` | `sdk:api/work_item_properties/values.py:50` |
| POST   | same                                                                                       | `CreateWorkItemPropertyValue` (upsert) | detail or list                                                   | `:87`                                       |
| PATCH  | same                                                                                       | `CreateWorkItemPropertyValue`          | detail or list                                                   | `:133`                                      |
| DELETE | same                                                                                       | –                                      | 204                                                              | `:167`                                      |

- SDK picks list vs single by `isinstance(response, list)`. Rule: **`is_multi=true` property returns a JSON array; otherwise an object.**
- Retrieve and update raise on 404 when no value set.
- MCP uses only GET, POST, DELETE (`mcp:workitem_property.py:413,423,438`). PATCH is not used.

`CreateWorkItemPropertyValue` (`sdk:models/work_item_properties.py`): `value: str|bool|int|float|[str]|{"description_html": str}` (required), `external_id?`, `external_source?`.
Value typing by property type: TEXT/URL/EMAIL/FILE = string; DATETIME = `"YYYY-MM-DD"` or `"YYYY-MM-DD HH:MM:SS"`; DECIMAL = number; BOOLEAN = bool; OPTION/RELATION = uuid string (or list of uuid when `is_multi`); RICH_TEXT = object `{description_html}` (server must 400 with text `Rich text value must be an object` when a bare string is sent, for MCP's helpful message to work; optional).
Multi-value POST/PATCH = full replace (sync).

`WorkItemPropertyValueDetail` (response; `extra="allow"`): **required** `id:str, property_id:str, issue_id:str, value: str|bool|float|null` (the key `value` must be present). Optional `value_type:str, value_detail:{id?, description_html:str(req), description_stripped:str}, external_id, external_source, created_at, updated_at`.
For RICH_TEXT, `value` is the id of the stored description and `value_detail` holds the HTML.
Also defined but not returned by any call: `WorkItemPropertyValue` (`value_text, value_boolean, value_decimal, value_datetime, value_uuid, value_option, issue, property …`). Dead for our purposes.

### 2.5 Worklogs (v1)

| Method | Path                                                          | Body                               | Response                               | SDK cite                             |
| ------ | ------------------------------------------------------------- | ---------------------------------- | -------------------------------------- | ------------------------------------ |
| GET    | `/workspaces/{ws}/projects/{pid}/work-items/{wi_id}/worklogs` | params                             | `[WorkItemWorkLog]` (bare array)       | `sdk:api/work_items/work_logs.py:28` |
| POST   | same                                                          | raw dict `{duration, description}` | `WorkItemWorkLog`                      | `:49`                                |
| PATCH  | `…/worklogs/{log_id}`                                         | raw dict                           | `WorkItemWorkLog`                      | `:71`                                |
| DELETE | `…/worklogs/{log_id}`                                         | –                                  | 204                                    | `:88`                                |
| GET    | `/workspaces/{ws}/projects/{pid}/total-worklogs`              | –                                  | `[{"issue_id": str, "duration": int}]` | `sdk:api/projects.py:120`            |

There is **no GET-by-id** for a single worklog in v1.

`WorkItemWorkLog` (`sdk:models/work_items.py:639-653`, all optional, `extra="allow"`): `id, created_at, updated_at, description:str, duration:int, created_by:str, updated_by:str, project_id:str, workspace_id:str, logged_by:str`.
Create/update models (`:656-675`) list `description, duration, created_by, updated_by` but the resource sends the raw dict MCP built (only `duration`, `description`).
Wire body from MCP: `duration` (int) and optional `description`; update omits unset fields (`mcp:tools/work_log.py:64-88`).

**Units, unresolved conflict:**

- MCP: `FOOTER = "duration is in minutes."` (`mcp:tools/work_log.py:23`).
- SDK: `ProjectWorklogSummary.duration` "Total duration logged for this work item in seconds" (`sdk:models/projects.py:149-152`).
- No other statement in either repo. The v2 integration tests only use `duration=30/45/90` without units. **Could not determine the true unit from these sources.** Store the integer as given and return it unchanged; for `total-worklogs` keep the same unit as the stored value so both surfaces stay consistent. Resolve against upstream Plane CE/EE server code if the summary figure must be correct.

Gating: MCP wraps work_log in `plan_gated("Time tracking")` (402 or the "upgrade your plan" 400). Project field `is_time_tracking_enabled` exists on the project model (`mcp:tools/project.py:70,170,261`). Whether the server must refuse worklogs when this flag is off: **not determinable from the clients**.

### 2.6 Feature flags (needed by MCP, v1)

| Method | Path                                       | Body    | Response           | Cite                        |
| ------ | ------------------------------------------ | ------- | ------------------ | --------------------------- |
| GET    | `/workspaces/{ws}/features`                | –       | `WorkspaceFeature` | `sdk:api/workspaces.py:108` |
| PATCH  | same                                       | partial | `WorkspaceFeature` | `:118`                      |
| GET    | `/workspaces/{ws}/projects/{pid}/features` | –       | `ProjectFeature`   | `sdk:api/projects.py:184`   |
| PATCH  | same                                       | partial | `ProjectFeature`   | `:198`                      |

- `WorkspaceFeature` (`sdk:models/workspaces.py:45-65`, `extra="allow"`): `project_grouping, initiatives, teams, customers, wiki, pi, work_item_types, releases, states_owned_by_workspace` (all `bool|null`; `states_owned_by_workspace` is read-only, rejected as input).
- `ProjectFeature` (`sdk:models/projects.py:193-207`): `epics, modules, cycles, views, pages, intakes, work_item_types, workflows, parallel_cycles, project_updates` (`bool|null`).
- MCP reads `workspace.work_item_types` (governance flag for types, `mcp:toolkit/governance.py:GOVERNED_BY`) and `project.work_item_types`.
- **Minimum for a non-governed (project-owned types) server:** `GET /workspaces/{ws}/features` must return `work_item_types:false` (or omit it), and project features must answer GET/PATCH with `work_item_types` toggling.

### 2.7 Work item link to type

- `WorkItem.type_id` (`sdk:models/work_items.py:21,62,…`) is sent on create via MCP `workitem create` `type_id` (`mcp:tools/workitem.py:328,382`). The work item API must accept and return `type_id` (and `is_epic` on related items, `:461`). Outside this task's endpoints but required for types to be usable.

### 2.8 Governance endpoints (SDK only, **not exposed by MCP**)

`sdk:api/work_item_type_governance/*` (workspace-level types governance, workflows pins). The MCP greps for "governance" only match its own error-parsing helper, not these endpoints. All workspace-level except the per-project ones:
| Method | Path | Cite |
|---|---|---|
| GET/PATCH | `/workspaces/{ws}/work-item-types/{type_id}/governance` | `base.py:44,61` |
| POST | `…/governance/preview` | `:77` |
| GET/POST | `…/governance/pins` | `pins.py:111,128` |
| DELETE | `…/governance/pins/{pin_id}` | `:143` |
| GET | `/workspaces/{ws}/projects/{pid}/work-item-types/workflows` | `project_workflows.py:177` |
| GET | `…/work-item-types/{type_id}/workflows` | `:189` |
| GET/PUT | `…/work-item-types/{type_id}/workflow` | `:204,230` |
| POST | `/workspaces/{ws}/projects/{pid}/workflow-fallback-preview` | `:247` |
Models: `sdk:models/work_item_type_governance.py`. Skip unless workflows are implemented.

## 3. v2 endpoints (SDK only, no MCP tool calls them)

Base `/api/v2`. Update verb is **PATCH** everywhere ("v2 has no PUT"). Detail URL = collection + `{pk}/`. Custom actions are POST `…/{pk}/{action}/` unless stated. Query: `fields` (sparse field selection, validated client-side against an allow-list), `order_by`, `per_page`, `offset`, `paginate=cursor`, `cursor`, `count=false`, `expand`.

### 3.1 Types

| Method               | Path                                                        | Notes                                                                                                                     | Cite                                                                           |
| -------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| GET / POST           | `/workspaces/{slug}/projects/{project_id}/work-item-types/` | project-level; filters `external_id, external_source, name, search`; order_by `±created_at, ±id, ±level, ±name`           | `sdk:api/v2/work_item_types/__init__.py:~72` (class `WorkItemTypes`, `path =`) |
| GET / PATCH / DELETE | `…/work-item-types/{pk}/`                                   |                                                                                                                           | same                                                                           |
| POST                 | `…/work-item-types/enable/`                                 | enable project epic/system type, idempotent, no body, returns type                                                        | `extra_paths` same class                                                       |
| POST                 | `…/work-item-types/import/`                                 | body `{"work_item_types":[ids]}`, returns nothing                                                                         | same                                                                           |
| POST                 | `…/work-item-types/{pk}/mark-default/`                      | returns type                                                                                                              | same                                                                           |
| GET                  | `…/work-item-types/{pk}/schema/`                            | query `include`; returns `WorkItemTypeSchema` `{type_id,type_name,type_description,type_logo_props,fields,custom_fields}` | same                                                                           |
| GET / POST           | `/workspaces/{slug}/work-item-types/`                       | workspace-level                                                                                                           | class `WorkspaceWorkItemTypes`                                                 |
| GET / PATCH / DELETE | `/workspaces/{slug}/work-item-types/{pk}/`                  |                                                                                                                           |                                                                                |
| POST                 | `/workspaces/{slug}/work-item-types/{pk}/mark-default/`     |                                                                                                                           |                                                                                |
| GET                  | `…/work-item-types/{type_id}/properties/` and `/{pk}/`      | project- and workspace-scoped linked properties                                                                           | `sdk:api/v2/work_item_types/properties.py`                                     |
| POST                 | `…/work-item-types/{type_id}/properties/`                   | body `{"properties":[ids]}` -> `{"properties":[all linked ids]}` ("link")                                                 |                                                                                |
| DELETE               | `…/work-item-types/{type_id}/properties/{pk}/`              | "unlink"; also deletes values on every work item of the type                                                              |                                                                                |

v2 type model (`sdk:models/v2/work_item_types.py`): read `{id (req), name, description, is_active, is_default, is_epic, level:float, logo_props, created_at:datetime}`; create `{name (req), description, is_active, external_id, external_source}` only (server-managed: `logo_props, is_default, is_epic, level`); update same, all optional.

### 3.2 Properties, options, contexts

| Method                      | Path                                                                                                                                  | Cite                                                   |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| GET / POST                  | `/workspaces/{slug}/projects/{project_id}/work-item-properties/` (filters `display_name, external_id, external_source, name, search`) | `sdk:api/v2/work_item_properties/__init__.py:60`       |
| GET / PATCH / DELETE        | `…/work-item-properties/{pk}/`                                                                                                        |                                                        |
| GET / POST                  | `/workspaces/{slug}/work-item-properties/`                                                                                            | `:197`                                                 |
| GET / PATCH / DELETE        | `…/work-item-properties/{pk}/`                                                                                                        |                                                        |
| GET / POST                  | `/workspaces/{slug}/projects/{project_id}/work-item-properties/{property_id}/options/`                                                | `sdk:api/v2/work_item_properties/options.py:27`        |
| GET / PATCH / DELETE        | `…/options/{pk}/`                                                                                                                     |                                                        |
| GET / POST                  | `/workspaces/{slug}/work-item-properties/{property_id}/options/`                                                                      | `workspace_options.py:26`                              |
| GET / PATCH / DELETE        | `…/options/{pk}/`                                                                                                                     |                                                        |
| GET / POST / PATCH / DELETE | `/workspaces/{slug}/work-item-properties/{property_id}/contexts/` (+`{pk}/`)                                                          | `contexts.py:33` (v2-only concept: per-scope override) |

v2 models (`sdk:models/v2/work_item_properties.py`): property read `{id, created_at, default_value, description, display_name, external_id, external_source, is_active, is_multi, is_required, logo_props, name, options:[any], property_type, relation_type, settings:any, validation_rules}`; create requires `display_name, property_type` and takes `options:[{name, description, external_id, external_source, is_default}]`; option read `{id, description, external_id, external_source, is_default, name, sort_order}`; context shape in file lines ~100-208 (`applies_to_all_projects, applies_to_all_work_item_types, issue_type_ids, project_ids, options[{id,name,description,is_default,sort_order}], default_value, is_multi, is_required, settings, sort_order, name`).
v2 property type literal omits `CASCADING`. **There is no v2 property-values endpoint** (the only `values` in v2 is customer property values).

### 3.3 Worklogs

| Method               | Path                                                                                                                                           | Cite                                   |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- |
| GET / POST           | `/workspaces/{slug}/projects/{project_id}/work-items/{work_item_id}/worklogs/`                                                                 | `sdk:api/v2/work_items/worklogs.py:23` |
| GET / PATCH / DELETE | `…/worklogs/{pk}/`                                                                                                                             |                                        |
| GET                  | `/workspaces/{slug}/projects/{project_id}/worklogs/summary/` -> bare array `[{"work_item_id":str,"duration":int}]` (no envelope, no `fields=`) | `sdk:api/v2/worklogs.py:13`            |

- List filters: `duration__gte, duration__lte, logged_by_id, search`; order_by `±created_at, ±id`; `expand`; `fields` from `all, created_at, created_by_id, description, duration, id, logged_by_id, updated_at, work_item_id` (`_generated/constants.py:10659`, `:12103`, `:11617`).
- Models (`sdk:models/v2/work_items.py:245-269`): read `{id (req), created_at, created_by_id, description, duration:int, logged_by_id, updated_at, work_item_id}`; create `{duration:int (req), description}`; update both optional. Field names use `_id` suffix, unlike v1 (`created_by`, `logged_by`, `project_id`, `workspace_id`).
- Namespace in client: `client.v2.workspaces.projects.work_items.…` (seen in MCP for subscribers); worklogs summary hangs off the project (`sdk:api/v2/_loaded/project.py:310`).
- v2 feature toggles: `GET/PATCH /workspaces/{slug}/features/` and `…/projects/{project_id}/features/` (`sdk:api/v2/features.py:27,45`). Note `workspace_features_update` operation id.

## 4. MCP v0.3.7 tools that touch the three features

The MCP registers one tool per resource with an `action` argument, and keeps legacy names as aliases (`mcp:tools/registry.py`, `LEGACY` dicts). All run through `get_plane_client_context()` -> `(client, workspace_slug)`.

### 4.1 `workitem_type` (`mcp:tools/workitem_type.py`, decorators `plan_gated("Work item types")` + `scoped(…, "work_item_types")`)

Actions: `list, retrieve, resolve, create, update, delete, import_to_project`. Legacy aliases: `list_work_item_types, retrieve_work_item_type, resolve_work_item_type, create_work_item_type, update_work_item_type, delete_work_item_type, import_work_item_types_to_project`.
| Action | Without `project_id` (workspace) | With `project_id` (project) |
|---|---|---|
| list | `GET /workspaces/{ws}/work-item-types` | `GET …/projects/{pid}/work-item-types` (+ `cursor`/`per_page` query) |
| retrieve | `GET /workspaces/{ws}/work-item-types/{id}` | `GET …/projects/{pid}/work-item-types/{id}` |
| create | `POST /workspaces/{ws}/work-item-types` | `POST …/projects/{pid}/work-item-types` |
| update | `PATCH /workspaces/{ws}/work-item-types/{id}` | `PATCH …/projects/{pid}/work-item-types/{id}` |
| delete | `DELETE` same | `DELETE` same |
| import_to_project | – | `POST …/projects/{pid}/import-work-item-types` `{"work_item_types":[…]}` |
| resolve (find-or-create by exact stripped name) | – | sequence: `GET` project types; if no match -> `GET /workspaces/{ws}/features`; if `work_item_types` true -> `GET`/`POST` workspace types then `import-work-item-types`; else `GET …/projects/{pid}/features`, `PATCH` it with `{"work_item_types":true}` if off (a 400 with `workspace_managed` triggers the workspace path), then `POST` project type |
Also uses `workitem create type_id` (`mcp:tools/workitem.py:382`).

### 4.2 `workitem_property` (`mcp:tools/workitem_property.py`, `plan_gated("Work item properties")` + `scoped("work item properties")`)

Actions: `list, retrieve, create, update, delete, manage_type_properties, list_options, retrieve_option, create_option, update_option, delete_option, get_value, set_value, delete_value` (legacy aliases `*_work_item_property*` in `LEGACY`).
Scope resolution (`_scope_of`, line ~220): `project_id + workitem_type_id` = type-scoped project endpoints; `project_id` alone = project-flat (`*_project`); neither = workspace endpoints.
| Action | Endpoint(s) |
|---|---|
| list, no ids | `GET /workspaces/{ws}/work-item-properties` |
| list, type only | `GET /workspaces/{ws}/work-item-types/{t}/properties` (ids) then filter workspace list |
| list, project only | `GET …/projects/{pid}/work-item-properties` (404 -> `[]`) |
| list, project+type | `GET …/projects/{pid}/work-item-types/{t}/work-item-properties`; empty -> falls back to project-flat then workspace-by-type |
| retrieve/update/delete | scope-dependent endpoints from 2.2 (type-scoped path uses `work_item_property_id`; flat and workspace use `property_id`) |
| create | type+project: `POST …/work-item-types/{t}/work-item-properties`; project only: `POST …/projects/{pid}/work-item-properties`; workspace type only or on `workspace_managed` 400: `POST /workspaces/{ws}/work-item-properties` then `POST /workspaces/{ws}/work-item-types/{t}/properties {"properties":[id]}`; sends `is_active=true` there when unset |
| manage_type_properties | workspace: `POST`/`DELETE …/work-item-types/{t}/properties[/{p}]`; project: `POST …/projects/{pid}/work-item-types/{t}/properties`, `DELETE …/properties/{p}` (falls back to workspace on `workspace_managed` 400) |
| list/retrieve/create/update/delete `_option` | project-level or workspace-level option endpoints from 2.3 |
| get_value / set_value / delete_value | 2.4 (project-level only). `set_value` = POST; rich text sends `{"value":{"description_html":…}}` |

### 4.3 `work_log` (`mcp:tools/work_log.py`, `plan_gated("Time tracking")`)

Actions: `list` (`cursor`, `per_page`), `create` (`duration` required int, `description`), `update`, `delete`. Legacy: `list_work_logs, create_work_log, update_work_log, delete_work_log`. Endpoints: 2.5 (project-level only). No "retrieve".

### 4.4 Adjacent tools relevant to the same features

- `project` tool: `worklog_summary` -> `GET …/projects/{pid}/total-worklogs`; `get_features`/`update_features` -> project features; project create/update takes `is_time_tracking_enabled` (`mcp:tools/project.py:70,79-82,170,261,280-285`).
- `workspace` tool: `get_features` / `update_features` (`mcp:tools/workspace.py:60-72`).
- Others (PQL `cf["<property id>"]` filter in work item lists) rely on the server's PQL support for custom fields; out of scope for these endpoints.

## 5. Recommended implementation sets

### 5.1 MVP: everything the MCP needs for these three features (all v1)

Base `/api/v1`, trailing-slash routes, array responses, `X-Api-Key` auth.

Types

1. `GET, POST /workspaces/{ws}/projects/{pid}/work-item-types/`
2. `GET, PATCH, DELETE /workspaces/{ws}/projects/{pid}/work-item-types/{id}/`
3. `POST /workspaces/{ws}/projects/{pid}/import-work-item-types/`
4. `GET, POST /workspaces/{ws}/work-item-types/` and `GET, PATCH, DELETE …/{id}/` (workspace-level; MCP calls them whenever `project_id` is omitted, and in `resolve`)
5. `GET, POST /workspaces/{ws}/work-item-types/{id}/properties/`, `DELETE …/{prop_id}/`

Properties 6. `GET, POST /workspaces/{ws}/projects/{pid}/work-item-types/{t}/work-item-properties/` and `GET, PATCH, DELETE …/{prop}/` 7. `GET, POST /workspaces/{ws}/projects/{pid}/work-item-properties/` and `GET, PATCH, DELETE …/{prop}/` 8. `POST /workspaces/{ws}/projects/{pid}/work-item-types/{t}/properties/` (returns `{"properties":[…]}`), `DELETE …/{prop}/` 9. `GET, POST /workspaces/{ws}/work-item-properties/` and `GET, PATCH, DELETE …/{prop}/` 10. Options, project-level: `GET, POST …/projects/{pid}/work-item-properties/{p}/options/`, `GET, PATCH, DELETE …/{opt}/` 11. Options, workspace-level: `GET, POST /workspaces/{ws}/work-item-properties/{p}/options/`, `GET, PATCH, DELETE …/{opt}/` 12. Values: `GET, POST, (PATCH,) DELETE /workspaces/{ws}/projects/{pid}/work-items/{wi}/work-item-properties/{p}/values/` (single object vs array on `is_multi`; PATCH is SDK-only)

Worklogs 13. `GET, POST /workspaces/{ws}/projects/{pid}/work-items/{wi}/worklogs/`, `PATCH, DELETE …/{id}/` 14. `GET /workspaces/{ws}/projects/{pid}/total-worklogs/` (MCP `project worklog_summary`)

Support 15. `GET, PATCH /workspaces/{ws}/features/` and `GET, PATCH /workspaces/{ws}/projects/{pid}/features/` (flags `work_item_types`, plus read-only `states_owned_by_workspace`). 16. `type_id` accepted and returned on work item create/read. 17. Error bodies: JSON object; use 402 (or 400 with "upgrade your plan to enable X") for plan gates, and the `workspace_managed`/`workspace_not_managed` codes only if both governance modes are implemented.

If you implement only project-owned types (no workspace governance), items 4 (list/retrieve minimum), 5, 9, 11 are still hit by MCP when `project_id` is omitted or when it falls back to workspace-wide property lists (`list` with no ids calls item 9 first). **Item 9 GET is required**, and item 4 GET list is required. Writes to items 4, 5, 9, 11 are only reached in the workspace-owned mode or by explicit workspace calls.

### 5.2 Nice-to-have (SDK only)

- v2 surface in section 3 (types, properties, options, contexts, worklogs, summary, features, schema, mark-default, enable, import). No MCP tool uses it. Implement only if some other official client (SDK consumers, web app) needs `/api/v2`.
- v1 governance, pins, workflow endpoints (2.8).
- `PATCH` of property values is SDK-only but is cheap to add alongside POST.
- `GET` single worklog: absent from v1, present in v2 only.

## 6. Not determined

- Worklog `duration` unit (minutes per MCP footer vs seconds per SDK summary docstring). See 2.5.
- Exact HTTP header spelling the MCP server sends for API-key auth (the SDK sends `X-Api-Key`; HTTP headers are case-insensitive so it does not matter for Django).
- Whether the server must return 404 vs 400 for several edge cases: only the cases listed in 1.5 are observable in client code.
- Server-side validation rules (uniqueness of names, `level`, `is_epic` semantics, option `color`). Clients do not encode them. `color` in particular: MCP tool exposes it, SDK model has no field.
- Behaviour of the v1 list endpoints' query params (`cursor`, `per_page`): the SDK passes them; whether the upstream server honours them for these array endpoints is not visible here.
- Anything in `plane/api/v2/_generated/constants.py` beyond what is quoted (12k lines, only the relevant slices were read).
- The tests directories (`sdk/tests`, `mcp/tests`) were not read for response fixtures except two v2 worklog tests; they may contain more precise sample payloads.

## 7. Epics and initiatives

Epics and initiatives are specified in [the design spec](../superpowers/specs/2026-12-04-epics-initiatives-design.md), section API. What this server serves differs from the sections above in these points:

- Work item types are served at project level only. The workspace-level endpoints (`/workspaces/{ws}/work-item-types` and below) and `POST /workspaces/{ws}/projects/{pid}/import-work-item-types` are not served.
- `GET /workspaces/{ws}/features` always answers `initiatives: false` (initiatives are hidden since INFRA-116, their data and endpoints kept) and `work_item_types: false`, so the MCP keeps types per project. PATCH refuses any change to these values.
- Initiative `description` is read-only text (the stored `description_stripped`), because plane-sdk 0.3.3 types it `str | None`.

## 8. Pages

`plane-sdk` 0.3.3 (`sdk:api/pages.py`, `sdk:models/pages.py`) calls `pages/`, `pages/<id>/` and `pages/<id>/archive/` under the workspace and under a project. Lists are the v1 envelope. Updates are `PUT` with the null fields left out, archiving is `POST` and unarchiving `DELETE` on `archive/`. What the fork serves and refuses is in [pages-api.md](pages-api.md).
