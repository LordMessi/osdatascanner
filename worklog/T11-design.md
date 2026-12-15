# T11 — How permissions are assigned (design, 2026-12-10)

## Today

- Permissions come from Django **roles** (`auth.Group`): "admins" (client admins) and
  "superadmins" (all clients, holds `core.view_client`). Migrations keep adding permissions to
  these two.
- A user is tied to one client by `Administrator`. Roles are **global**: the same role object is
  used by every client.
- Roles can only be created, changed and given to users in Django's own admin pages
  (`/admin/`, superusers with staff status). The audit permissions (`audit.view_auditevent`,
  `audit.export_auditevent`, retention, …) can only be handed out there.
- T14 (sign-in with Entra ID / AD) gives roles from security groups, but only roles that already
  exist.
- **Fixed now:** none of this was audited (see CHANGES.md, "T11: access changes audited").

## Proposal: a "Roller" page in the admin module

- List of roles; create, rename, delete; tick permissions, **grouped by area with Danish
  names** (scanners, rules, organisations and import, grants, sign-in setup, audit log, error
  log, …): only the ~40 permissions the admin module actually checks, not Django's hundreds.
- Give roles to the client's local admin users on the user page. Users who sign in with
  Microsoft/AD get their roles from groups: shown read-only there ("from group X"), as sign-in
  sets them again anyway.
- **Only what you have yourself** (as in T14): you can only tick permissions you hold, only edit
  or delete a role that gives no more than you have, only give a user roles within your own
  permissions. Superusers have everything. `core.view_client` (all clients) is never offered.
- Everything is audited (already, by the new handlers).

## Decided (2026-12-10)

1. Per client. 2. New permission "Kan administrere roller" to admins/superadmins. 3. Yes.
4. Agreed (read-only with a note).

Built: roles are given to local users on the role's own page (the user page only shows your
own user, so it has no list of other users).

## Decisions needed (original wording)

1. **Roles per client or global?** A role is shared by every client today, so if a client admin
   could edit a role, they would change other clients' users' permissions.
   - Recommended: roles made in the new page **belong to the client** that made them; only that
     client's admins (and superusers) see, edit and use them (in user pages and T14 mappings).
     "admins"/"superadmins" stay global and **read-only** in the page, because upgrades add
     permissions to them.
   - Alternative: all roles global, and only superusers may manage them.
2. **Who may manage roles?** Recommended: a new permission "Kan administrere roller", given to
   "admins" and "superadmins" by the upgrade (safe because of "only what you have").
3. **Giving roles to local users in the page** (not only via Entra/AD groups) — yes/no?
   Recommended: yes.
4. **Direct permissions on users** (`user_permissions`, set in the Django admin): keep allowing
   them, or show them as a warning and steer to roles? Recommended: show them read-only on the
   user page with a note; don't add a way to set them.
