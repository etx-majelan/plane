# majelanX fork of Plane Community Edition

This repository is an independent fork of [makeplane/plane](https://github.com/makeplane/plane), maintained by majelanX for its own self-hosted tracker. It is not affiliated with, endorsed by or supported by Plane Software, Inc. The code stays under the AGPL-3.0 license of the upstream project.

## What the fork adds

Plane Community Edition lacks three features we need, and the fork adds them:

- work item types, built on the `IssueType` and `ProjectIssueType` models that upstream already ships;
- custom work item properties, with options and per-item values;
- worklogs (time tracking).

The API follows the paths and payloads of the official [plane-python-sdk](https://github.com/makeplane/plane-python-sdk) v0.3.3 and [plane-mcp-server](https://github.com/makeplane/plane-mcp-server) v0.3.7, so both work against this server without changes. See [api-contract.md](api-contract.md).

GitHub synchronisation and the Jira import are not part of this repository.

## Branches and upstream

- `main` starts at upstream tag `v1.5.1`. Fork commits sit on top of it.
- We rebase on upstream release tags only, never on upstream `preview`.
- Fork code lives in its own Django app with its own migrations. Upstream files get small patches only (app registration, URL includes, UI entry points), to keep rebases cheap.
- New files carry `SPDX-License-Identifier: AGPL-3.0-only` and a majelanX copyright line. Upstream headers are left as they are.

Set up a clone:

```bash
git clone git@github.com:etx-majelan/plane.git
cd plane
git remote add upstream https://github.com/makeplane/plane.git
git remote set-url --push upstream DISABLE
```

Rebase on a new upstream tag:

```bash
git fetch upstream tag vX.Y.Z --no-tags
git switch -c rebase/vX.Y.Z main
git rebase --onto vX.Y.Z v1.5.1   # replace v1.5.1 with the tag main is currently based on
```

Then run the tests, check that the fork's migrations still depend on an existing upstream migration, and open a pull request.

## Documents

- [plan.md](plan.md): scope, decisions and phases.
- [findings.md](findings.md): facts checked while planning (upstream layout, trademark status, the Hangar fork).
- [api-contract.md](api-contract.md): the endpoints and payloads the official SDK and MCP server expect.
