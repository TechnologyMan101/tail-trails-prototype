# Tail Trails prototype

Tail Trails is a role-based animal profile platform for shelters and rescues, built with Python 3.14, Django 5.2 LTS, PostgreSQL and Uvicorn/ASGI. The frontend uses Django templates, CSS and vanilla JavaScript.

Database tables and permanent deceased-status safeguards are created by the initial Django schema in `shelter/migrations/0001_initial.py`.

## Release scope

Shaded editor headings, including Litter information, use the standard text color.

The homepage and Organization preview share a daily featured-animal rotation. Cards and search rows load their published cover photos together. Account status confirmations set the requested status, so submitting again leaves that status in place.

Account settings places the volunteer hours summary above the form, spaces the role badge beside the title, and keeps Show and Hide password buttons the same size. Animal cards omit empty tags, and malformed photo selections are rejected before saving. Staff can accept a suggestion even when duplicate uploads are skipped. Organization previews keep their selected layout and scale uniformly on resize. Crop stages stay within their containers when rotating, and staff-only profile tables visually separate the heading, labels, and values.

System information shows the last update time with seconds. Editors release their lock before following same-tab links, including the header and sidebar.

Page-heading buttons such as Add new user keep their labels on one line and move below the heading when needed. The header login button keeps its text color on hover. Live System information updates preserve scroll by updating the existing cards instead of replacing them.

System information cards and their inner columns stack based on the space available after the sidebar. The last readable snapshot stays visible during interrupted live updates. Buttons and button-styled links use explicit text colors so WebKit does not substitute system blue on neutral controls.

The Weight and Height subboxes use the same neutral surface as restricted editor panels. Only restricted fields have an accent edge and Staff only label. The measurement layout responds to the usable editor width, including when a suggestion reference panel is open.

System information and photo upload bars share a 12 px track with a subtle outline and a steady theme-colored fill. They retain native rendering in forced-colors mode. Photo-upload errors use the full editor width. Discarding a temporary upload clears its notice and photo errors without clearing other form entries.

Native date inputs stay within their field boxes, and grouped and standalone checkboxes use consistent sizing and focus. Restricted information uses neutral backgrounds, dark text, and an accent edge. Public animal profiles omit the redundant Available badge. Feedback uses plain sentences for success, progress, empty results, and recovery.

Public and signed-in Animal Search use the same subtitle. Homepage cards, the homepage branding preview, and public search cards omit redundant status badges; signed-in search keeps them. The sign-in welcome panel identifies staff and volunteer accounts without listing internal workflows.

Signed-in volunteers and staff use the same Animal Search filters, including Status and **Include archived records**. That checkbox follows Clear until the filter panel is too narrow, then moves above Search and Clear. Volunteers can read archived profiles and their published photos, but cannot submit updates to archived records or access staff-only details. The result count and Cards/Table or List buttons don’t break across lines; the sort form moves to the next row when needed. Labeled icon buttons use consistent icon-to-text spacing.

User management uses dedicated pages and preserves filters, sorting and pagination after edits and account status changes. The Animal Search table and its Sort by dropdown share the same Name, Animal ID and Age sorts. Volunteer Hours and Manage Users tables show the active sort direction. Each animal or organization crop preview shows its own loading indicator; the photo discard note wraps only when the available width requires it.

New volunteer activity entries accept 0–24 hours, inclusive. The limit appears as field help beneath Hours. Saving an activity keeps the selected volunteer and list filters and returns to the volunteer’s record. Administrator Total Hours adjustments remain separate. Original-image download links use the same icon spacing in branding, the animal editor and photo review.

## Install with Docker Compose

**Fresh install only.** Extract the release into a new directory and use empty `postgres-data/`, `uploads/`, and `data/` folders. Do not point this build at a previous installation’s database or uploads. Keep any previous deployment and its backups separate. Then run:

```bash
cd /path/to/tail-trails
cp .env.example .env
# Set unique SECRET_KEY and POSTGRES_PASSWORD values in .env.
# Configure hostname/proxy settings for your deployment.
docker compose up --build -d
docker compose ps
docker compose logs --tail=100 app
curl http://127.0.0.1:8000/healthz
```

The default `TAILTRAILS_PORT` is 8000. The health response reports the build number from `VERSION`. Startup applies any pending Django migrations, removes expired pending uploads, prepares one-time setup and starts Uvicorn. Restarting keeps the selected mode, setup progress, records and uploads. Startup never adds demo data automatically.

