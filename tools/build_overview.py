"""Optional PDF builder: python -m pip install reportlab; python tools/build_overview.py.
The running application does not require ReportLab. VERSION is the release source.
"""

import argparse
import re
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    Preformatted,
)

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text().strip()
lock = (ROOT / "requirements.lock").read_text()
DJANGO = re.search(r"^django==([^\s]+)", lock, re.M).group(1)
PYTHON = re.search(r"FROM python:([^\s-]+)", (ROOT / "Dockerfile").read_text()).group(1)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--output", type=Path, default=ROOT / "docs/Tail_Trails_Architecture_Overview.pdf"
)
parser.add_argument(
    "--verified-tests",
    type=int,
    help="Number of tests actually passed for this release.",
)
args = parser.parse_args()
args.output.parent.mkdir(parents=True, exist_ok=True)
GREEN = colors.HexColor("#245C4A")
DARK = colors.HexColor("#173D32")
INK = colors.HexColor("#183129")
MUTED = colors.HexColor("#60756D")
PALE = colors.HexColor("#EDF4F0")
LINE = colors.HexColor("#D7E2DD")
base = getSampleStyleSheet()
styles = {
    "title": ParagraphStyle(
        "title",
        parent=base["Title"],
        fontName="Helvetica-Bold",
        fontSize=31,
        leading=37,
        textColor=colors.white,
        spaceAfter=18,
    ),
    "sub": ParagraphStyle(
        "sub",
        parent=base["BodyText"],
        fontSize=12,
        leading=18,
        textColor=colors.HexColor("#DFEDE5"),
    ),
    "h1": ParagraphStyle(
        "h1",
        parent=base["Heading1"],
        fontSize=21,
        leading=25,
        textColor=DARK,
        spaceAfter=13,
    ),
    "h2": ParagraphStyle(
        "h2",
        parent=base["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=GREEN,
        spaceBefore=11,
        spaceAfter=6,
    ),
    "body": ParagraphStyle(
        "body",
        parent=base["BodyText"],
        fontSize=9,
        leading=13.5,
        textColor=INK,
        spaceAfter=7,
    ),
    "note": ParagraphStyle(
        "note",
        parent=base["BodyText"],
        fontSize=9,
        leading=13.5,
        textColor=DARK,
        spaceBefore=0,
        spaceAfter=0,
    ),
    "small": ParagraphStyle(
        "small",
        parent=base["BodyText"],
        fontSize=8,
        leading=11,
        textColor=MUTED,
        spaceAfter=6,
    ),
    "th": ParagraphStyle(
        "th",
        parent=base["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=colors.white,
    ),
    "td": ParagraphStyle(
        "td", parent=base["BodyText"], fontSize=8, leading=11, textColor=INK
    ),
    "code": ParagraphStyle(
        "code",
        parent=base["Code"],
        leftIndent=0,
        rightIndent=0,
        fontSize=7.7,
        leading=10.5,
        textColor=INK,
        spaceBefore=0,
        spaceAfter=0,
    ),
}
# Explicit embedded faces preserve headings, code alignment and tree glyphs.
font_root = ROOT / "tools/fonts"
for name, filename in [
    ("OverviewSans", "LiberationSans-Regular.ttf"),
    ("OverviewBold", "LiberationSans-Bold.ttf"),
    ("OverviewMono", "DejaVuSansMono.ttf"),
]:
    pdfmetrics.registerFont(TTFont(name, str(font_root / filename)))
pdfmetrics.registerFontFamily(
    "OverviewSans",
    normal="OverviewSans",
    bold="OverviewBold",
    italic="OverviewSans",
    boldItalic="OverviewBold",
)
for name, style in styles.items():
    style.fontName = {
        "title": "OverviewBold",
        "h1": "OverviewBold",
        "h2": "OverviewBold",
        "th": "OverviewBold",
        "code": "OverviewMono",
    }.get(name, "OverviewSans")
story = []


def p(text, style="body"):
    return Paragraph(text, styles[style])


def para(text, style="body"):
    if style == "note":
        story.append(panel(p(text, style)))
    else:
        story.append(p(text, style))


def panel(content):
    # Cell padding contributes to layout height; Paragraph borderPadding does not.
    box = Table([[content]], colWidths=[518], hAlign="LEFT")
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), PALE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    box.spaceBefore = 8
    box.spaceAfter = 12
    return box


def head(text):
    para(text, "h2")


def bullets(items):
    for item in items:
        para("&#8226; " + item)


def table(rows, widths):
    t = Table(
        [
            [p(str(c), "th" if i == 0 else "td") for c in row]
            for i, row in enumerate(rows)
        ],
        colWidths=[w * inch for w in widths],
        repeatRows=1,
        hAlign="LEFT",
    )
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), GREEN),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F7FAF8")],
                ),
                ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t)


