# Working on Tail Trails Prototype

## Project and scope

Tail Trails is a Django 5.2 / Python 3.14 application with PostgreSQL, server-rendered templates and vanilla JavaScript. Read README.md, CONTRIBUTING.md and GIT_WORKFLOW.md before editing. User instructions take precedence over this file. Installations start with an empty database. Upgrades are supported beginning with the 2026.12.02.13 release.

## Implementing changes

- Trace affected forms, views, templates, JavaScript, models and tests together. Enforce permissions and validation in Python; browser behavior supplements them.
- Employees and Administrators maintain animal records and can view paginated, read-only per-animal history. Staff can archive and restore records; permanent animal-record deletion is out of scope. The project scope excludes a global admin activity log. Keep confirmed Deceased status, reason and confirmation details permanent.
- Staff can add volunteer activities but cannot edit or delete existing entries. Keep administrator Total Hours replacement independent of the activity log. Volunteers can read only their own activity log and adjustment in My activities.
- Require an explicit volunteer ID when staff log an activity; do not default writes to the first list result. Sort both activity logs by activity date newest first with a stable same-day order. Keep activity types on one line and reserve usable width for Notes. Let only the table scroll sideways on narrow screens; keep its title, count and pagination outside the scroll area.
- Vaccination, heartworm and flea status are required, start blank and offer Unknown. Vaccination notes were removed.
- Keep Kennel, Foster Contact and Litter Information in their own responsive conditional sections. Foster uses name/phone/email, with phone/email required and contact details staff-only. Nursing requires litter size; estimated DOB and estimated weaning date are optional. Keep browser and server rules synchronized.
- Use optional known-value checkboxes for staff and volunteer Temperament/Good With. Empty official selections display as Unknown. Energy level is optional Low/Medium/High, with the editor behavior fields and volunteer updates. Preserve energy through photo finalization and cancellation. Mark private editor fields according to the staff profile visibility rules.
- Volunteer observation/choice/note/photo fields are individually optional; require at least one meaningful field or photo. Checkbox suggestions contain known choices only.
- Volunteers see only their own contributions, without review status, reviewer identity or internal rejection reasons. Staff-only notes, deceased confirmation details and original downloads must stay restricted, including direct media URLs.
- The animal bank holds at most 20 photos; publish at most five, with a published cover. New images start unpublished. Explicit deletion/rejection removes bytes after commit and clears shared file references; retained contribution metadata uses the server-rendered Image no longer available placeholder. Enforce media permissions on direct URLs.
- Keep Docker Compose folder bind mounts beside the Compose file. Do not add named volumes. Publish the application port only on IPv4/IPv6 loopback using TAILTRAILS_PORT from .env; leave HTTPS/HSTS to the reverse proxy.
- Keep applied migrations, including shelter/migrations/0001_initial.py, intact. Add a forward migration only when a schema or data change requires it. Preserve permanent deceased-status triggers and verify schema changes on both a fresh database and an existing installation.
- Use locked, hashed dependencies from requirements.lock. When adding dependencies, update requirements.in and regenerate the lock, preserving unrelated pins unless explicitly updating them. SVG logo rendering requires Cairo, which Docker installs.
- Resumable uploads use UploadTransfer/UploadTransferFile with owner/purpose checks, fixed expiry, SHA-256 chunks and authoritative offsets. Retain ready bytes after form validation failure; consume once with an idempotent result receipt. Cleanup must include partial/ready/consumed sessions, with deletion after commit. A failed crop batch must roll back generated files without deleting sources.
- Branding images upload once into private BrandingUploadSession/PendingBrandingUpload records. Final saves send tokens/crops, not the files again. Validate owner, asset kind and expiry; keep drafts on validation failure, and clean pending files on success, discard or expiry using the shared cleanup schedule. Apply settings/crops atomically and defer replaced-file deletion until commit.
- Store weights/heights as kg (3 decimals) and cm (1 decimal). DEFAULT_MEASUREMENT_UNITS defaults to imperial; browser preferences may override it. Unit switches must not rewrite authoritative inputs or round saved values. Use one Measurements selector for both editing sub-boxes. Profile unit changes update in place, preserve scroll/search context and respect standard digit limits. Recorded/conversion notes belong only in the editor. Match server/browser half-up conversions. Weeks accept only whole ages; Months/Years allow one decimal.
- Crop help should describe choosing the visible area, without pipeline details. Image-only cancellation must preserve other work: staff profiles stay saved, volunteer text returns to the form without submitting, and branding name/colors survive image discard. General branding Cancel discards all unsaved settings.
- Show an immediate status beside crop save actions during server processing. Respect reduced motion, prevent duplicate actions, and preserve the chosen post-save destination.
- Compare exact original bytes within each upload and against that animal’s bank. Check volunteer uploads against the contributor’s own active photos. Run checksum preflight in the picker. Volunteer preflight may only match published bank images and their own active contributions. Keep the full server-side check against received bytes. Skip writes for duplicate-only unchanged forms. Recheck before crop finalization and bank approval. Physical files remain independent when an upload is allowed.
- **Review and edit profile** opens the animal editor with the volunteer’s written suggestion in a sticky reference panel on wide screens and a collapsible panel above the form at narrower widths. Staff enter their own edits. **Save profile and accept suggestion** archives the suggestion in the same transaction as the profile save. Opening, canceling or failing validation leaves it Pending. Rejecting is a separate action with an optional staff-only reason. Photo approval adds only to the unpublished bank. Review of written suggestions and photos stays independent. Lock the animal and recheck capacity on bank mutations.
- Existing animal and organization editors require a per-tab lease held by the account and login session. Serialize acquisition, renewal, release and protected writes on the target row. Check the saved revision before enabling a waiting editor. Keep validation errors editable, preserve the stale form for copying after lock loss and release after successful saves. Django admin is read-only for protected records. A staff member enters the normal per-animal lease workflow when opening the editor from a suggestion. Volunteer contribution forms and review lists stay outside that workflow. Organization settings request a new lock automatically after saving and on reload. Preserve lock contention between tabs, including tabs signed in as the same account.
- Keep uploaded originals private. Rasterize supported static SVG logos without external resources and serve only the rasterized image. Preserve PNG and SVG logo transparency in pending and saved previews and published logos. Keep crop previews at normal brightness during lock checks. Verify upload, reload, replacement and removal for the logo, banner and browser icon.
- Use organization theme colors for banner tint, login and informational notices. Keep the full saved banner crop visible with a light image tint and a short bottom-edge fade into the copy panel. Desktop and Mobile previews reuse the homepage banner and animal cards, including the 4:3 photo framing. Expanding the preview retains pending branding changes and the selected mode. Preserve distinct styling for errors and other semantic states. Keep dark viewer surfaces subtly tinted and controls opaque and legible. Match the inline profile photo counter to the gallery arrows. Share the public and staff viewer control styling while retaining each viewer’s own labels.
- Keep long organization names readable on narrow screens. Let the organization name wrap while keeping sign-in and account controls in a dedicated column. Keep the account name on a single line. Move the role into the dropdown before switching to the compact Account label. On compact screens put the full name first in the dropdown. Center the active item in the mobile navigation strip and keep profile browsing controls on one row. Put the thumbnail strip in normal flow so it cannot overlap the inline gallery or leave reserved padding when there is a single photo.
- Use SVGs instead of font glyphs for icons, including default branding, photo placeholders and action controls. Keep decorative icons hidden from assistive technology and label icon-only controls. Explicitly inherit account menu text color. Use shared primary-color tints for photo tile surfaces, checked choices and selected rows. Do not tint image pixels or reuse brand colors for semantic states.
- Uploaded-photo thumbnails in contribution details, staff photo review and the animal editor open the shared viewer. Buttons, arrow keys and swipes browse the full authorized group across thumbnail pages and show the current position. Removed items keep their position with an Image no longer available placeholder. Load a single processed image record at a time. Original downloads remain staff-only.
- Animal search layouts switch in place with filters, sort, pagination and links preserved. Preserve scroll position when the results become shorter. Preserve normal links for browser history and JavaScript-disabled use.
- Preserve scroll and keyboard focus for in-place sorts, layout switches and staff review tabs. Clamp scroll to the new page end without adding blank space. Reinitialize review controls after replacing results. When paging or opening a different results section, land there rather than at the page header. Keep native links and GET forms usable without JavaScript.
- Keep the filter form’s retained sort and layout synchronized after in-place updates and browser Back/Forward. On narrow System information pages, put the refresh selector below its label so all option text fits.
- Clearing animal search filters keeps the selected layout. Share the neutral paw placeholder across cards, rows and profiles with no published photo. Keep a failed image distinct from no photo and fit failed row thumbnails within the normal thumbnail footprint.
- Keep the current mobile header and navigation behavior. On narrow phones, stack detail-card values beneath labels and keep summary quick facts (including long ages) within their aligned columns. Use matching horizontal insets for foster, kennel and restricted staff sections; keep contact details staff-only.
- Keep Animal Search as the default sign-in destination. Show Home in signed-in navigation and Back to home on public Animal Search, without adding another mobile navigation bar.
- Keep user creation and editing on dedicated administrator pages. Preserve list filters, sort and page on return. Keep volunteer account totals, adjustment and the My activities link together.
- Base split-form breakpoints on usable content width after the sidebar and any review reference panel. Keep controls inside their field boxes, preserve spacing when actions stack, and wrap long text and filenames instead of widening the page. Leave intentional table scrolling inside the table region.
- Keep the editor’s animal ID unbroken and beside the heading when space allows, with a visible gap above it when it wraps. Use the shared back-link spacing before page headings and content.
- Render the profile cover, thumbnails and photo count from the same ordered list of published photos. Keep missing-image placeholder rules shared without changing the dimensions of individual slots.
- Reuse keyboard-accessible filter suggestions across the review queue, animal name and breed search, Volunteer hours, and Manage users. Match each search's visibility and filters. Account suggestions are administrator-only; Volunteer hours suggestions are staff-only and limited to volunteers.
- In all staff photo review statuses, paginate groups by animal. Groups with more than three photos show a View all tile and open a paginated per-animal queue. Keep full filenames available in the photo viewer and maintain readable, aligned cards.
- On narrow phones, keep the organization form within the viewport and use the expanded preview on demand. Default that preview to Mobile when opening Organization settings on a phone.
- The installed PWA uses the website’s sign-in flow and access rules. Serve installation over HTTPS, with localhost available for browser tests. Cache only the generic offline retry screen. Keep records, media, authentication, writes and uploads on the normal network path.

