# Microsoft Graph import (Entra ID)

The Microsoft Graph import reads groups and users from Entra ID and builds the organisation's
units, accounts and roles from them: each imported group becomes an organisational unit, and its
members become employees of that unit. Leaders, DPOs and universal DPOs can come from Entra
groups too.

The import uses the organisation's own Microsoft Graph grant (see [Grants](grants.md)). It needs
no Graph permissions beyond `Directory.Read.All` for the directory data. Narrowing the import
doesn't narrow what the grant can read: the grant can still read the whole tenant.

## Which groups are imported

On the organisation list, the button "Grupper og roller fra Entra" (next to the Microsoft Graph
configuration) opens the import settings. The page has a summary of the settings, then the
groups and name rules.

- **Alle grupper**: every group in the tenant is imported, as before this feature. This is the
  default, so existing installations import what they did before.
- **Udvalgte grupper**: only the groups and name rules on the page are imported. Leaders and
  DPOs can only come from Entra groups in this mode.

### Groups

A group entry imports one group, chosen by searching Entra by the start of its name. The search
asks Entra every time; it can be limited to Microsoft 365 groups or security groups. Each entry
has its own settings:

| Setting | Meaning |
|---------|---------|
| Import from Microsoft 365 groups | Members, owners, or both. Only shown for Microsoft 365 groups: security groups always import their members, including members of groups within them. |
| Include disabled users | Disabled users are left out unless this is ticked. |
| Owners become leaders | The group's owners become leaders of the unit. Microsoft 365 groups only. |
| Leader group | Everyone in this group becomes a leader of the unit. |
| DPO group | Everyone in this group becomes a DPO of the unit. |

Guests are left out for the whole configuration with the configuration's own "exclude guests"
setting.

### Name rules

A name rule imports every group whose name starts with a text (case doesn't matter), optionally
only security groups or only Microsoft 365 groups. A group with its own entry uses that entry
instead; otherwise the longest matching rule wins. Rules can't give leaders or DPOs from role
groups: give the group its own entry for that. A rule can let the groups' owners become leaders.

## Leaders, DPOs and universal DPOs from Entra

- Leader and DPO groups are set per group entry. The universal DPO group is set in the import
  settings; everyone in it can see the whole organisation's results.
- While Entra decides a unit's leaders or DPOs, or the universal DPOs, they can't be added or
  removed by hand: the organisation structure page shows "Styret af Entra" with the group that
  decides, and a link to change it.
- Roles given by hand before Entra took over are kept. The preview lists them, and they can be
  removed from there after confirming.

!!! warning "Who controls the roles"
    Anyone who can change a role group's members can give leader, DPO or universal DPO roles in
    OSdatascanner, and so access to scan results. Use **private security groups that few people
    can change**, preferably role-assignable groups. Public Microsoft 365 groups can't be chosen
    as role groups, because anyone can join them; a role group that later becomes public gives no
    new roles until it is private again, and the roles it gave are kept. Groups with owners or
    dynamic membership rules are allowed, but their owners or the attributes in the rule decide
    who gets the role.

## Preview

"Forhåndsvis næste import" reads Entra and shows what the next import would do, without
changing anything: the units and the people in them, their roles and why, the people left out
(no user name, guest, disabled), accounts and units that would be added or removed, role
changes, problems, and whether the safety guard would stop the import. Viewing the preview is
recorded in the audit log, because it shows who has which role.

## Problems

- **A group no longer exists in Entra**: its unit and the people in it are kept as they are until
  the group is removed from the import or replaced.
- **A role group no longer exists or has become public**: the roles it gave are kept, and it gives
  no new roles.

Problems are shown in the preview, recorded in the audit log, and sent to the notification
addresses.

## Safety guard

An import that would remove too many accounts is stopped before it changes anything:

- if more than a share of the imported accounts (default **10 %**) **and** at least a number of
  accounts (default **3**) would be removed, or
- if more than an optional maximum number of accounts would be removed, whatever their share.

An import that would remove every account is always stopped. The limits are set per
organisation. After checking the preview, an administrator can tick "Tillad at næste import
fjerner mange konti"; that lets the next import through once, and the import then turns it off
again.

## Notifications

Up to 10 email addresses get one summary email per import when there is something to act on:
problems, a stopped import, or role changes. Role changes include the names of the people who
gained or lost a role, so choose the addresses with that in mind.

## Permissions

| Permission | Allows |
|------------|--------|
| `import_services.view_msgraphconfiguration` | The preview |
| `import_services.change_msgraphconfiguration` | Changing the groups, rules, role groups and settings, and removing roles given by hand |

## Audit log

Changes to the settings, groups and rules are recorded like other configuration changes
(`config.*`). The import also records:

| Action | When |
|--------|------|
| `import.previewed` | Someone viewed the preview |
| `import.group_missing`, `import.role_group_missing`, `import.role_group_public` | The import found a problem |
| `guard.stopped` | The safety guard stopped an import |
| `email.sent` | A summary email was sent |
| `import.hand_made_roles_removed` | Roles given by hand were removed from the preview |

Role changes made by the import are recorded per position, as for other imports.

## Upgrading

- Existing configurations keep importing all groups. Nothing changes until "Udvalgte grupper" is
  chosen.
- **The safety guard applies to existing configurations too.** An import that would remove more
  than 10 % and at least 3 of the imported accounts now stops and waits for an administrator.
  Check the limits after upgrading if large removals are expected.
- The import fetches managers 20 at a time and asks for 999 objects per page, so it makes far
  fewer Graph requests than before.