def code(text):
    for line in text.splitlines():
        if pdfmetrics.stringWidth(line, "OverviewMono", styles["code"].fontSize) > 498:
            raise ValueError(f"Code line exceeds its panel width: {line}")
    story.append(panel(Preformatted(text, styles["code"])))


def page(title):
    story.append(PageBreak())
    para(title, "h1")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.line(47, 42, 565, 42)
    canvas.setFillColor(MUTED)
    canvas.setFont("OverviewSans", 7.5)
    canvas.drawString(47, 28, f"Tail Trails Prototype | Build {VERSION}")
    canvas.drawRightString(565, 28, f"{doc.page}")
    canvas.restoreState()


# 1
story.append(Spacer(1, 24))
cover = Table(
    [
        [p("TAIL TRAILS PROTOTYPE", "sub")],
        [p("Architecture and<br/>Structure Overview", "title")],
        [
            p(
                "Django, PostgreSQL, role-based animal records,<br/>and a configurable photo pipeline.",
                "sub",
            )
        ],
    ],
    colWidths=[7.1 * inch],
)
cover.setStyle(
    TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, -1), DARK),
            ("LEFTPADDING", (0, 0), (-1, -1), 26),
            ("RIGHTPADDING", (0, 0), (-1, -1), 26),
            ("TOPPADDING", (0, 0), (-1, -1), 20),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 16),
        ]
    )
)
story.append(cover)
story.append(Spacer(1, 23))
para(f"BUILD {VERSION}", "h2")
para(
    "Prepared for maintainers, reviewers and deployment owners. This document describes the packaged implementation and its current project scope."
)
head("Prototype capabilities")
bullets(
    [
        "One-time Demo/Production setup, structured animal intake and role-based access for staff and volunteers.",
        "Ordered photo galleries with interactive cropping, optimized JPGs and protected original-file downloads.",
        "Volunteer observations and photo candidates enter a staff review queue; photo approval rechecks private bank capacity.",
        "Volunteer activity management, administrator total-hour corrections, organization branding and read-only system information.",
        "Docker Compose deployment with folder-based persistence and Git workflows for Linux, macOS and Windows PowerShell.",
    ]
)
para(
    "The VERSION file supplies the build number to the application and this PDF generator. The optional generator is included under tools/ for future releases.",
    "small",
)