Windows PowerShell commands for repository setup, ZIP extraction, release tags and deployment are provided alongside Linux/macOS shell commands in `GIT_WORKFLOW.md`.

All persistence uses bind-mounted folders next to `docker-compose.yml`; there are no named Docker volumes:

| Host folder | Purpose |
| --- | --- |
| `postgres-data/pgdata/` | PostgreSQL cluster; a child directory avoids initialization errors from mount-root metadata |
| `uploads/` | Private source images, pending uploads and generated web assets |
| `data/` | Optional SQLite database for local development |

On Linux, set `TAILTRAILS_UID` and `TAILTRAILS_GID` to match the local folder owner when it differs from `1000:1000`.

## Stopping the services

On a full `docker compose stop` or `docker compose down`, the cleanup worker stops first and runs one final sweep of expired animal, branding and transfer uploads while PostgreSQL is still running. Saved uploads and unexpired drafts are not purged. Uvicorn receives the stop signal directly after startup and has up to 60 seconds to drain requests. Compose allows up to 90 seconds per service, including PostgreSQL, before forcing termination. The final sweep requires an orderly stop; it cannot run after a forced kill or power loss. To inspect shutdown logs, use `docker compose stop` before removing containers.

## Install on a phone

Once setup is complete, open the shelter’s HTTPS site in a supported browser:

- **iPhone (Safari):** Open the Share menu, select **Add to Home Screen**, turn on **Open as Web App** if shown, then tap **Add**.
- **Android (Chrome):** Open the browser menu and choose **Install app**, or **Install and create shortcut → Install** if that is how your Chrome version labels it.

Open Tail Trails from the home screen and sign in there when prompted. The app uses the same access rules and upload workflow as the website. Animal records, edits and uploads require a connection. If a page cannot load, the app shows a retry screen. The service worker only caches that generic screen and does not queue writes.

## First-run setup

Open the instance in your browser. Until setup is complete, application pages lead to `/setup`. Setup has no clickable site title, login shortcut or application sidebar. During the organization-name step, the authenticated menu offers only Log out. If signed out after creating the first administrator, the login page remains available to resume setup. Retrieve the setup access code from the app startup logs:

```bash
docker compose logs app
```

Enter the code, then select an instance type:

- **Demo instance:** creates the existing sample organization, animals, employee/administrator/volunteer accounts, photos, a submission and volunteer hours. Sign in using the demo accounts below.
- **New production instance:** first create an Administrator account with name, email, a ten-digit phone number, password and confirmation. Next, enter the required organization name. The instance then opens with that single account and organization, with no animals, uploads, volunteer accounts, submissions or activity hours. Configure other branding later through Organization settings.

The setup code is deployment-specific and remains usable only while setup is incomplete. It is printed again on restarts while setup is pending. To display it manually, run `docker compose exec app python manage.py initialize_instance`. If the browser session ends before administrator creation, re-enter the code to resume. After administrator creation, sign in as that administrator to finish the organization step. Passwords are hashed and are never stored in setup session data.

The selected production path cannot be switched to demo midway through setup. Once either path finishes, setup closes; restarts and repeated requests do not reseed or reopen it. Setup transitions use a shared database row and transactions to prevent duplicate initialization across workers. `python manage.py seed_demo` is an explicit operator command for an empty demo instance, not an application startup step; it cannot seed a production-selected instance.

## Demo accounts (Demo mode only)

All demo accounts use password `Trail123!`:

| Role | Email |
| --- | --- |
| Administrator | `admin@tailtrails.test` |
| Employee | `employee@tailtrails.test` |
| Volunteer | `volunteer@tailtrails.test` |

Demo animals use current choices, metric values and complete required medical fields. Their remote example photos have no retained local originals. Secure or replace demonstration accounts before real use. A Django backend superuser can be created separately with `docker compose exec app python manage.py createsuperuser`.

## Roles and animal records

Public visitors can search available, non-archived profiles and browse galleries. Volunteers submit observations and candidate photos for staff review and see their own contributions without review status, reviewer identities or internal rejection reasons. Employees and Administrators maintain official records and volunteer activities. Administrators additionally manage users, branding, total-hour adjustments and system information.

