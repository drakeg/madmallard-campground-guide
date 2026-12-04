# Architecture
Flask server-rendered Jinja, SQLite campground-scoped accounts, Gunicorn, Compose. Bootstrap uses BEGIN IMMEDIATE and a unique Owner index. Every request reloads active state and session version. Public routes and published snapshots, granular permissions, safe assets and exports remain planned. No production deployment until recovery, rate limits, HTTPS and security gates pass.

Authentication hardening: SQLite-backed per-source login budget, fixed one-minute windows; no forwarded headers trusted. Operator-only CLI recovery increments account session version and records an audit event. Shared reverse proxy addresses share the limit. Distributed brute-force defense and production ingress configuration require deployment review.