# 2
page("1. Architecture and technology")
para(
    "Tail Trails supports small and medium-sized shelters and rescues with animal intake, searchable adoption profiles, staff-controlled editing, volunteer proposals, hours management and organization branding."
)
para(
    "Browser HTTPS requests pass through Apache or Nginx to Django running under Uvicorn. PostgreSQL stores structured records. Local bind-mounted folders retain database files and uploaded originals/web images.",
    "note",
)
table(
    [
        ["Layer", "Technology", "Responsibility"],
        [
            "Language",
            f"Python {PYTHON}",
            "Application workflows, validation and image processing",
        ],
        [
            "Framework",
            f"Django {DJANGO} LTS",
            "Authentication, permissions, forms, templates, ORM and migrations",
        ],
        [
            "Database",
            "PostgreSQL 17",
            "Animals, users, photos, proposals, reviews and volunteer hours",
        ],
        [
            "Application server",
            "Uvicorn / ASGI",
            "HTTP handling and read-only Server-Sent Events",
        ],
        [
            "Frontend",
            "HTML, CSS, vanilla JavaScript",
            "Responsive forms, galleries, crops, uploads and live system snapshots",
        ],
        [
            "Images",
            "Pillow + pillow-heif",
            "JPG/PNG/HEIC decoding, orientation and optimized web variants",
        ],
        [
            "Deployment",
            "Docker Compose",
            "Application, PostgreSQL and pending-upload cleanup services",
        ],
    ],
    [1.15, 1.75, 4.2],
)
head("Request lifecycle")
bullets(
    [
        "The reverse proxy terminates HTTPS, enforces its redirect/HSTS policy, and forwards the original host and scheme.",
        "Until initialization completes, setup middleware gates application pages. Django then checks the session and role before exposing staff or administrator actions.",
        "Forms validate required fields, conditional values, number ranges, photos and confirmation passwords. Transactions and row locks protect gallery approval and permanent changes.",
        "Templates render HTML. WhiteNoise serves static CSS/JavaScript with build-based cache keys. Uploads use aggregate byte progress before image processing/cropping.",
    ]
)
head("Dependency policy")
para(
    "requirements.in defines compatible dependency series. requirements.lock pins exact direct/transitive versions and hashes. Docker installs the lock rather than silently resolving newer packages. Release preparation intentionally refreshes allowed patches, reviews the result and reruns verification. The Python base image is also pinned to an exact patch."
)

# 3
page("2. Source structure and authorization")
code("""tail-trails/
├── config/                  Settings, URLs, ASGI and WSGI
├── shelter/
│   ├── models.py            Domain entities and permanent-status rules
│   ├── forms.py             Validation and unsigned number inputs
│   ├── installation.py      One-time Demo/Production setup
│   ├── middleware.py        Setup access gate
│   ├── demo.py              Explicitly selected sample records
│   ├── history.py, edit_leases.py   Animal history and editor locks
│   ├── listing.py           Shared search scope and filters
│   ├── measurements.py      Unit conversions and viewer preferences
│   ├── svg.py               Restricted static-logo rasterization
│   ├── views.py             Roles, workflows, downloads and SSE
│   ├── photo_batches.py     Pending uploads, deadlines and finalization
│   ├── images.py            Animal originals and web-JPG generation
│   ├── gallery.py           Bank publication and explicit deletion
│   ├── transfers.py         Resumable chunks and consumption receipts
│   ├── branding_images.py   Branding previews, crops and variants
│   ├── branding_uploads.py  Private single-upload staging and cleanup
│   ├── diagnostics.py       Read-only system snapshots
│   ├── migrations/          Initial Django database schema
│   └── management/commands/ Demo seed and pending cleanup
├── templates/               Server-rendered pages
├── static/                  CSS, JavaScript and fallback favicon
├── tests/                   Django and JavaScript checks
├── tools/
│   ├── build_overview.py    Optional PDF generator
│   └── fonts/               Embedded PDF fonts and license
├── Dockerfile
├── docker-compose.yml
├── VERSION
├── AGENTS.md, README.md, GIT_WORKFLOW.md, CONTRIBUTING.md
├── requirements.in, requirements.lock
└── apache.example.conf, nginx.example.conf""")
table(
    [
        ["Role", "Capabilities"],
        [
            "Public",
            "Filter available, non-archived profiles; switch cards/rows and browse the same results between profiles.",
        ],
        [
            "Volunteer",
            "View accessible profiles, submit checkbox-based observations/photos, see own contributions without review details, and see own hours.",
        ],
        [
            "Employee",
            "Create/edit/archive profiles, confirm Deceased, manage official photos/download originals, review submissions, view read-only animal history, and manage volunteer activities.",
        ],
        [
            "Administrator",
            "Employee capabilities plus users, Total Hours replacement, branding, system information and password-confirmed animal deletion.",
        ],
    ],
    [1.25, 5.85],
)
para(
    "Django superusers bypass application role checks. Private original paths are blocked from public media serving; Employees and Administrators use protected original-file download endpoints. Staff contact details and restricted notes are not exposed on public profiles.",
    "small",
)
head("Primary entities")
para(
    "User/Organization/Animal hold core records. AnimalPhoto holds the bank and publication choices; Submission/SubmissionPhoto hold proposals. Upload sessions stage private media. Installation gates setup, AnimalChange records history, and VolunteerHour plus manual adjustment gives totals."
)

