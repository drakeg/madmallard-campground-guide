# Design contract

Direction: a practical campground field guide, inspired by printed trail maps and check-in handouts. Guest pages favor readable editorial hierarchy and a compact index over generic feature cards. Staff forms use the same identity, typography, footer and spacing with a narrower working measure.

- Roles: cool paper #f7f8f4, deep ink #192d32, secondary text #4d6167, lake blue #244f66 for links/actions, pale map wash #e5eff2, rust #96451f for notices/focus. Rules #c6d2d3 are decorative dividers, not sole state indicators.
- Typography: native system sans for functional copy; Georgia for headings and time values; no external font dependencies.
- Signature detail: original inline contour/trail illustration on fictional guest preview, decorative only and never presented as an actual site map. Small neutral wayfinding mark, not a mandatory customer logo.
- Layout: shared header/footer; two-column guest introduction on wide screens, stacked on mobile; section-anchor navigation; ruled essential-information rows with large time values. Staff setup and sign-in use labeled native forms, 48px controls, visible keyboard focus, skip link, plain error notices.
- Identity: existing campground name from database for installed staff pages; neutral name before setup; fictional Pine Hollow identity in preview. Mad Mallard Solutions appears only in the developer/license footer. No imposed developer header or external resources. Owners/Admins can replace the neutral mark with a bounded PNG, choose a contrast-validated primary accent, and update the name and contact details. Defaults remain accessible, no logo is required, and branding is immediately public without publishing section drafts. The new fields use native accessible controls; rendered mobile/desktop review remains outstanding.
- Print: hide navigation and decoration, preserve essential information and attribution.
- Security: keep existing authentication, CSRF and database behavior; templates escape the campground name; no inline styles/scripts; same-origin stylesheet. Preview remains read-only.
- Verification: run application regression suite and render guest/setup/login/dashboard on mobile and desktop; inspect keyboard, contrast, overflow and print. Source-level checks are included; do not claim rendered verification without actually performing it.