## First-run setup

- Startup runs initialize_instance, not seed_demo. Installation is a singleton database row; the setup middleware gates the application until setup completes.
- The setup access code is derived from the deployment secret and a per-installation nonce. Never place a real setup code in source, documentation, URLs, fixtures or released artifacts.
- Demo mode explicitly creates the sample records. Production creates one Administrator, then requires the organization name, leaving all animal/contribution/activity tables empty. Demo credentials must be hidden in production.
- Setup uses an inert site title and no sidebar/login shortcut. The organization-name step exposes only Log out; allow unauthenticated login there solely for resuming as the first administrator.
- Serialize setup transitions using a transaction and a row lock. Keep initial setup closed after completion, retain partial progress on restart, and require the first administrator to authenticate for the organization step after account creation. Never reopen or reseed through ordinary restarts.

## Verification

Use the locked application dependencies. For code releases, run the complete Django suite on isolated SQLite and PostgreSQL test databases and run all repository JavaScript checks. Use the packaged Python version when available and record the actual interpreter version, database and browser used. Never point a test, migration check or smoke test at production data. Use the Compose and PowerShell commands in README.md and GIT_WORKFLOW.md as applicable.

```sh
DB_ENGINE=sqlite python manage.py test --noinput
DB_ENGINE=sqlite python manage.py makemigrations --check --dry-run
# Run with an isolated PostgreSQL server and test connection settings.
DB_ENGINE=postgres python manage.py test --noinput
for script in static/*.js; do node --check "$script" || exit 1; done
for script in tests/*.js; do node "$script" || exit 1; done
```

