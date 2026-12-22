# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Readable names for audit actions (T34). The stored action ("role.granted") never
changes; these are only for showing it. An action without a name here is shown as it is."""

from django.utils.translation import gettext_lazy as _

ACTIONS = {
    "auth.login": _("Signed in"),
    "auth.logout": _("Signed out"),
    "auth.login_failed": _("Sign-in failed"),
    "auth.signin_blocked": _("Sign-in blocked"),
    "auth.session_ended": _("Session ended"),
    "auth.admin_created": _("Administrator created at sign-in"),
    "auth.permissions_changed": _("Permissions changed at sign-in"),
    "audit.baseline": _("Audit log started"),
    "audit.verified": _("Audit log verified"),
    "audit.viewed": _("Audit log viewed"),
    "audit.exported": _("Audit log exported"),
    "audit.purged": _("Old events deleted"),
    "audit.purge_refused": _("Deleting old events refused"),
    "audit.key_rotated": _("Signing key replaced"),
    "language_pack.installed": _("Language pack installed"),
    "language_pack.replaced": _("Language pack replaced"),
    "language_pack.removed": _("Language pack removed"),
    "language_pack.tested": _("Language pack file tested"),
    "language_pack.exported": _("Language pack exported"),
    "language_pack.previewed": _("Language pack texts looked up"),
    "scan_pack.installed": _("Scanning pack installed"),
    "scan_pack.replaced": _("Scanning pack replaced"),
    "scan_pack.removed": _("Scanning pack removed"),
    "scan_pack.tested": _("Scanning pack file tested"),
    "scan_pack.exported": _("Scanning pack exported"),
    "scan_pack.previewed": _("Text tried against scanning packs"),
    "rule.tried": _("Text tried against a rule"),
    "rule.offered": _("Rule offered in scanner jobs"),
    "rule.withdrawn": _("Rule no longer offered in scanner jobs"),
    "scan_pack.enabled": _("Scanning pack switched on"),
    "scan_pack.disabled": _("Scanning pack switched off"),
    "scan_pack.rule_added": _("Rule added by a scanning pack"),
    "scan_pack.rule_changed": _("Rule changed by a scanning pack"),
    "scan_pack.rule_removed": _("Rule removed by a scanning pack"),
    "scan_pack.rule_adopted": _("Rule taken over by a built-in scanning pack"),
    "scanner.scan_pack_rules_changed": _("Scanner job's rules from scanning packs changed"),
    "retention.changed": _("Retention changed"),
    "retention.cancelled": _("Retention cancelled"),
    "import.started": _("Import started"),
    "import.applied": _("Import applied"),
    "import.previewed": _("Import previewed"),
    "import.group_missing": _("Group missing in the directory"),
    "import.role_group_missing": _("Role group missing in the directory"),
    "import.role_group_public": _("Role group is not a security group"),
    "import.hand_made_roles_removed": _("Roles given by hand removed by the import"),
    "guard.stopped": _("Import stopped by the safety limit"),
    "role.granted": _("Role given"),
    "role.revoked": _("Role removed"),
    "permission.granted": _("Permission given"),
    "permission_group.permission_granted": _("Permission added to a role"),
    "admin_group_mapping.permission_group_granted": _("Role added to a sign-in group"),
    "user.password_changed": _("Password changed"),
    "user.language_changed": _("Language changed"),
    "email.sent": _("E-mail sent"),
    "sso.synchronised": _("Sign-in synchronised"),
}

# What an action is about, for the "<thing>.created/updated/deleted" actions
SUBJECTS = {
    "account": _("Account"),
    "alias": _("Alias"),
    "administrator": _("Administrator"),
    "client": _("Customer"),
    "config": _("Import configuration"),
    "config_scope": _("Import scope"),
    "organization": _("Organization"),
    "organizationalunit": _("Organizational unit"),
    "unit": _("Organizational unit"),
    "position": _("Position"),
    "role": _("Role"),
    "permission_group": _("Role"),
    "user": _("User"),
    "sso": _("Single sign-on"),
    "sso_mapper": _("Single sign-on mapping"),
    "admin_sign_in": _("Sign-in setup"),
    "admin_group_mapping": _("Sign-in group"),
    "admin_identity": _("Sign-in identity"),
    "universal_dpo": _("Universal DPO"),
}

VERBS = {
    "created": _("%(subject)s created"),
    "updated": _("%(subject)s changed"),
    "deleted": _("%(subject)s deleted"),
}


def action_label(action: str) -> str:
    """The readable name of an action, or the action itself."""
    if not action:
        return ""
    if action in ACTIONS:
        return str(ACTIONS[action])
    subject, _sep, verb = action.rpartition(".")
    if subject in SUBJECTS and verb in VERBS:
        return str(VERBS[verb]) % {"subject": SUBJECTS[subject]}
    return action