Switching between Cards and List or Table keeps the current filters, sort and result page. The results update in place and preserve the scroll position. Browser Back and Forward restore the selected layout.

Animal forms enforce these rules in both the browser and server:

| Field/selection | Behavior |
| --- | --- |
| Stray intake | Show and require Intake location |
| Owner Surrender intake | Show Previous owner |
| Kennel | Require Kennel location and Kennel ID |
| Foster Home | Show a Foster Contact table; require foster phone and email; foster name is optional |
| Has Microchip | Require the ID when checked; otherwise gray/disable only the ID area |
| Nursing | Show a Litter Information table; require litter size; estimated DOB and estimated weaning date are optional |
| Dog or Cat | Show optional Yes/No/Unknown leash skills |
| Fleas | Required Positive/Negative/Unknown selection; initially blank |
| Heartworm | Required Positive/Negative/Unknown selection; initially blank |
| Vaccination status | Required Up to Date/In Progress/Unvaccinated/Unknown selection; initially blank |

Intake types are Stray, Owner Surrender, Animal Control, Transfer, Seizure and Other. Spay/neuter choices are Spayed/Neutered, Not Spayed/Neutered, Nursing and Unknown. House trained offers Yes/No/Unknown or blank. Breed and coat pattern support multiple suggestion chips and custom values, with counts and an explicit no-match state. Color checkboxes are Black, White, Blue/Gray, Red/Orange, Tan, Cream, Brown and Silver. Coat length is Hairless/Short/Medium/Long or blank.

Age uses whole Weeks, or Months/Years with one decimal place. The unit selector is grouped beside the age input; switching to Weeks immediately changes the browser rule and clears a fractional value with an explanation. Weight and height share one Measurements section with two sub-boxes, a single unit selector and live editing conversions. Breed, coat colors and coat pattern use full-width rows to avoid mismatched field heights. Unsigned text controls reject negative typing/pastes without scroll-wheel increments; server validation also rejects negative submissions. Age, measurements and entered Total Hours permit zero. Nursing litter size must be at least 1; each activity accepts 0 to 24 hours, inclusive. The stored manual hour adjustment remains signed to support downward total corrections.

## Animal measurement units

`DEFAULT_MEASUREMENT_UNITS=imperial` sets the server default; `metric` is also accepted. The application and Compose default to imperial. Browser unit preferences override the default and apply to editing and viewing, including public/volunteer profiles. One Measurements selector controls both editing sub-boxes. Profile units update displayed values and preference in place, without an Apply button or page navigation. Scroll position, URL/search context and animal-browsing links are preserved.

- Metric entry: kilograms to three decimals (grams) and centimeters to one decimal (millimeters).
- Imperial entry: whole pounds plus ounces to one decimal (0–15.9), and inches to one decimal. Blank means not provided; zero is a recorded value.
- Storage is always kg/cm at the metric precision above, with half-up rounding when converting an edited imperial entry. Only the metric measurements are stored.
- Switching units alone keeps the authoritative entered values unchanged, including on save. Derived fields are previews and do not replace the source until edited. Browser conversion arithmetic matches server rounding; repeated switching does not introduce drift.
- All profile views display imperial ounces/inches to one decimal, kilograms to at most three decimals and centimeters to at most one. Recorded-value and conversion notes appear only in the editor.
- Unit preferences use a non-sensitive browser cookie. JavaScript enables interactive input conversion and in-place viewing changes. Explicit viewing links remain available without JavaScript. No units are applied to unrelated system/storage information.

## Deceased status and archive

Employees and Administrators select **Deceased** in the normal status dropdown. Saving requires a reason, an acknowledgement checkbox and the signed-in user's current password. The reason, actor and time are retained on the animal. Model checks and PostgreSQL/SQLite triggers prevent reversing that confirmation, while other details remain editable. Django's backend does not offer a bypass for confirming or reversing this status.

**Archive this record** is reversible and separate from status. Archived animals disappear from normal searches, homepage features and public pages. Signed-in users can tick **Include archived records** and open the profile. Only staff can restore it. Volunteers cannot start contributions to archived records; their existing submission outcomes remain accessible.

Animal records cannot be permanently deleted through Tail Trails or Django admin. Use **Archive this record** to remove an animal from normal listings without deleting its record.

## Editing locks

