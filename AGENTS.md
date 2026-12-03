# Working on Tail Trails Prototype

## Project and scope

Tail Trails is a Django 5.2 / Python 3.14 application with PostgreSQL, server-rendered templates and vanilla JavaScript. Read README.md, CONTRIBUTING.md and GIT_WORKFLOW.md before editing. User instructions take precedence over this file. Installations start with an empty database. Upgrades are supported beginning with the 2026.12.02.13 release.

## Implementing changes

- Trace affected forms, views, templates, JavaScript, models and tests together. Enforce permissions and validation in Python; browser behavior supplements them.
- Employees and Administrators maintain animal records and see read-only per-animal history. Do not introduce a global admin activity log.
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
- Compare exact original bytes within each upload and against that animal’s bank. Check volunteer uploads against the contributor’s own active photos. Run checksum preflight in the picker. Volunteer preflight may only match published bank images and their own active contributions. Keep the full server-side check against received bytes. Skip writes for duplicate-only unchanged forms. Recheck before crop finalization and bank approval. Physical files remain independent when an upload is allowed. Text suggestions are Accepted/Rejected separately from per-photo approval. Never apply suggestion fields to animal records automatically. Photo approval adds only to the unpublished bank. Lock the animal and recheck capacity on all bank mutations. Keep cross-user and cross-workflow deletion/re-upload coverage.
- Existing animal and organization editors require a per-tab lease held by the account and login session. Serialize acquisition, renewal, release and protected writes on the target row. Check the saved revision before enabling a waiting editor. Keep validation errors editable, preserve the stale form for copying after lock loss and release after successful saves. Django admin is read-only for protected records. Volunteer suggestions and review queues do not acquire editor leases.
- The PWA service worker caches only its generic offline fallback. Keep records, media, authentication, writes and uploads on the normal network path.
- Keep uploaded originals private. Rasterize supported static SVG logos; never serve uploaded SVG markup directly or permit external resource fetching.

## First-run setup

- Startup runs initialize_instance, not seed_demo. Installation is a singleton database row; the setup middleware gates the application until setup completes.
- The setup access code is derived from the deployment secret and a per-installation nonce. Never place a real setup code in source, documentation, URLs, fixtures or released artifacts.
- Demo mode explicitly creates the sample records. Production creates one Administrator, then requires the organization name, leaving all animal/contribution/activity tables empty. Demo credentials must be hidden in production.
- Setup uses an inert site title and no sidebar/login shortcut. The organization-name step exposes only Log out; allow unauthenticated login there solely for resuming as the first administrator.
- Serialize setup transitions using a transaction and a row lock. Keep initial setup closed after completion, retain partial progress on restart, and require the first administrator to authenticate for the organization step after account creation. Never reopen or reseed through ordinary restarts.

## Verification

Run checks appropriate to the change in an environment with the locked application dependencies:

```sh
DB_ENGINE=sqlite python manage.py test
DB_ENGINE=sqlite python manage.py makemigrations --check --dry-run
node --check static/app.js
node tests/test_upload_transport.js
node tests/test_unsigned_inputs.js
node tests/test_branding_ui.js
node tests/test_photo_viewer.js
node tests/test_public_gallery.js
node tests/test_common_controls.js
node tests/test_submission_picker.js
node tests/test_measurement_controls.js
```

DB_ENGINE=sqlite selects an isolated local test database; it is optional when merely importing/committing packaged source. Node checks use built-in modules. Test role boundaries, validation failures and retries, filtering/pagination/context preservation, retained photo references, and permanent-status rules when touched. Docker/PostgreSQL and browser smoke tests are separate; state which were actually run. Never claim unrun checks passed.

## Staging and releases

- If the user requests staging or discussion before packaging, finish and verify the staged code, but do not regenerate the release ZIP or overview PDF until that discussion is complete and the user authorizes packaging.
- VERSION is the single runtime/PDF build identifier. At release, use the user's local release date in YYYY.MM.DD.N form and increment N for each package that day, including documentation-only packages. Update example version literals in GIT_WORKFLOW.md consistently.
- Update README.md and the narrative in tools/build_overview.py to describe the final implementation and its limitations. Keep Linux/macOS and Windows Git instructions and task-specific dependency lists.
- Package the source under exactly one top-level tail-trails/ folder, including this file, the PDF generator, its fonts/licenses, the initial schema and both HTTPS reverse-proxy examples. Exclude .env, real database/upload contents, virtual environments, caches, collected static files and test output. Keep only .gitkeep in data/, uploads/ and postgres-data/.

## Overview PDF for each requested version

The generator reads VERSION, Dockerfile and requirements.lock. ReportLab is an optional documentation dependency, not an application runtime dependency.

```sh
python -m pip install reportlab
python tools/build_overview.py --output Tail_Trails_Architecture_Overview.pdf --verified-tests N
```

Use --verified-tests only for a test count actually verified for the implementation; otherwise omit it. The requested typography is embedded Liberation Sans regular/bold for body/headings and DejaVu Sans Mono for code and the source tree. Fonts and licenses are in tools/fonts/. Preserve tree branch glyphs and actual monospace alignment. Background callouts/code panels must use layout-aware padded containers so they cannot overlap preceding text. Keep headings and content together and prevent orphaned blocks.

Render every PDF page, inspect the rendered output, and verify page count, build identifier, tree glyphs and embedded fonts before delivery. Fix clipping, overlap, missing glyphs and accidental blank/orphan pages. Update the reusable generator, not only the emitted PDF. Deliver the release ZIP and requested overview PDF, preserving existing file identities when updating shared artifacts.

Uploaded-photo thumbnails in contribution details, staff photo review and the animal editor open an accessible shared viewer. Previous/Next, arrow keys and touch swipes browse the full authorized group across thumbnail pages, with a current/total index. Removed contribution photos retain their place with an Image no longer available placeholder; missing image requests receive the same treatment. Only one processed image record is requested at a time; original downloads retain their staff-only authorization.
