# Mad Mallard Campground Guide

<!-- madmallard-badges:start -->
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white) ![Docker Compose](https://img.shields.io/badge/Docker%20Compose-2496ED?logo=docker&logoColor=white) ![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)

[![application](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/application.yml/badge.svg)](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/application.yml) [![standards](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/standards.yml/badge.svg)](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/standards.yml) [![License](https://img.shields.io/github/license/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/blob/HEAD/LICENSE) [![Issues](https://img.shields.io/github/issues/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/issues) [![Pull requests](https://img.shields.io/github/issues-pr/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/pulls)
<!-- madmallard-badges:end -->

Standalone browser-managed guest information for independent campgrounds. **Pre-release:** setup, staff management, guest-guide publishing and campground branding; not ready for production.

## Local setup
Copy .env.example to .env; generate distinct random GUIDE_SECRET and GUIDE_BOOTSTRAP using openssl rand -hex 32. Never commit secrets. Run docker compose up --build -d. For isolated HTTP testing only set GUIDE_SECURE_COOKIE=0; production requires HTTPS. Open http://localhost:8114/setup and create the first Owner with the token. Setup closes after success. Remove the bootstrap token from the environment and recreate the container. Configurable port binds to the LAN by default.

## Database selection and hosted deployment

SQLite remains the default for standalone Docker installations (persistent volume). Set `GUIDE_DATABASE_URL` to select PostgreSQL instead; use an independently provisioned database dedicated to this installation. Neon is the preferred hosted test provider, not a mandatory dependency. Use the provider's direct PostgreSQL connection URL with TLS (for example, `sslmode=require`); keep credentials in the deployment secret store. The runtime role needs permission to create the private campground_guide schema and its tables. Do not share a database with another Campground Guide installation.

For Vercel, set GUIDE_DATABASE_URL, GUIDE_SECRET (random, at least 32 characters), GUIDE_BOOTSTRAP (a separate random installation token of at least 32 characters), and GUIDE_SECURE_COOKIE=1. Redeploy, visit /setup, create the Owner, and remove GUIDE_BOOTSTRAP after successful setup. Without a database URL the top-level Flask app provides only the fictional read-only preview. Never use temporary SQLite storage for serverless administration. A configured but unavailable PostgreSQL database fails rather than falling back to SQLite. Hosted administration remains pre-release until live verification.

Docker and native operators use the same application factory: install requirements.txt and run `gunicorn --bind 0.0.0.0:8000 'app:create_app()'` with the desired protected environment configuration. The OCI image is intended for other container runtimes; ECS/EKS have not yet been validated. Configure external persistence, HTTPS, secrets, and health checks on the selected platform.

PostgreSQL backups: use provider snapshots or pg_dump with the campground_guide schema, store backups securely, and verify restore to a separate database before relying on them. Changing database engines does not migrate existing records automatically; cross-engine data transfer is outstanding. CI uses TEST_POSTGRES_URL with a disposable database only (integration tests delete fixture records); never point it at production.

## Storage and recovery
SQLite is stored in guide_data. Stop service before copying the volume; maintain encrypted backups and protect the session secret. Restore to a separate test volume first. Never use down -v on a live installation. For trusted installation operators only, run `docker compose exec guide flask --app 'app:create_app()' recover-owner` and follow the hidden password prompts. Recovery invalidates existing Owner sessions and records an activity event. Login is limited to ten attempts per source address per minute across workers; shared proxy addresses share this budget. Configure HTTPS before production. Recovery and throttling regression tests are included; verify CI before release.

## Staff access

The Owner can create invitations for Administrators, Guide editors and Front desk staff. Administrators can manage editors and front desk staff but cannot create or modify other administrators. Invitations produce a one-time code to share privately; recipients visit /join on the same installation, enter the code and choose their own password. Codes expire after 48 hours, are stored only as hashes and can be revoked. No email service is required. An existing account can be deactivated or reactivated; changes invalidate sessions and outstanding invitations issued by that account. Owners can transfer ownership to an active administrator using their current password; both sessions are invalidated and the previous Owner becomes an administrator. The Owner can inspect the latest 100 audit events. Guide editors can edit all six guest sections; Front desk staff can edit office hours and arrival only. Owners and Administrators can edit and publish. All staff may preview the draft; only published information appears at the stable /guide URL. Preview the current draft before publishing; the server rejects stale section saves and stale publish confirmations. Each publication creates an immutable stored snapshot. Guest body text is escaped and restricted to six named sections. Enter only information intended for public guests; do not enter private credentials or staff-only details. Before the first publication, the public guide shows an unavailable-information message.

## Campground settings

Owners and Administrators can configure the campground's name, accent color, logo, public office phone/email and public website origin at /settings. Settings are stored in the selected database, not a platform-specific file service. The accent must have readable contrast on white and the standard paper background. Upload an optional non-interlaced 8-bit RGB/RGBA PNG (maximum 800 × 400 pixels and 128 KiB); metadata is stripped, and SVG/other formats are rejected. Leave the upload blank to retain the current logo or explicitly remove it. Name, logo, contacts and accent updates are immediately public; they do not publish section drafts. Set the HTTP(S) origin guests can reach (HTTPS recommended for public installations). The guide remains at /guide regardless of the campground name or content; changing the configured origin requires redistributing any existing printed links. It does not configure DNS, redirects or certificates. No external requests are made to the origin.

## Documentation
[Agile plan](SPRINTS.md) · [Backlog](BACKLOG.md) · [Release policy](RELEASES.md) · [Agent guide](AGENTS.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Notices](THIRD_PARTY_NOTICES.md)

MIT licensed original code.