# 4
page("3. Animal records and validation")
para(
    "Employees and Administrators maintain animal records. Conditional controls and required values are enforced on the server as well as in the browser. Invalid saves retain entered values and display a linked error summary."
)
table(
    [
        ["Field / selection", "Rule"],
        [
            "Fleas / Heartworm",
            "Both are required and initially blank. Staff select Positive, Negative or Unknown.",
        ],
        [
            "Intake type",
            "Stray, Owner Surrender, Animal Control, Transfer, Seizure or Other. Stray requires intake location. Owner Surrender reveals previous owner.",
        ],
        [
            "Held at",
            "Separate conditional tables group Kennel location/ID and Foster name/phone/email. Foster phone/email are required; name is optional. Contact details remain staff-only.",
        ],
        [
            "Has Microchip",
            "Checkbox and ID share a panel. Only the ID area is gray/disabled when unchecked. A checked box requires an ID.",
        ],
        [
            "Spay/neuter",
            "Spayed/Neutered, Not Spayed/Neutered, Nursing, Unknown. Nursing opens a separate Litter Information table: litter size is required; estimated DOB and weaning date are optional.",
        ],
        [
            "Coat / breed",
            "Multiple breed/pattern suggestion chips with custom values, match counts and empty states. Eight coat-color checkboxes. Coat length: Hairless/Short/Medium/Long or blank.",
        ],
        [
            "Other medical / behavior",
            "Required vaccination: Up to Date/In Progress/Unvaccinated/Unknown. Required fleas and heartworm: Positive/Negative/Unknown. Optional behavior checkboxes and Low/Medium/High energy share a section; empty behavior choices display Unknown. House trained and Dog/Cat leash skills: Yes/No/Unknown or blank.",
        ],
    ],
    [1.35, 5.75],
)
head("Browsing and staff history")
para(
    "Search combines age range, size, coat color and spay/neuter filters with name, breed, species and sex. Signed-in users can filter holding location. Paginated cards and compact rows preserve the query, including Back/Previous/Next profile controls and result position. Empty home, card/row and branding views show a clear no-animals panel; unmatched searches offer Clear filters. Branding never inserts a fictional animal. Employees and Administrators can view a read-only animal timeline. Private editor panels are labeled Staff only to match profile access. Deceased confirmation details stay staff-only."
)
head("Editing locks")
para("Animal profiles and organization settings each allow one editing tab. PostgreSQL serializes claims and writes on the target row. Tabs renew every 30 seconds; a lock expires after two minutes without renewal. Saves and Cancel release the lock. A stale tab keeps its unsaved text for copying and cannot save. Volunteer suggestions and staff review remain available.")
head("Permanent status, archive and deletion")
bullets(
    [
        "Selecting Deceased reveals a required reason, acknowledgement and current-password field. Actor, time and reason stay on the animal. Model checks and database triggers prevent reversing the confirmation.",
        "Archive is separate and reversible. It hides records from normal search and public pages; staff can include archived records and restore them.",
        "Only Administrators see the distinct red Delete animal record action. A secondary page requires a checkbox and password. Deletion removes related submissions, pending batches and photo associations transactionally; unshared files are removed after commit.",
    ]
)

