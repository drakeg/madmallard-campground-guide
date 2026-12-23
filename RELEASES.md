# Releases

No release yet. Target v0.1.0 only after all MVP gates in SPRINTS.md pass. Use semantic versioning, tagged GitHub releases, upgrade and rollback notes, migration and test evidence. Patch releases repair defects, minor releases add compatible features, major releases document breaking changes.

## Unreleased
- Staff management: expiring one-time invitations, account role and activation changes, ownership transfer and Owner audit view.
- Upgrade creates the invitation, guide_draft and guide_publication tables idempotently on SQLite and PostgreSQL; existing accounts are preserved. Back up the database before upgrade. Rolling back the application leaves the additive tables in place; do not delete it or change account roles manually. CI and live verification remain required.
- Guest publishing: six editable sections, front-desk edit restrictions, stale-edit protection, draft preview, explicit owner/administrator publication and immutable snapshots served at /guide. No draft content is served to guests.

- Campground branding: live customer name, contrast-validated accent, bounded normalized PNG, contact details and operator-supplied public origin at /settings. Additive branding table; existing names and accounts preserved. Rollback retains stored settings; the former app will ignore the new table. No new runtime dependencies.
