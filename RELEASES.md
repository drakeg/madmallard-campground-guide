# Releases

No release yet. Target v0.1.0 only after all MVP gates in SPRINTS.md pass. Use semantic versioning, tagged GitHub releases, upgrade and rollback notes, migration and test evidence. Patch releases repair defects, minor releases add compatible features, major releases document breaking changes.

## Unreleased
- Staff management: expiring one-time invitations, account role and activation changes, ownership transfer and Owner audit view.
- Upgrade creates the invitation table idempotently on SQLite and PostgreSQL; existing accounts are preserved. Back up the database before upgrade. Rolling back the application leaves the additive invitation table in place; do not delete it or change account roles manually. CI and live verification remain required.