# 5
page("4. Age and measurement units")
para("The age value and unit selector share a compact panel. Breed, coat colors and coat pattern use full-width rows; Age and Sex form a compact pair. A single Measurements section contains weight and height sub-boxes with one shared unit selector and live conversion.")
table([
    ["Quantity", "Input rule", "Stored value"],
    ["Age", "Whole Weeks; Months/Years allow one decimal. Changing to Weeks clears a fractional entry with an explanation.", "Age plus its Weeks/Months/Years unit"],
    ["Metric weight", "Kilograms, up to 3 decimals", "kg, nearest 0.001 (1 g)"],
    ["Imperial weight", "Whole pounds plus 0-15.9 ounces, with oz to 1 decimal", "Converted kg, nearest 0.001"],
    ["Metric height", "Centimeters, up to 1 decimal", "cm, nearest 0.1 (1 mm)"],
    ["Imperial height", "Inches, up to 1 decimal", "Converted cm, nearest 0.1"],
], [1.25, 3.6, 2.25])
head("Defaults and viewer choice")
code("DEFAULT_MEASUREMENT_UNITS=imperial")
para("Set metric instead to change the server default. A non-sensitive browser preference can override it for input and profile viewing. The one editor selector controls both measurement sub-boxes. Profile units update values in place without an Apply button or page refresh, preserving scroll position, search context and animal-browsing links. Viewing never edits the animal. Other system/storage units are unaffected.")
head("Precision without repeated rounding")
bullets([
    "Unit switching keeps the authoritative entered values. Derived inputs are previews until edited; switching back or saving unrelated changes does not rewrite the original measurement.",
    "An edited imperial value converts once to metric storage precision with half-up rounding. Browser rational arithmetic matches server Decimal arithmetic: 2.5 in becomes 6.35 cm, stored as 6.4 cm.",
    "All viewing values respect unit digit limits: oz/in to one decimal, kg up to three and cm up to one. Stored-value/conversion notes appear only in the editor.",
    "Only metric measurements are stored. Blank means not provided; zero is a valid recorded value.",
])
head("Validation and installation scope")
para("Server forms and model validation reject fractional Weeks. Unsigned text controls reject negative typing/pastes and wheel increments. Age, measurements and entered Total Hours permit zero; nursing litter size must be at least 1 and an activity at least 0.01 hours. Interactive input conversion requires JavaScript.")
para("On a fresh install, the initial schema creates the tables and permanent deceased-status triggers.", "note")

page("5. Animal photos and branding")
para(
    "Public cards and profiles use optimized assets. Original files remain available for authorized backend purposes with their original download filenames. Each animal bank allows 20 images, with up to five chosen for publication. Public galleries have a cover, thumbnails, and a numbered viewer with keyboard arrows and touch swipes."
)
table(
    [
        ["Control", "Default / behavior"],
        [
            "Animal photo formats",
            "JPG, PNG, HEIC and HEIF. Validate both extension and decoded content.",
        ],
        [
            "Per-file / request size",
            "25 MiB per photo; 520 MiB complete request to allow twenty files plus overhead. The reverse proxy must permit the same request size.",
        ],
        [
            "Web output",
            "Progressive JPG. Configured long/short edges default to 1600 x 1200 landscape or 1200 x 1600 portrait. EXIF orientation is applied first.",
        ],
        [
            "Cropping",
            "Upload must succeed first. Every uploaded photo gets a fixed-size image preview with an independent movable/resizable 3 x 3 crop rectangle. Ratio locks follow orientation. Mouse, touch, pen and keyboard are supported.",
        ],
        [
            "Pending lifetime",
            "PHOTO_BATCH_TTL_MINUTES defaults to 30 for transfers and crop sessions. Countdown is server-synchronized. Finalization is refused at expiry even before physical cleanup.",
        ],
        [
            "Cleanup",
            "Cancellation removes pending files. Staff keep the saved profile/gallery; volunteer written fields and selections return to the form without being submitted. Startup, opportunistic checks and a cleanup service remove expired batches. PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES defaults to 60.",
        ],
    ],
    [1.4, 5.7],
)
head("Upload progress and gallery management")
para(
    "Animal and branding uploads show overall confirmed progress and send checksummed 4 MiB chunks. Transient failures retry automatically. After pausing, reloading or signing back in, reselect the same files in the same browser and save to resume. Ready transfers survive form errors. Retrying the same successful form recovers its destination, even after the editing lock is released. Each photo keeps its own crop while paging. If a preview cannot load, reload to retry or cancel the batch. Staff can save crops and reopen the photo bank to choose public photos. Failed cropping keeps sources for retry. The large photo viewer supports arrows, swipes, a full-group index and placeholders for unavailable images."
)
head("Organization assets")
table(
    [
        ["Asset", "Input / crop", "Generated output"],
        [
            "Logo",
            "JPG/PNG/static SVG; square crop",
            "512 x 512 PNG, preserving transparency",
        ],
        [
            "Banner",
            "JPG/PNG/HEIC/HEIF; configured ratio",
            "1920 x 640 progressive JPG by default",
        ],
        ["Favicon", "JPG/PNG; square selection", "32 x 32 and 180 x 180 PNG variants"],
    ],
    [0.85, 2.65, 3.6],
)
para(
    "Branding uses the same fixed-image 3 x 3 selector without stretching non-square sources. Each selected image uploads once with progress into a private temporary session. Save sends its reference and crop coordinates, with processing status beside Save settings. Image selection, removal and deliberate crop changes start the configured timer. Page layout, resizing and name/color-only changes do not. The notice separates the countdown and a distinct discard button. The preview includes sample navigation/cards and a general Cancel action. Static SVG logos are rasterized without external resources (512 KiB limit). References are restricted by administrator, asset type and expiry. Image-only discard keeps unsaved name/colors; general Cancel discards all unsaved settings. Both discard and successful saves remove temporary files. Abandoned sessions use the animal-upload expiry and cleanup schedule. Atomic saves apply all settings and crops; validation failures retain drafts for retry. Settings reopen for editing after a save once a new lock is granted. Administrators can download retained originals, with an unavailable state for missing files. Favicon fallback is dedicated icon, then logo, then a color-matched heart.",
    "small",
)