Opening an existing animal editor or Organization settings claims an editing lock for that tab. A second tab cannot edit the same record, even under the same account. It can retry after the first tab finishes. If the record changed, reload to open the saved version. Different animal editors and Organization settings have independent locks.

The browser renews the lock every 30 seconds. It expires after two minutes without renewal. Successful saves and same-tab navigation release it. Opening links in a new tab or downloading an original keeps it. Closing a tab attempts to release it. Validation errors keep the lock. A tab that loses its lock can copy unsaved text before reloading, but cannot save it. Archive, restoration and deceased confirmation require the animal’s lock. The Django admin shows protected records read-only.

Profile browsing, volunteer submissions and review queues are unaffected. Staff photo cropping starts after the profile save releases its lock. Crop commits and photo approvals still validate the private photo bank within their own transactions. After saving organization settings, the page automatically requests a new editing lock.

## Animal photos: bank and publication

Each animal has a private bank of up to **20 images**, with **up to five** selected for its public profile. New staff uploads and approved volunteer photos start unpublished. In the animal editor, select Show on public profile and choose a published cover. Clearing publication hides a photo without deleting it. Delete image permanently removes the processed image and original; any remaining contribution metadata displays Image no longer available. Rejected candidate photos are also deleted. Files are deleted after transaction commit. The picker checks exact duplicates before uploading and reports how many photos will be skipped. It compares SHA-256 checksums within the selection and in the animal’s bank. Volunteer preflight checks published bank photos and their own contributions. The server verifies received bytes and checks the full bank at save, including unpublished photos. Volunteers are also checked against their own pending and retained approved photos for the animal. Duplicate-only updates do not save an unchanged profile or submit an empty contribution. Approvals refuse duplicate originals in the bank or selection.

Upload up to 20 JPG, PNG, HEIC or HEIF photos at a time, at most 25 MiB each. The multipart request limit defaults to **520 MiB**, including overhead; keep MAX_REQUEST_SIZE_MB and reverse-proxy limits aligned. The app enforces the declared request size and streamed file-byte total. Large files stream to disk. Progress is aggregate across the selected files. At 20 bank images, selection is disabled. A request exceeding remaining bank capacity is rejected; capacity is checked again under an animal lock when crops are saved or photos approved.

Successful uploads open a crop session with a visible timeout, configurable via PHOTO_BATCH_TTL_MINUTES (30 by default). Crop one photo at a time using Previous/Next. Each photo keeps its own orientation and crop when you switch, and all selections are saved together. Move/resize the 3×3 selection with mouse, touch or keyboard and select portrait/landscape. Saved JPGs match configured dimensions with orientation respected. Originals keep their filenames for staff downloads. Staff can save crops and return directly to the photo bank to choose public photos, or continue to the profile. Staff profiles and publication choices are already saved before cropping; cancellation discards only the uploaded files. Volunteer cancellation returns written suggestions to the form without submitting them.

Expired animal and branding uploads are cleaned at startup, opportunistically, and by the cleanup service every PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES (60 default). Only published images are available in public profiles, cards, branding previews and direct public media requests. Private contributed previews are limited to their submitter and staff; originals are staff-only.

## Resumable image transfers

Animal and branding uploads use owner-bound, private transfer sessions. Temporary transfer filenames fit the initial PostgreSQL schema. Each request sends a chunk of at most `UPLOAD_CHUNK_SIZE_MB` (4 MiB by default, allowed 1–8). SHA-256 checksums and confirmed offsets make duplicate/retried chunks safe. The browser recovers the confirmed offset after a lost response, retries transient failures up to three times with backoff, and shows confirmed progress across the entire batch. Final image validation happens after all chunks arrive; normal photo/branding format and size rules still apply.

**Pause upload** keeps confirmed bytes and all form fields. Save again to resume. After reloading or signing back in with the same account and browser, return to the same form and reselect the same files in any order. The file picker shows the confirmed progress when it finds a match. Click Save to continue. Sessions expire after `PHOTO_BATCH_TTL_MINUTES` (30 by default), measured by the server. Expired or invalid sessions start afresh. Selecting invalid images does not bypass decoded-content checks. A failed final form validation preserves its ready batch and offers Discard only these uploaded images; correcting the form does not upload the files again.

