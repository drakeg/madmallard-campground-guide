# Mad Mallard Campground Guide

<!-- madmallard-badges:start -->
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white) ![Docker Compose](https://img.shields.io/badge/Docker%20Compose-2496ED?logo=docker&logoColor=white) ![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)

[![application](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/application.yml/badge.svg)](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/application.yml) [![standards](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/standards.yml/badge.svg)](https://github.com/drakeg/madmallard-campground-guide/actions/workflows/standards.yml) [![License](https://img.shields.io/github/license/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/blob/HEAD/LICENSE) [![Issues](https://img.shields.io/github/issues/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/issues) [![Pull requests](https://img.shields.io/github/issues-pr/drakeg/madmallard-campground-guide)](https://github.com/drakeg/madmallard-campground-guide/pulls)
<!-- madmallard-badges:end -->

Standalone browser-managed guest information for independent campgrounds. **Pre-release:** setup and login foundation only; not ready for production.

## Local setup
Copy .env.example to .env; generate distinct random GUIDE_SECRET and GUIDE_BOOTSTRAP using openssl rand -hex 32. Never commit secrets. Run docker compose up --build -d. For isolated HTTP testing only set GUIDE_SECURE_COOKIE=0; production requires HTTPS. Open http://localhost:8114/setup and create the first Owner with the token. Setup closes after success. Remove the bootstrap token from the environment and recreate the container. Configurable port binds to the LAN by default.

## Vercel preview
The top-level Flask `app` serves a read-only fictional campground demonstration. Vercel can discover this entry point without a database or session secret. Staff login, initial setup and mutations are intentionally unavailable. Vercel Functions do not provide durable local SQLite storage; do not point GUIDE_DB at /tmp for production. Docker continues to run the full application factory using `app:create_app()`. Full hosted administration requires a durable database adapter and separate security and persistence validation.

## Storage and recovery
SQLite is stored in guide_data. Stop service before copying the volume; maintain encrypted backups and protect the session secret. Restore to a separate test volume first. Never use down -v on a live installation. For trusted installation operators only, run `docker compose exec guide flask --app 'app:create_app()' recover-owner` and follow the hidden password prompts. Recovery invalidates existing Owner sessions and records an activity event. Login is limited to ten attempts per source address per minute across workers; shared proxy addresses share this budget. Configure HTTPS before production. Recovery and throttling regression tests are included; verify CI before release.

## Documentation
[Agile plan](SPRINTS.md) · [Backlog](BACKLOG.md) · [Release policy](RELEASES.md) · [Agent guide](AGENTS.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Notices](THIRD_PARTY_NOTICES.md)

MIT licensed original code.