# 6
page("6. Volunteer contributions and hours")
head("Submission and review")
para("Written suggestions and photo candidates are reviewed independently. Accepting a suggestion files it as reviewed without editing the animal. Staff make any desired record changes through the normal editor. Rejected suggestions are filed separately; review reasons remain staff-only.")
para("The Photos queue has separate Pending/Approved/Rejected tabs. All tabs group by animal. Pending groups offer select-all on the current page. Approval adds to a private bank of up to 20 images per animal; none become public automatically. The animal editor selects up to five public photos and a published cover. Approval and crop finalization lock and recheck bank capacity.")
para("Delete removes processed/original bytes even when contribution metadata remains; rejected candidate files are removed too. Remaining entries show Image no longer available. My contributions previews up to three photos with a tile to open the full set. Empty sections and omitted fields are hidden. Own-contribution media stays private. The picker uses SHA-256 to skip exact duplicates before upload. The server rechecks received bytes against saved originals. Volunteer lookups include published photos and their own contributions. Duplicate-only unchanged forms do not save.")
para("Animal history uses ten expandable entries per page and clear previous/saved value columns. Suggestions/contributions use ten entries, photo review twelve photos with expandable long rejection reasons, contribution details ten photos, and activity lists twenty entries per page. Search, users and volunteer lists retain filtering and pagination.", "small")
head("Accumulated Total Hours")
para("Displayed total = recorded activity sum + manual adjustment.", "note")
para(
    "Administrators replace Total Hours through Manage users. The entered total minus recorded activities becomes the adjustment; activity entries remain unchanged. Staff can add/edit activities or delete them after acknowledgement."
)
table(
    [
        ["Example action", "Activity sum", "Adjustment", "Total"],
        ["Recorded entries", "8 h", "0 h", "8 h"],
        ["Administrator enters 20", "8 h", "+12 h", "20 h"],
        ["An activity changes from 5 to 7", "10 h", "+12 h", "22 h"],
        ["That 7-hour entry is deleted", "3 h", "+12 h", "15 h"],
    ],
    [3.05, 1.15, 1.45, 1.45],
)
para(
    "Staff search volunteers by name/ID, sort, paginate and see last activity. Activity types are fixed. Inputs reject negative hours, but adjustments are signed: replacing 5 recorded hours with 2 stores -3. Later activities preserve the adjustment; totals are not silently clamped."
)
head("Account controls")
para(
    "User management supports name/email search, role/status filters, sortable columns and pagination. Activation requires confirmation. Account and foster phone fields cap and format 10 digits as (555) 123-4567; passwords require matching confirmation plus a letter, number and symbol. Password visibility controls are provided. Logout returns to sign-in."
)
head("Role changes preserve volunteer records")
para(
    "Changing Volunteer to Employee/Administrator hides their hours and removes them from the volunteer list without deleting activities or the adjustment. Restoring Volunteer reveals the preserved total. Total replacement is available only for Volunteers."
)