Final form submissions consume the upload once. A short-lived receipt lets the same account retry the original form after a lost response and recover its crop or preview destination, even after a successful profile save releases the editing lock. Branding selection uses chunks for the preview; final crop saves still send tokens only. Failed multi-photo cropping rolls back generated records/files, retaining the uploaded sources for retry. Staff and volunteer crop forms show a status beside the save actions while the server processes the batch. File cleanup occurs after transaction commit and includes expired transfers through the normal startup/opportunistic/hourly cleanup service.

Keep the 520 MiB multipart/proxy limit for the non-JavaScript fallback. Chunking limits each normal transfer request to the smaller configured chunk size. The data filesystem needs space for temporary and processed copies during staging/cropping. Full Docker/PostgreSQL and browser smoke tests are separate from the automated server and Node interaction checks.

## Volunteer submissions and hours

Volunteer updates use labeled checkbox fieldsets with the same controls as animal forms. Temperament and Good With use optional known-value checkboxes in both the staff editor and volunteer form; empty official selections display as Unknown. Energy level is an optional Low/Medium/High dropdown, grouped with behavior fields in the editor and available in volunteer updates. At least one observation, choice, note or photo is required; blank fields add no suggestion. The accompanying animal summary card keeps its natural height. Staff filter the review queue by status and a searchable animal picker: names/IDs are searched on the server, with 20 matches per page in a bounded scrollable list. Keyboard selection, clearing and text-only filtering are supported.

Written suggestions and photos have independent staff queues. **Review and edit profile** opens the animal editor with the submitted text in a collapsible reference panel. Staff enter their own changes. **Save profile and accept suggestion** saves the profile and archives the written suggestion together. Canceling or a failed save leaves it pending. Reject suggestion files it separately with an optional staff-only reason. Photos are approved or rejected separately, in batches of up to 20. Approval adds unpublished images to the animal bank after locking and checking its 20-image capacity. Rejection deletes image bytes and retains a placeholder/history record. Reviewing text never approves photos, and reviewing photos never files the text. Both queues have searchable animal filters, status tabs and pagination; photos in every review tab are grouped by animal. Pending sections have a select-all checkbox for that animal’s photos on the current page. My contributions shows up to three clickable thumbnails per contribution and a tile to open the full set. Contribution history and staff review show only submitted fields and hide empty sections. Removed photos keep their placeholder, and staff review details stay private.

**Displayed Total Hours = recorded activity sum + manual adjustment.** Administrators replace Total Hours in **Manage users → Edit**; the adjustment becomes entered total minus recorded sum. Employees and Administrators can add activities, but existing entries cannot be edited or deleted through Tail Trails or Django admin. New activities preserve the adjustment. Volunteers can see their own total, adjustment and read-only log in **My activities**.

Changing Volunteer to Employee/Administrator preserves entries and adjustment but hides Volunteer Hours for that account. Restoring Volunteer reveals the preserved total. Total replacement is enabled only for Volunteer accounts.

Kennel, Foster Contact and Litter Information each appear in their own titled field table below the relevant selector, with matching read-only profile tables. Tables stack on narrow screens; inactive sections occupy no space. Foster contact details remain staff-only.

## Search, history and account controls

Animal search supports age range in years, size, coat color, spay/neuter status and the existing name/breed/species/sex filters. Signed-in users can filter holding location and status, include archived records, and use Cards or Table. Public visitors use Cards or List. The name and breed fields offer suggestions from profiles the current visitor can see. Suggestion panels can widen within the filter form, and narrow layouts move the full match-count badge below the title. Administrators get name and email suggestions in Manage users. Cards and compact rows share filters, sorting and pagination. Profile Back/Previous/Next actions preserve the same query and result position. Empty home sections, card/row results and branding previews display a full-width no-animals message. Filtered searches with no matches offer Clear filters while preserving the selected layout. Branding uses real eligible animals or an empty state, with no fictional sample animal.

Employees and Administrators can open View Animal History for a read-only timeline of profile and gallery changes, including approved contributions. Deceased confirmation details are restricted to staff. History shows ten expandable entries per page, with clear Field / Previous value / Saved value columns. A history that fits on one page shows the entry count without navigation buttons. Deleting a bank image or rejecting a candidate removes its bytes even when contribution metadata remains.

