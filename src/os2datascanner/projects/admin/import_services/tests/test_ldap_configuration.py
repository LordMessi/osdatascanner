# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import datetime
import json
from unittest.mock import patch

import pytest
from django.utils.timezone import now
from requests import HTTPError

from ..models import Realm, LDAPConfig, LDAPImportJob


@pytest.fixture
def ldap_conf(test_org):
    Realm.objects.create(
        realm_id=test_org.slug,
        organization=test_org,
        last_modified=now(),
    )
    config = LDAPConfig.objects.create(
        organization=test_org,
        vendor="other",
        username_attribute="cn",
        rdn_attribute="cn",
        uuid_attribute="uidNumber",
        user_obj_classes="inetOrgPerson, organizationalPerson",
        connection_protocol="ldap://",
        connection_url="ldap-server:389",
        users_dn="ou=TestUnit,dc=magenta,dc=test",
        search_scope=2,
        bind_dn="cn=admin,dc=magenta,dc=test",
        last_modified=now(),
        ldap_password="testMAG"
    )
    return config


@pytest.mark.django_db
class TestLDAPConfigTest:

    def test_payload(self, ldap_conf):
        expected_json = '{"name": "ldap", "providerId": "ldap", "providerType": "org.keycloak.storage.UserStorageProvider", "parentId": "test_org", "id": "3d6d288f-b75f-43e2-be33-a43803cd1243", "config": {"enabled": ["true"], "priority": ["0"], "fullSyncPeriod": ["-1"], "changedSyncPeriod": ["-1"], "cachePolicy": ["DEFAULT"], "evictionDay": [], "evictionHour": [], "evictionMinute": [], "maxLifespan": [], "batchSizeForSync": ["1000"], "editMode": ["READ_ONLY"], "importEnabled": ["true"], "syncRegistrations": ["false"], "removeInvalidUsersEnabled": ["true"], "vendor": ["other"], "usePasswordModifyExtendedOp": [], "usernameLDAPAttribute": ["cn"], "rdnLDAPAttribute": ["cn"], "uuidLDAPAttribute": ["uidNumber"], "userObjectClasses": ["inetOrgPerson, organizationalPerson"], "connectionUrl": ["ldap://ldap-server:389"], "usersDn": ["ou=TestUnit,dc=magenta,dc=test"], "authType": ["simple"], "startTls": [], "bindDn": ["cn=admin,dc=magenta,dc=test"], "bindCredential": ["testMAG"], "customUserSearchFilter": [null], "searchScope": ["2"], "validatePasswordPolicy": ["false"], "trustEmail": ["false"], "useTruststoreSpi": ["ldapsOnly"], "connectionPooling": ["true"], "connectionPoolingAuthentication": [], "connectionPoolingDebug": [], "connectionPoolingInitSize": [], "connectionPoolingMaxSize": [], "connectionPoolingPrefSize": [], "connectionPoolingProtocol": [], "connectionPoolingTimeout": [], "connectionTimeout": [], "readTimeout": [], "pagination": ["true"], "allowKerberosAuthentication": ["false"], "serverPrincipal": [], "keyTab": [], "kerberosRealm": [], "debug": ["false"], "useKerberosForPasswordAuthentication": ["false"]}}'  # noqa
        assert json.dumps(ldap_conf.get_payload_dict()) == expected_json


@pytest.mark.django_db
class TestFullSyncDue:
    """When an import must read every user from LDAP (T5)."""

    def test_never_synchronised(self, ldap_conf):
        assert ldap_conf.full_sync_due(now())

    def test_recent_full_sync(self, ldap_conf, settings):
        settings.KEYCLOAK_FULL_SYNC_DAYS = 7
        ldap_conf.last_full_sync = now() - datetime.timedelta(days=6)
        assert not ldap_conf.full_sync_due(now())

    def test_old_full_sync(self, ldap_conf, settings):
        settings.KEYCLOAK_FULL_SYNC_DAYS = 7
        ldap_conf.last_full_sync = now() - datetime.timedelta(days=7)
        assert ldap_conf.full_sync_due(now())

    @pytest.mark.parametrize("days", [0, -1])
    def test_always_full(self, ldap_conf, settings, days):
        settings.KEYCLOAK_FULL_SYNC_DAYS = days
        ldap_conf.last_full_sync = now()
        assert ldap_conf.full_sync_due(now())

    def test_configuration_change_forces_a_full_sync(self, ldap_conf):
        from ..views.ldap_config_views import _keycloak_update
        LDAPConfig.objects.filter(pk=ldap_conf.pk).update(last_full_sync=now())
        with patch("os2datascanner.projects.admin.import_services.views."
                   "ldap_config_views.request_update_component"), \
                patch.object(LDAPConfig, "update_or_create_mapper"), \
                patch.object(LDAPConfig, "delete_mapper"):
            _keycloak_update(ldap_conf)
            # The edit view saves the instance afterwards
            ldap_conf.save()
        ldap_conf.refresh_from_db()
        assert ldap_conf.last_full_sync is None


@pytest.mark.django_db
class TestLDAPImportJob:

    def test_import_survives_mapper_failure(self, ldap_conf):
        """Failing to ensure the mapper should not stop the import."""
        # Arrange
        job = LDAPImportJob(realm=ldap_conf.realm)

        # Act
        with (patch.object(LDAPConfig, "update_or_create_mapper", side_effect=HTTPError),
              patch("os2datascanner.projects.admin.organizations.keycloak_actions"
                    ".KeycloakImporter") as importer,
              patch("os2datascanner.projects.admin.import_services.utils.post_import_cleanup")):
            job.run()

        # Assert - perform_import is called after mapper creation.
        importer.return_value.perform_import.assert_called_once()

    def test_import_ensures_the_language_mapper(self, ldap_conf):
        """The import makes sure Keycloak reads the users' language from LDAP (T20)."""
        job = LDAPImportJob(realm=ldap_conf.realm)
        with (patch.object(LDAPConfig, "update_or_create_mapper") as mapper,
              patch("os2datascanner.projects.admin.organizations.keycloak_actions"
                    ".KeycloakImporter"),
              patch("os2datascanner.projects.admin.import_services.utils.post_import_cleanup")):
            job.run()
        names = [c.args[0].name for c in mapper.call_args_list]
        assert "preferredLanguage" in names