# 7
page("7. Docker deployment and configuration")
table(
    [
        ["Service", "Responsibility", "Persistence / exposure"],
        [
            "app",
            "Django/Uvicorn, database initialization, seed and health endpoint",
            "./uploads bind mount; loopback-only host port",
        ],
        [
            "cleanup",
            "Expired animal/branding draft cleanup loop",
            "Same ./uploads folder and database; no published port",
        ],
        [
            "db",
            "PostgreSQL 17 with health check",
            "./postgres-data bind mount; no published database port",
        ],
    ],
    [0.85, 3.05, 3.2],
)
code("""./uploads        -> /app/uploads
./postgres-data  -> /var/lib/postgresql/data
PGDATA           -> /var/lib/postgresql/data/pgdata

127.0.0.1:${TAILTRAILS_PORT:-8000}:8000
[::1]:${TAILTRAILS_PORT:-8000}:8000""")
para(
    "All persistent data stays in folders beside docker-compose.yml. There are no named Docker volumes. PGDATA uses a child directory so metadata files at the mount root do not prevent initialization. Host port and UID/GID are configured in .env."
)
head("Reverse proxy")
para(
    "apache.example.conf and nginx.example.conf show a dedicated HTTPS subdomain with HTTP redirection, certificate paths, HSTS and a loopback upstream. Set the real hostname/certificates and configure TRUSTED_HOSTS, CSRF_TRUSTED_ORIGINS and COOKIE_SECURE=true. The application trusts forwarded scheme/host information and leaves redirect/HSTS policy to the proxy. A containerized proxy uses app:8000 over the Compose network instead of host loopback."
)
head("Key environment controls")
table(
    [
        ["Variables", "Purpose"],
        [
            "PHOTO_WEB_WIDTH / HEIGHT / QUALITY",
            "Animal web-image dimensions and JPG quality",
        ],
        [
            "MAX_PHOTO_SIZE_MB / MAX_REQUEST_SIZE_MB",
            "Per-file and complete request limits",
        ],
        ["PHOTO_BATCH_TTL_MINUTES", "Animal/branding crop lifetime (30 minutes by default)"],
        [
            "PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES",
            "Animal/branding cleanup interval (60 minutes by default)",
        ],
        [
            "BRANDING_LOGO_SIZE / BRANDING_BANNER_WIDTH / HEIGHT",
            "Processed branding dimensions",
        ],
        [
            "BRANDING_WEB_QUALITY / BRANDING_MAX_SIZE_MB",
            "Branding JPG quality and per-file size limit",
        ],
    ],
    [3.5, 3.6],
)

