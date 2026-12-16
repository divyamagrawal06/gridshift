# UI redesign (branch `redesign/ui`)

Design brief and tokens: [`frontend/DESIGN.md`](../../frontend/DESIGN.md).

## Routes

- `/` is the home page from PR #4 (`frontend/src/Home.tsx`, unchanged). Its "Open the planner" links still point at `#planner`; the router sends `/#planner` to the app.
- `/app`, `/app/workflow`, `/app/schedule`, `/app/evaluation` and `/app/data` are the redesigned planner. Home's own `HomeLink` (`#home`) is in the app's sidebar and phone bar and returns to `/`.

## How the merged features are placed

Components from the merged PRs are used as they are, with no edits:

- `BackupCard` (PR #3) on Schedule. A recommended run previews `schedule_with_backup` on the timeline and is drawn on the supply rail, as main's Gantt did.
- `UpcomingCuts` (PR #5) on Data, above the TrustBridge summary.
- Workspace export (PR #3) is the "Export workspace" button on Data, with the same JSON payload.

Both components rely on shared class names from the old `styles.css` (`panel`, `button`, `form-field`, `status-chip`, ...). The redesign removed that file, so `frontend/src/styles/merged-components.css` carries those rules, generated from main's `styles.css`: the backup rules verbatim and the shared classes scoped under `.legacy-ui`, the wrapper both components sit in.

## Deploying

The planner now has real paths, so the host must serve `index.html` for them. On Amplify Hosting, add a rewrite under **Hosting → Rewrites and redirects**: source `</^[^.]+$|\.(?!(css|js|json|svg|png|woff2|webmanifest)$)([^.]+$)/>`, target `/index.html`, type `200 (Rewrite)`. Offline, the service worker already serves the cached page for any route. The service worker cache is `gridshift-shell-v8` (main's live build uses v7), so returning visitors pick up the new build.
