"""An LDAP import that would remove too many accounts changes nothing (T70)."""

from unittest.mock import patch

import pytest

from os2datascanner.projects.admin.audit.models import AuditEvent
from os2datascanner.projects.admin.import_services.models import LDAPImportJob
from ...core.models.background_job import JobState
from ...import_services.tests.test_cross_org_scoping import make_ldap_config
from .. import keycloak_actions
from ..models import Account
from ..msgraph_import_actions import ImportGuardStop


def users(*numbers):
    return [{"id": f"00000000-0000-0000-0000-{n:012}", "username": f"monk{n}",
             "attributes": {"LDAP_ENTRY_DN": [f"CN=monk{n},OU=Monks,O=Candlekeep"],
                            "LDAP_ID": [f"ldap-{n}"]}} for n in numbers]


@pytest.fixture
def config(test_org):
    config = make_ldap_config(test_org)
    test_org.refresh_from_db()
    run(test_org, users(*range(10)))
    return config


def run(org, people):
    return keycloak_actions.KeycloakImporter(org.realm).perform_import_raw(
        iter(people), keycloak_actions.keycloak_dn_selector)


def count(org):
    return Account.objects.filter(organization=org, imported=True).count()


@pytest.mark.django_db
class TestLdapRemovalGuard:

    def test_new_configurations_have_it(self, config):
        assert config.removal_guard and config.removal_guard_percent == 10

    def test_a_large_removal_changes_nothing(self, test_org, config):
        with pytest.raises(ImportGuardStop):
            run(test_org, users(0, 1))

        assert count(test_org) == 10

    def test_a_small_removal_goes_through(self, test_org, config):
        run(test_org, users(*range(9)))

        assert count(test_org) == 9

    def test_off_as_for_existing_configurations(self, test_org, config):
        config.removal_guard = False
        config.save()

        run(test_org, users(0, 1))

        assert count(test_org) == 2

    def test_allowed_once(self, test_org, config):
        config.allow_large_removal_once = True
        config.save()

        run(test_org, users(0, 1))

        config.refresh_from_db()
        assert count(test_org) == 2 and not config.allow_large_removal_once

    def test_the_job_says_why_and_audits_it(self, test_org, config):
        job = LDAPImportJob.objects.create(realm=test_org.realm)

        with patch.object(keycloak_actions.KeycloakImporter, "perform_import",
                          side_effect=ImportGuardStop(8, 10)), \
                patch.object(LDAPImportJob, "_ensure_photo_mapper", return_value=False), \
                patch.object(LDAPImportJob, "_ensure_recipient_type_mapper"), \
                patch.object(LDAPImportJob, "_apply_group_permissions") as permissions:
            job.run()

        assert job.exec_state == JobState.FINISHED_WITH_WARNINGS
        assert "8" in job.status and "10" in job.status
        assert not permissions.called
        assert AuditEvent.objects.filter(action="guard.stopped").exists()

    def test_accounts_matched_by_their_dn_stay(self, test_org, config):
        # As imports made them before accounts had an imported ID
        Account.objects.filter(organization=test_org).update(imported_id=None)

        run(test_org, users(*range(10)))

        assert count(test_org) == 10