Volunteer hours supports name/ID search with keyboard-accessible suggestions, sortable columns, stable V- prefixed IDs and last activity dates. Activity types are General Support, Dog Walking, Kennel Cleaning and Event Support. User management supports name/email search, role/status filters and sortable columns. User lists, volunteer lists and activity logs show their matching entry counts and paginate at 20 entries per page. Activation changes require confirmation. Phone fields in setup, account settings, user management and foster contact are limited to 10 digits and format them as (555) 123-4567 while you type or paste. Password changes require a matching confirmation and at least a letter, a number and a symbol, in addition to Django's password checks. Password fields offer visibility toggles. Logout returns to sign-in.

## Organization branding

Branding uses synchronized color pickers/hex values and the shared fixed-image crop selector. Logo and favicon require square crops; banner uses its configured ratio. Non-square sources are uniformly scaled, never squished.

| Asset | Accepted formats | Output |
| --- | --- | --- |
| Logo | JPG/PNG | 512×512 PNG with transparency |
| Banner | JPG/PNG/HEIC/HEIF | 1920×640 progressive JPG by default |
| Favicon | JPG/PNG | 32×32 and 180×180 PNG variants |

Static SVG logos are accepted up to 512 KiB and rasterized before cropping. SVG support is limited to self-contained shapes, gradients and text: scripts, animation, embedded images, use references and external resources are rejected. Docker includes Cairo; native local application tests also require Cairo installed on the host. The live preview shows the branded header, homepage banner and featured animal cards with the same 4:3 photo framing as the homepage. Expand preview opens a larger view with Desktop and Mobile modes and retains unsaved branding edits. On narrow phones the preview opens on demand in Mobile mode. Cancel changes abandons the unsaved form and returns to animal search.

Each selected branding image uploads once, with progress, into a private temporary session. The server generates its crop preview without changing the source aspect ratio. Save sends the upload references and crop coordinates, not the image files again. The status beside the save button shows when the server is applying crops and saving settings. Opening the branding editor requires JavaScript to acquire the editing lock.

Selecting an image, removing a saved image or moving/resizing a crop starts the shared `PHOTO_BATCH_TTL_MINUTES` timer (30 minutes by default). Opening the page, resizing the window and name/color-only edits do not. Pending references are restricted to their administrator, asset type and unexpired session. Invalid forms retain pending files and crops for retry. Saving applies all settings/crops in one transaction, clears temporary uploads and reopens the settings editor. Each branding section lets Administrators download the saved original using its upload filename. Unset or missing originals show **Original unavailable**. Cancel changes and Discard image changes remove the session's pending files. Discard image changes restores the form with unsaved name/colors kept; Cancel changes abandons all unsaved settings. Saved branding is unchanged by either action; abandoned sessions become unusable at expiry and are removed at startup, opportunistically or by the same cleanup service as animal uploads (`PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES`, default 60). Unused selections from the same session are removed with it.

Browser-icon fallback is dedicated favicon, then logo, then a color-matched heart. Generated filenames change with branding content. The homepage displays the full saved banner crop with a light accent tint. The bottom edge fades into a text panel that uses the same readable theme color as the sign-in banner. Desktop and Mobile in Organization settings preview the same component and show pending banner crop changes before saving.

## Environment and reverse proxy

Set `TIME_ZONE=America/Los_Angeles` in the deployment’s `.env` for Pacific time. Compose passes the setting to the app and cleanup services and defaults to the same zone when the setting is omitted. Choosing a different zone changes the display of timestamps and the featured rotation cutoff. Stored instants and date-only values are preserved.

Featured animals advance by three positions each local day, counting calendar days from January 1, 1970. The roster contains available, unarchived animals in case-insensitive name order, with database ID breaking ties. It wraps at the end and shows all eligible animals in order if there are three or fewer.

See `.env.example` for the complete supported configuration. Important controls include:

| Variables | Purpose |
| --- | --- |
| `TAILTRAILS_PORT`, `TAILTRAILS_UID`, `TAILTRAILS_GID` | Host port and local folder ownership |
| `DEFAULT_MEASUREMENT_UNITS` | `imperial` (default) or `metric`; user input/view preference may override |
| `PHOTO_WEB_WIDTH`, `PHOTO_WEB_HEIGHT`, `PHOTO_WEB_QUALITY` | Animal web output |
| `MAX_PHOTO_SIZE_MB`, `MAX_REQUEST_SIZE_MB` | Per-file and complete request size |
| `UPLOAD_CHUNK_SIZE_MB` | Resumable transfer chunk size, 4 MiB default, 1–8 allowed |
| `PHOTO_BATCH_TTL_MINUTES`, `PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES` | Crop lifetime and expired-file cleanup |
| `BRANDING_LOGO_SIZE`, `BRANDING_BANNER_WIDTH`, `BRANDING_BANNER_HEIGHT` | Branding output dimensions |
| `BRANDING_WEB_QUALITY`, `BRANDING_MAX_SIZE_MB` | Branding JPG quality and upload size |

