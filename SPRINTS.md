# Agile delivery plan

Short reviewable increments. No release until all MVP acceptance criteria pass.

| Sprint | Goal | Acceptance criteria | Status |
|---|---|---|---|
| 0 | Infrastructure and documentation | Standards checks, Compose, CI | Foundation merged; live deployment pending |
| 1 | Setup and authentication | Atomic token-gated Owner setup, hashing, CSRF, revocation, recovery and concurrency tests | PR #8 merged after passing CI; hosted live verification pending |
| 2 | Team and permissions | Two Administrators, granular section editing, effective permissions, expiring/revocable invitations, ownership transfer and audit | Staff invitation, revocation, role management, transfer and audit implemented; section-specific editing continues in Sprint 3; CI pending |
| 3 | Publishing | Draft isolation, explicit publisher approval, guest-safe allowlisted content, stable URL | Planned |
| 4 | Branding | Shared name, logo, colors, contacts; accessible fallbacks and Creative Studio review | Planned |
| 5 | Documents | Segno QR, controlled WeasyPrint PDFs, draft labels and published defaults, actual QR scan | Planned |
| 6 | Acceptance | Direct-route permission matrix, persistence across restart, backup restore, print layout and browser accessibility, dependency notices | Planned |
| 7 | Pilot release | All gates pass, fictional demo, tagged v0.1.0 | Planned |

Definition of done: code, regression tests, documentation, local verification, CI and reviewable PR. Fix failures before adding scope. Record actual test results, not assumptions. Continue to next ready item.
