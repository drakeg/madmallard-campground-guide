# Product backlog

## P0 — MVP
- MMG-01: Secure initial Owner creation; password hashing, CSRF, session invalidation, concurrency, rate limits and recovery.
- MMG-02: Team invitations, multiple Administrators, delegated account permissions, Owner transfer, last-Owner protection, audit log — implemented; initial staff CI passed, expanded CI pending.
- MMG-03: Six guest content sections; front desk edits office hours and arrival only; preview, explicit publish, immutable snapshot; no private credentials — implemented structured plain-text sections and publication snapshots; expanded CI pending.
- MMG-04: Branding and contact configuration, safe logo handling, canonical URL stable across edits.
- MMG-05: Segno QR signs and WeasyPrint arrival PDF; published default, draft labels, controlled assets, fallback URL, scan and print checks.
- MMG-06: Docker persistence, backup/restore, direct-route authorization, accessibility, license inventory.
- MMG-07: Pilot-ready v0.1.0.

## P1 — commercialization
Target independent campground owners and managers. Hypothesis: reduce repetitive guest questions and duplicated updates. Validate through pilot interviews; test $19–39/month managed service or self-hosted support pricing (unvalidated). Measure time to publish and staff time saved.

## Later
Booking integrations, payments, translation, self-service custom domains, hosted multi-campground billing. No paid infrastructure without approval.

## Hosted deployment follow-up
- Complete live validation of the implemented optional durable database adapter for full Vercel administration. Preserve atomic bootstrap, session revocation, migration and tenant scoping; do not use temporary SQLite storage. No paid services or new database projects without authorization.