Use a real browser against the local app for UI or workflow changes. Check desktop, a narrow portrait viewport such as 320 CSS pixels, and widths on both sides of tablet and split-layout breakpoints. Verify the affected roles, input validation, status messages, keyboard and touch controls, layout and navigation through the normal entry points. Include long values and active conditional groups when checking for overflow. Emulation and physical-device tests are separate. Report which checks actually ran.

| Area changed | Regression checks |
| --- | --- |
| Suggestions and editing | Open a pending suggestion from the queue, read it alongside the form, cancel and fail validation, then save explicit staff edits. Confirm that only a successful save archives it and pending photos still need review. Exercise a concurrent review and a second editor tab. |
| Branding and locks | Use transparent artwork and a visibly different primary color. Check staged and saved previews, the header, banner, login and notices. Test crop save, immediate re-edit, removal after reload, and lock contention from a second tab. |
| Galleries and uploads | Check light and dark photos, navigation below the fullscreen image, thumbnail spacing, keyboard and touch navigation, and position counts. Verify unavailable slots, role boundaries, private originals, duplicates, retries, and cleanup when those paths change. |
| PWA | Check installability, launch and sign-in, generic offline fallback and recovery. Inspect service-worker storage for the fallback only. |
| Database and deployment | Confirm the migration check is clean. Exercise a fresh setup and an upgrade from an existing test build when touching schema, startup or deploy behavior. Verify persisted records, setup state and media, including permanent Deceased safeguards. |