# 8
page("8. Installation and first-run setup")
head("Installation and startup")
para(
    "Extract the tail-trails folder, configure .env and start the application with Docker Compose. PostgreSQL and uploaded assets persist in folders beside the Compose file.",
    "note",
)
head("Start and verify")
code("""cp .env.example .env
# Set unique secrets and deployment values first.
docker compose up --build -d
curl http://127.0.0.1:8000/healthz""")
bullets(
    [
        "Startup applies pending Django migrations, cleans up expired uploads and runs initialize_instance before starting Uvicorn. It does not automatically seed demo records.",
        "Existing deployments can upgrade by preserving their database, uploads and .env. This release has no new migrations. See README.md for the steps.",
        "The setup access code is printed in app startup logs while setup is incomplete. Ordinary restarts preserve the selected mode, progress, records and uploads.",
        "README.md documents deployment and configuration. GIT_WORKFLOW.md lists prerequisites by platform and task, with Linux/macOS shell and Windows PowerShell commands for repositories, ZIP imports, tags and deployment.",
    ]
)
head("Install on a phone")
para("After setup, open the HTTPS site in Safari or Chrome and install it from the browser menu. The standalone app uses the same access rules as the website. Its service worker caches only a generic retry screen. Opening records, editing and uploading require a connection.", "small")
head("Choose the instance type")
para(
    "Open the instance in a browser and enter its setup access code. Application pages remain gated until initialization is complete. Setup has no linked title, sidebar or login shortcut. Only Log out appears in the organization-step menu; signed-out administrators can log in to resume. Retrieve the code using:"
)
code("docker compose logs app")
bullets(
    [
        "Demo instance creates the existing sample organization, animals, three demo accounts, photos, a submission and hours. The login page displays the demo credentials only in this mode.",
        "New production instance first creates the Administrator account, then requires an organization name. It starts with one user and organization and no sample animals, uploads, submissions or hours. Other branding is configured later.",
        "If interrupted before account creation, re-enter the setup code. After account creation, sign in as the first administrator to finish the organization step. Passwords are hashed and are not stored in setup sessions.",
        "State transitions lock a shared database row. Setup closes permanently on completion; repeated requests and restarts cannot reseed or reopen it. Production selection also blocks explicit demo seeding.",
    ]
)
page("9. Operations and verification")
head("System information")
para(
    "An administrator-only read-only page reports build/Python/Django versions, timezone, database connectivity/latency/migration, upload path/free disk capacity, image limits, CPU name/logical count/load, uptime, process memory, RAM and swap. Memory/storage use IEC units such as GiB and TiB. Values are container-visible and may reflect cgroup limits or host-kernel values."
)
para(
    "Authenticated Server-Sent Events update cards without full page refresh. The refresh menu offers 1, 2 or 5 seconds, defaulting to 5; it retains the interval in the URL, pauses in hidden tabs and reconnects after interruptions. A static snapshot remains available without JavaScript."
)
head("Release checks and maintenance")
head("Release verification")
if args.verified_tests is not None:
    para(
        f"{args.verified_tests} Django tests passed on Python {PYTHON} with SQLite for this release. Coverage includes required medical selections, rejection of negative quantities, database installation, Demo/Production setup, restart behavior, permanent status, permissions, image processing, approval capacity, hours and deployment configuration."
    )
else:
    para(
        "Run the Django suite and optional JavaScript input checks before publishing a release. Do not infer test completion from generating this document."
    )
para(
    "JavaScript interaction checks exercise crop readiness, silent layout, timer activation, save navigation, upload progress and retries, plus unsigned typing/paste and precision handling. Browser, Windows and Docker/PostgreSQL runtime checks were not run in this Linux workspace. Deployment smoke tests and Windows workflow execution remain separate verification steps.",
    "small",
)
code("""# Automated checks (Python environment + locked dependencies)
DB_ENGINE=sqlite python manage.py test
node tests/test_upload_transport.js
node tests/test_photo_viewer.js
node tests/test_public_gallery.js
node tests/test_common_controls.js
node tests/test_measurement_controls.js
node tests/test_submission_picker.js
node tests/test_branding_ui.js
node tests/test_unsigned_inputs.js  # Optional; requires Node.js

# Maintenance
# Remove expired pending uploads immediately
docker compose exec app python manage.py cleanup_photo_batches""")
head("Regenerate this overview")
para(
    "The PDF builder is separate from the application. Install ReportLab in a local Python environment; the packaged fonts and their license are under tools/fonts/. Commands and the source tree use an embedded monospace font, and headings use explicit embedded faces."
)
code("""python -m pip install reportlab
python tools/build_overview.py --output overview.pdf
# Add --verified-tests N only after N tests actually pass.""")
para(
    "See README.md for deployment, GIT_WORKFLOW.md for source imports/tags, and CONTRIBUTING.md for collaboration. VERSION supplies the build identifier. The optional PDF generator reads it directly.",
    "small",
)

SimpleDocTemplate(
    str(args.output),
    pagesize=letter,
    leftMargin=47,
    rightMargin=47,
    topMargin=44,
    bottomMargin=58,
    title=f"Tail Trails Architecture Overview - {VERSION}",
    author="Tail Trails Prototype",
).build(story, onFirstPage=footer, onLaterPages=footer)
print(args.output)
