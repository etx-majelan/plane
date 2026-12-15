# Pages in the public API

The v1 API serves project pages on the routes `plane-sdk` 0.3.3 and `plane-mcp-server` 0.3.7 already call, so the MCP page tools work with the fork (INFRA-80). The code is in `apps/api/plane/majelan/api/pages.py` and, for the document itself, `apps/live/src/controllers/page-content.controller.ts`.

## Routes

Every route exists twice, under `/api/v1/workspaces/<slug>/pages/` and under `/api/v1/workspaces/<slug>/projects/<project_id>/pages/`. The workspace form covers the pages of every project the caller belongs to.

| Route                                      | Result                                                                    |
| ------------------------------------------ | ------------------------------------------------------------------------- |
| `GET pages/`                               | Paginated list, newest first, archived pages included, without the bodies |
| `POST pages/`                              | 201 and the page. Project form only: the workspace form answers 400       |
| `GET pages/<id>/`                          | The page with `description_html`                                          |
| `PUT pages/<id>/`                          | Changes `name`, `description_html` or both. Any other field answers 400   |
| `POST pages/<id>/archive/`, `DELETE` on it | 204. Archives or unarchives the page and the pages under it               |
| `DELETE pages/<id>/`                       | 204, or 400 while the page is not archived                                |

Creating with `parent_id`, `collection_id` or `archived_at` answers 400: the fork has no nested pages created this way and no collections. `anchor`, `collection_id` and `page_collection_id` are always null in responses, and `description_binary` is never sent.

## Rights

The API key acts as its user, with the rights that user has in the web app.

| Action                     | Who                                                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Read                       | Owner; for a public page, members and admins of the project, and guests when the project lets guests see everything |
| Create                     | Project members and admins                                                                                          |
| Change name or content     | Owner; members and admins for a public page                                                                         |
| Archive, unarchive, delete | Owner; project admins for a public page                                                                             |

A private page that belongs to someone else answers 404, and so does a page of another project. Pages of archived projects are not served. A locked or archived page refuses changes with 400.

## Writing to a page people have open

A page is a Yjs document, and its HTML is only a copy. A `PUT` therefore goes through the live server:

1. The API locks the row and sends the stored document with the new HTML or name to `POST /live/page-content/`. Live edits the document where it differs from the new HTML and returns it. Nothing reaches the editors yet.
2. The API saves the document, its HTML and the name, then commits.
3. The API sends the difference to `POST /live/page-content/publish/`. Every live replica applies it to its open copy, and the editors show it.

If live does not answer step 1, the API returns 502 and changes nothing. If step 3 fails, the page is saved but editors already open on it keep the old text and can save it back; the error is in the API logs. An editor's own save that was already waiting when the API took the lock can also overwrite the stored copy.

Text typed at the same time in another block is kept, but when the `PUT` changes blocks both above and below it, it can end up in a neighbouring block. Unchanged and edited blocks also keep the attributes only the editor sets, such as block ids, although `description_html` in the answer does not show them. Comment highlights stay on blocks whose text does not change. A client that sends back `data-comment-thread-id` spans keeps them too. The comment threads themselves are never deleted.

The HTML sanitizer removes work item embeds, so a `PUT` of `description_html` drops any the page had. No page of ours had one on 2026-12-15.

A new page has no document until someone opens it or the API changes it. Live converts the HTML to the same document each time, so two conversions of the same page merge without duplicating its text.

## Configuration

The API and the worker need `LIVE_BASE_URL` (for us, the in-cluster address of the live service) and `LIVE_SERVER_SECRET_KEY`, the same key as live. Without `LIVE_BASE_URL`, reading, creating, archiving and deleting work and `PUT` answers 502. Page duplication in the web app does not call live: the copy is converted when someone opens it.