For a documentation-only repackage, validate the changed document and inspect the archive. Confirm the expected file is the only changed archive member when the user asks for a single-file change. Check the embedded VERSION and ZIP integrity. Reuse previously reported application test results with clear attribution to the unchanged code. Rerun application suites when the code changed or the user requests them.

## Staging and releases

- If the user requests staging or discussion before packaging, finish and verify the staged code, but do not regenerate the release ZIP or overview PDF until that discussion is complete and the user authorizes packaging.
- VERSION is the single runtime/PDF build identifier. For a new build, use the user’s local release date in YYYY.MM.DD.N form and increment N for that day. Update the example version literals in GIT_WORKFLOW.md. If the user requests a same-build repackage, keep VERSION and any unaffected companion file intact.
- Update README.md and the narrative in tools/build_overview.py to describe the final implementation and its limitations. Keep Linux/macOS and Windows Git instructions and task-specific dependency lists.
- Package the source under exactly one top-level tail-trails/ folder, including this file, the PDF generator, its fonts/licenses, the initial schema and both HTTPS reverse-proxy examples. Exclude .env, real database/upload contents, virtual environments, caches, collected static files and test output. Keep only .gitkeep in data/, uploads/ and postgres-data/.

## Overview PDF for each requested version

The generator reads VERSION, Dockerfile and requirements.lock. ReportLab is an optional documentation dependency, not an application runtime dependency.

```sh
python -m pip install reportlab
python tools/build_overview.py --output Tail_Trails_Architecture_Overview.pdf --verified-tests N
```

Pass --verified-tests only for a count verified against the actual application code. Reuse the existing PDF for a same-build repackage if its contents still apply. The requested typography is embedded Liberation Sans regular/bold for body/headings and DejaVu Sans Mono for code and the source tree. Fonts and licenses are in tools/fonts/. Preserve tree branch glyphs and actual monospace alignment. Background callouts/code panels must use layout-aware padded containers so they cannot overlap preceding text. Keep headings and content together and prevent orphaned blocks.

Render every PDF page, inspect the rendered output, and verify page count, build identifier, tree glyphs and embedded fonts before delivery. Fix clipping, overlap, missing glyphs and accidental blank/orphan pages. Update the reusable generator, not only the emitted PDF. Deliver the release ZIP and requested overview PDF, preserving existing file identities when updating shared artifacts.