Compose exposes only `127.0.0.1:${TAILTRAILS_PORT}:8000` and `[::1]:${TAILTRAILS_PORT}:8000`. PostgreSQL is not published. Apache and Nginx examples host the root of a dedicated HTTPS subdomain, redirect HTTP to HTTPS and set HSTS at the proxy. Replace the example hostname/certificate paths. Set `TRUSTED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `COOKIE_SECURE=true` for HTTPS deployment. The proxy must preserve host and `X-Forwarded-Proto`, allow the 520 MiB request default, disable SSE buffering and permit the configured long upstream timeout.

A same-host proxy uses the loopback port. A containerized proxy should share the Compose network and use `http://app:8000`. Django leaves HTTPS redirect/HSTS disabled by default to avoid duplicating proxy policy. Optional custom URL-prefix support remains available for deployments that need it.

## Administrator system information

The read-only page reports build/runtime versions, timezone, database health/latency/schema, upload folder capacity, image settings, CPU model/count/load, uptime, process memory, RAM and swap. Capacity uses IEC units such as GiB and TiB. Values are container-visible and may reflect host-kernel or cgroup limits.

Authenticated Server-Sent Events replace snapshot cards without a full reload. The refresh menu offers 1/2/5 seconds, default 5, retained in the URL. It pauses in hidden tabs, reconnects after interruption and has a static fallback without JavaScript. Secrets and uploaded contents are excluded.

## Development and collaboration

See `CONTRIBUTING.md` for project structure and contribution checks, and `GIT_WORKFLOW.md` for ZIP imports, branches, tags and deployment. `VERSION` is the single application build number used by health/UI/cache keys and the PDF generator.

For a new local development database:

```bash
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.lock
DB_ENGINE=sqlite python manage.py migrate --noinput
DB_ENGINE=sqlite python manage.py initialize_instance
DB_ENGINE=sqlite python manage.py runserver
```

Checks:

```bash
DB_ENGINE=sqlite python manage.py test
DB_ENGINE=sqlite python manage.py makemigrations --check --dry-run
node tests/test_branding_ui.js
node tests/test_common_controls.js
node tests/test_submission_picker.js
node tests/test_measurement_controls.js
node tests/test_unsigned_inputs.js  # Optional; requires Node.js
```

`requirements.in` defines compatible dependency series; `requirements.lock` pins exact versions/hashes. Refresh compatible patches deliberately, review and rerun tests before a release. The Docker Python base is also pinned for reproducibility. `tools/build_overview.py` optionally builds the overview using ReportLab, which is not an application dependency:

```bash
python -m pip install reportlab
python tools/build_overview.py --output /path/to/Tail_Trails_Architecture_Overview.pdf
```

Review its narrative for each release and pass `--verified-tests N` only after actually running that release's tests.

For real shelter deployment, add automated PostgreSQL/upload backups, malware scanning, rate limiting, monitoring, account recovery and shared object storage if multiple application hosts are introduced.

The animal editor marks private fields with an accent panel and a Staff only label, matching profile visibility for microchip ID, previous-owner details, stray intake location, kennel/foster details, general notes and deceased confirmation details.

The inline profile photo counter and gallery arrows share the same dark theme tint. The published profile viewer shows a photo count and supports horizontal swipes and arrow keys. Uploaded-photo thumbnails in contribution details, staff photo review and the animal editor open an accessible shared viewer. Previous/Next, arrow keys and touch swipes browse the full authorized group across thumbnail pages, with a current/total index. Photo review groups are paginated by animal in all statuses. Groups with more than three photos show a View all tile linking to the animal’s paginated queue for that status. Filenames have up to two lines on the card and appear in full in the viewer. Short rejection reasons are visible in the tile, and longer notes can be expanded in place. Removed contribution photos retain their place with an Image no longer available placeholder; missing image requests receive the same treatment. Only one processed image record is requested at a time; original downloads retain their staff-only authorization.
