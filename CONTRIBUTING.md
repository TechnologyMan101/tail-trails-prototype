# Contributing to Tail Trails

Tail Trails uses Django models and an initial database schema that includes permanent deceased-status safeguards. Set up the project using README.md, then use GIT_WORKFLOW.md for your platform's repository and release commands.

## Source map

- `shelter/models.py`: users, organization, animals, photos, submissions, crop batches and hours.
- `shelter/forms.py`: field validation, conditional requirements and unsigned numeric controls.
- `shelter/views.py` / `urls.py`: role checks and application workflows.
- `shelter/photo_batches.py`: private pending uploads, deadlines, cancellation and finalization.
- `shelter/images.py` / `branding_images.py`: crop-based image generation and retained sources.
- `shelter/branding.py`: browser-icon generation and fallback.
- `shelter/installation.py` / `middleware.py`: one-time setup, guarded state transitions and application access.
- `shelter/demo.py`: records created only by an explicit demo choice.
- `shelter/diagnostics.py`: read-only system information.
- `templates/` / `static/`: server-rendered HTML, CSS and JavaScript.
- `tests/`: integration, fresh-install and numeric-input checks.
- `tools/build_overview.py`: optional architecture PDF generator.

## Making a change

1. Branch from the team's current base using `GIT_WORKFLOW.md`.
2. State the intended behavior and roles affected before changing shared workflows.
3. Put authoritative validation/permissions on the server. Browser controls improve usability but do not replace server checks.
4. Review proposed schema changes together. This fresh-install-only build uses one initial application schema. Preserve the permanent-status triggers.
5. Test fresh installation and ordinary restarts for schema or startup changes. Keep permanent deceased-status protection covered at model and database levels.
6. Update the README and PDF generator when behavior changes. Set `VERSION` according to the release request, then tag the reviewed commit when publishing from Git.

Install the locked dependencies and run:

```bash
DB_ENGINE=sqlite python manage.py test
DB_ENGINE=sqlite python manage.py makemigrations --check --dry-run
node --check static/app.js
node tests/test_branding_ui.js
node tests/test_photo_viewer.js
node tests/test_public_gallery.js
node tests/test_common_controls.js
node tests/test_submission_picker.js
node tests/test_measurement_controls.js
node tests/test_upload_transport.js
node tests/test_unsigned_inputs.js
node tests/test_search_view.js
```

SQLite is useful for isolated tests; smoke-test the Compose/PostgreSQL deployment when available. Do not commit `.env`, actual uploads/database folders, collected static files or Python environments. Avoid unrelated formatting/refactoring in feature patches, and remove unused code rather than keeping an alternative implementation beside the active workflow.

Demo records are fictional. Initial seeding validates current field values and skips databases that already contain accounts or animals, so testing a restart does not recreate deliberately deleted records.
