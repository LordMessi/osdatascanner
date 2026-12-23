# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import datetime
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from os2datascanner.projects.admin.import_services.models import LDAPConfig
from ..models import Account, OrganizationalUnit, Alias, Position
from .. import keycloak_actions
from ...adminapp.models.scannerjobs.scanner_helpers import CoveredAccount
from os2datascanner.projects.admin.import_services.models.errors import LDAPNothingImportedWarning


@pytest.fixture
def TEST_CORP():
    return [
        {
            "id": "4f533264-6174-6173-6361-6e6e65720000",
            "username": "ted@test.invalid",
            "firstName": "Ted",
            "lastName": "Testsen",
            "email": "ted@test.invalid",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Ted Testsen,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074a"],
                "group_dn": "CN=Group 2,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720001",
            "username": "todd@test.invalid",
            "firstName": "Todd",
            "lastName": "Testsen",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Todd Testsen,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074b"],
                "group_dn": "CN=Group A,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720001",
            "username": "todd@test.invalid",
            "firstName": "Todd",
            "lastName": "Testsen",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Todd Testsen,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074b"],
                "group_dn": "CN=Group 1,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720002",
            "username": "thad@test.invalid",
            "firstName": "Thad",
            "lastName": "Testsen",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Thad Testsen,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074c"],
                "group_dn": "CN=Group A,O=Test Corp."
            }
        },
        {
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=secret_backdoor,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074d"],
                "group_dn": "CN=Group A,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720003",
            "username": "root@test.invalid",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=root,OU=Testers,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df074e"],
                "group_dn": "CN=Group A,O=Test Corp."
            }
        },
    ]


@pytest.fixture
def TEST_CORP_TWO():
    return [
        {
            "id": "4f533264-6174-6173-6361-6e6e65720010",
            "username": "ursula@test.invalid",
            "firstName": "Ursula",
            "lastName": "Testsen",
            "email": "ursulas@brevdue.dk",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Ursula Testsen,OU=TheUCorp,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df0740"],
                "group_dn": "CN=Group 1,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720010",
            "username": "ursula@test.invalid",
            "firstName": "Ursula",
            "lastName": "Testsen",
            "email": "ursulas@brevdue.dk",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Ursula Testsen,OU=TheUCorp,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df0740"],
                "group_dn": "CN=Group 2,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720011",
            "username": "ulrich@test.invalid",
            "firstName": "Ulrich",
            "lastName": "Testsen",
            "email": "ulrichs@brevdue.dk",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Ulrich Testsen,OU=TheUCorp,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df0741"],
                "group_dn": "CN=Group 1,O=Test Corp."
            }
        },
        {
            "id": "4f533264-6174-6173-6361-6e6e65720011",
            "username": "ulrich@test.invalid",
            "firstName": "Ulrich",
            "lastName": "Testsen",
            "email": "ulrichs@brevdue.dk",
            "attributes": {
                "LDAP_ENTRY_DN": [
                    "CN=Ulrich Testsen,OU=TheUCorp,O=Test Corp."
                ],
                "LDAP_ID": ["144a7466-cbf4-4532-96b8-6d4109df0741"],
                "group_dn": "CN=Group 2,O=Test Corp."
            }
        },
    ]


@pytest.mark.django_db
class TestKeycloakImport:

    @pytest.fixture(autouse=True)
    def ldap_import_config(self, test_org):
        # A very minimalistic LDAPConfig
        return LDAPConfig.objects.create(organization=test_org,
                                         hide_units_on_import=False,
                                         last_modified=datetime.datetime(
                                                       2025, 9, 2, 12,
                                                       0, 0,
                                                       tzinfo=datetime.timezone.utc),
                                         _ldap_password="topsecret",
                                         search_scope=1,
                                         )

    # SECTION: perform_import_raw

    def perform_ou_import(self, remote, org):
        importer = keycloak_actions.KeycloakImporter(None)
        importer.org = org

        importer.perform_import_raw(
                remote,
                keycloak_actions.keycloak_dn_selector)

    def perform_group_import(self, remote, org):
        importer = keycloak_actions.KeycloakImporter(None)
        importer.org = org

        importer.perform_import_raw(
                remote,
                keycloak_actions.keycloak_group_dn_selector)

    def test_ou_import(self, TEST_CORP, test_org):
        """It should be possible to import users into a LDAP OU-based hierarchy
        from Keycloak's JSON output."""
        self.perform_ou_import(TEST_CORP, test_org)

        for tester in TEST_CORP:
            if "id" not in tester:
                continue
            account = Account.objects.get(uuid=tester["id"])
            assert tester['username'] == account.username, "user import failure"

    def test_ou_import_not_hidden(self, TEST_CORP, test_org):
        # Arrange: Fixtures

        # Act: Import
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert: Check configuration and verify that no hidden units were created
        assert not test_org.importservice.hide_units_on_import
        assert not OrganizationalUnit.objects.filter(hidden=True).exists()
        assert OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_ou_import_all_hidden(self, TEST_CORP, test_org, ldap_import_config):
        # Arrange
        ldap_import_config.hide_units_on_import = True
        ldap_import_config.save()

        # Act: Import
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert: Check configuration and verify that only hidden units were created
        assert test_org.importservice.hide_units_on_import
        assert OrganizationalUnit.objects.filter(hidden=True).exists()
        assert not OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_existing_ou_visible_new_hidden_ou_import(
            self, TEST_CORP, test_org, ldap_import_config):
        # Arrange: Import once, change config and add a new entry
        self.perform_ou_import(TEST_CORP, test_org)

        ldap_import_config.hide_units_on_import = True
        ldap_import_config.save()

        TEST_CORP.append(
            {
                "id": "1f111111-6174-6173-6361-6e6e99999999",
                "username": "Casper@the.ghost",
                "firstName": "Casper",
                "lastName": "The Ghost",
                "attributes": {
                    "LDAP_ENTRY_DN": [
                        "CN=Casper The Ghost,OU=Hide and seekers,O=Test Corp."
                        ],
                    "LDAP_ID": ["144a7466-6174-6173-6361-6d4109df074a"],
                    "group_dn": "CN=Hide and seekers group,O=Test Corp."
                    }
                }
        )

        # Act: Import again
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert: Verify existing units are still visible and the new one is hidden
        assert OrganizationalUnit.objects.filter(name="Hide and seekers", hidden=True).exists()
        assert OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_group_import(self, TEST_CORP, test_org):
        """It should be possible to import users into a group-based hierarchy
        from Keycloak's JSON output."""
        self.perform_group_import(TEST_CORP, test_org)

        for tester in TEST_CORP:
            if "id" not in tester:
                continue
            account = Account.objects.get(uuid=tester["id"])
            assert tester['username'] == account.username, "username incorrectly imported"

            group = tester.get("attributes", {}).get("group_dn", None)
            assert account.units.filter(imported_id=group).exists(), "user not in group"

    def test_group_import_not_hidden(self, TEST_CORP, test_org):
        # Arrange: Fixtures

        # Act: Import
        self.perform_group_import(TEST_CORP, test_org)

        # Assert: Check configuration and verify that no hidden units were created
        assert not test_org.importservice.hide_units_on_import
        assert not OrganizationalUnit.objects.filter(hidden=True).exists()
        assert OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_group_import_all_hidden(self, TEST_CORP, test_org, ldap_import_config):
        # Arrange
        ldap_import_config.hide_units_on_import = True
        ldap_import_config.save()

        # Act: Import
        self.perform_group_import(TEST_CORP, test_org)

        # Assert: Check configuration and verify that only hidden units were created
        assert test_org.importservice.hide_units_on_import
        assert OrganizationalUnit.objects.filter(hidden=True).exists()
        assert not OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_existing_ou_visible_new_hidden_group_import(
            self, TEST_CORP, test_org, ldap_import_config):
        # Arrange: Import once, change config and add a new entry
        self.perform_group_import(TEST_CORP, test_org)

        ldap_import_config.hide_units_on_import = True
        ldap_import_config.save()

        TEST_CORP.append(
            {
                "id": "1f111111-6174-6173-6361-6e6e99999999",
                "username": "Casper@the.ghost",
                "firstName": "Casper",
                "lastName": "The Ghost",
                "attributes": {
                    "LDAP_ENTRY_DN": [
                        "CN=Casper The Ghost,OU=Hide and seekers,O=Test Corp."
                        ],
                    "LDAP_ID": ["144a7466-6174-6173-6361-6d4109df074a"],
                    "group_dn": "CN=Hide and seekers group,O=Test Corp."
                    }
                }
        )

        # Act: Import again
        self.perform_group_import(TEST_CORP, test_org)

        # Assert: Verify existing units are still visible and the new one is hidden
        assert OrganizationalUnit.objects.filter(
            name="Hide and seekers group", hidden=True).exists()
        assert OrganizationalUnit.objects.filter(hidden=False).exists()

    def test_removal(self, TEST_CORP, test_org):
        """Removing a user from Keycloak's JSON output should also remove that
        user from the database."""
        self.perform_ou_import(TEST_CORP, test_org)

        thads = list(Account.objects.filter(first_name="Thad"))

        self.perform_ou_import(
            [
                tester
                for tester in TEST_CORP
                if tester.get("firstName") != "Thad"
            ],
            test_org
        )

        for thad in thads:
            with pytest.raises(Account.DoesNotExist):
                thad.refresh_from_db()

    def test_group_change_ou(self, TEST_CORP, test_org):
        """Changing the LDAP DN of a user in a group-based hierarchy should
        change their properties without affecting their positions."""
        self.perform_group_import(TEST_CORP, test_org)

        todds = list(Account.objects.filter(first_name="Todd"))

        for tester in TEST_CORP:
            if tester.get("firstName") == "Todd":
                tester["attributes"]["LDAP_ENTRY_DN"] = [
                        f"CN=Todd {tester['lastName']},"
                        "OU=Experimenters,O=Test Corp."]

        self.perform_group_import(TEST_CORP, test_org)

        for todd in todds:
            todd.refresh_from_db()
            assert "OU=Experimenters" in todd.distinguished_name, "DN did not change"

    def test_change_group(self, TEST_CORP, test_org):
        """It should be possible to move a user from one group to another."""
        self.perform_group_import(TEST_CORP, test_org)

        teds = list(Account.objects.filter(first_name="Ted"))

        for ted in teds:
            ted.units.get(imported_id="CN=Group 2,O=Test Corp.")
            with pytest.raises(OrganizationalUnit.DoesNotExist):
                ted.units.get(imported_id="CN=Group 1,O=Test Corp.")

        for tester in TEST_CORP:
            if tester.get("firstName") == "Ted":
                tester["attributes"]["group_dn"] = "CN=Group 1,O=Test Corp."

        self.perform_group_import(TEST_CORP, test_org)

        for ted in teds:
            ted.refresh_from_db()
            ted.units.get(imported_id="CN=Group 1,O=Test Corp.")
            with pytest.raises(OrganizationalUnit.DoesNotExist):
                ted.units.get(imported_id="CN=Group 2,O=Test Corp.")

    def test_remove_ou(self, TEST_CORP, test_org):
        """Removing every user from a group or organisational unit should
        remove its representation in the database."""
        self.perform_group_import(TEST_CORP, test_org)

        OrganizationalUnit.objects.get(imported_id="CN=Group 2,O=Test Corp.")

        for tester in TEST_CORP:
            if tester["attributes"]["group_dn"] == "CN=Group 2,O=Test Corp.":
                tester["attributes"]["group_dn"] = None

        self.perform_group_import(TEST_CORP, test_org)

        with pytest.raises(OrganizationalUnit.DoesNotExist):
            OrganizationalUnit.objects.get(
                    imported_id="CN=Group 2,O=Test Corp.")

    def test_import_user_in_multiple_groups_should_only_get_one_email_alias(
            self, TEST_CORP_TWO, test_org):
        """ A user can be a member of multiple groups, but it is still only one
        user, and should result in only one email-alias (given that the user
        has an email attribute)"""
        self.perform_group_import(TEST_CORP_TWO, test_org)

        ursula_aliases = Alias.objects.filter(_value="ursulas@brevdue.dk")

        assert ursula_aliases.count() == 1, "Either duplicate or no email aliases for user created"

    def test_delete_user_relation_to_group(self, TEST_CORP_TWO, test_org):
        self.perform_group_import(TEST_CORP_TWO, test_org)

        ursula = TEST_CORP_TWO[0]
        account = Account.objects.get(uuid=ursula["id"])

        assert Position.objects.filter(
            account=account).count() == 2, "Position not correctly created"

        # Now only member of one group instead of two.
        TEST_CORP_TWO[0]["attributes"]["group_dn"] = None

        # Import again
        self.perform_group_import(TEST_CORP_TWO, test_org)

        assert Position.objects.filter(
            account=account).count() == 1, "Position not updated correctly"

        # The OU should still exist though, as there is still a user with a
        # connection to it.
        assert OrganizationalUnit.objects.filter(
            imported_id="CN=Group 1,O=Test Corp.").exists(), "OU doesn't exist but should"

        # Delete Ulrich from the TEST_CORP_TWO
        del TEST_CORP_TWO[2:3]

        # Import again
        self.perform_group_import(TEST_CORP_TWO, test_org)

        # The OU should now not exist as there is no user with a connection to
        # it.
        assert not OrganizationalUnit.objects.filter(
            imported_id="CN=Group 1,O=Test Corp.").exists(), "OU is not deleted"

    def test_property_update(self, TEST_CORP, test_org):
        """Changing a user's name should update the corresponding properties in
        the database."""
        self.perform_ou_import(TEST_CORP, test_org)

        for user in Account.objects.filter(organization=test_org):
            assert user.first_name != "Tadeusz", "premature or invalid property update(?)"

        for tester in TEST_CORP:
            try:
                # The hero of the Polish epic poem Pan Tadeusz, since you ask
                # (the first line of which is "O Lithuania, my homeland!")
                tester["firstName"] = "Tadeusz"
                tester["lastName"] = "Soplica"
            except ValueError:
                pass

        self.perform_ou_import(TEST_CORP, test_org)

        for user in Account.objects.filter(organization=test_org):
            assert (user.first_name, user.last_name) == (
                "Tadeusz", "Soplica"), "property update failed"

    def test_import_and_creation_of_managers(self, TEST_CORP, test_org):
        """It should be possible to add managers based on the Keycloak output."""

        importer = keycloak_actions.KeycloakImporter(None)
        importer.org = test_org
        importer.account_manager_positions = {
            TEST_CORP[0]["attributes"]["LDAP_ENTRY_DN"][0]: [TEST_CORP[0]["attributes"]["group_dn"]]
        }

        importer.perform_import_raw(
            TEST_CORP,
            keycloak_actions.keycloak_group_dn_selector,
            do_manager_import=True
        )

        # Get Ted Testsen
        account = Account.objects.get(uuid=TEST_CORP[0]["id"])

        # Get Group 1.
        unit = OrganizationalUnit.objects.get(imported_id=TEST_CORP[0]["attributes"]["group_dn"])

        manager = Position.managers.get(account=account, unit=unit)

        assert manager == account.positions.get(role="manager", unit=unit), "manager not imported"

    def test_empty_manager_update(self, TEST_CORP, test_org):
        """It should be possible to remove managers based on the Keycloak output.
        If there are none remotely, but local managers still exist, they should be deleted."""

        # Import, create manager Position for Ted Testsen
        importer = keycloak_actions.KeycloakImporter(None)
        importer.org = test_org
        importer.account_manager_positions = {
            TEST_CORP[0]["attributes"]["LDAP_ENTRY_DN"][0]: [TEST_CORP[0]["attributes"]["group_dn"]]
        }

        importer.perform_import_raw(
            TEST_CORP,
            keycloak_actions.keycloak_group_dn_selector,
            do_manager_import=True
        )

        # Import again, with no managers
        importer.reset()
        importer.perform_import_raw(
            TEST_CORP,
            keycloak_actions.keycloak_group_dn_selector,
            do_manager_import=True
        )

        # Get manager account
        account = Account.objects.get(uuid=TEST_CORP[0]["id"])
        unit = OrganizationalUnit.objects.get(imported_id=TEST_CORP[0]["attributes"]["group_dn"])

        assert Position.managers.filter(
            account=account, unit=unit).exists() is False, "manager not removed"

    def test_manager_of_group_without_members(self, TEST_CORP, test_org):
        """A managed group with no imported members should not abort the import."""

        # Arrange
        empty_group_dn = "CN=Empty Group,O=Test Corp."
        importer = keycloak_actions.KeycloakImporter(None)
        importer.org = test_org
        importer.account_manager_positions = {
            TEST_CORP[0]["attributes"]["LDAP_ENTRY_DN"][0]: [
                TEST_CORP[0]["attributes"]["group_dn"],
                empty_group_dn,
            ]
        }

        # Act
        importer.perform_import_raw(
            TEST_CORP,
            keycloak_actions.keycloak_group_dn_selector,
            do_manager_import=True
        )

        # Assert
        account = Account.objects.get(uuid=TEST_CORP[0]["id"])
        managers = Position.managers.filter(account=account)

        assert not OrganizationalUnit.objects.filter(imported_id=empty_group_dn).exists()
        assert managers.count() == 1, "expected exactly one manager position"
        assert managers.filter(
            unit__imported_id=TEST_CORP[0]["attributes"]["group_dn"]
        ).exists(), "manager position on the populated group not imported"

    def test_change_ou(self, TEST_CORP, test_org, basic_scanner, basic_scanstatus):
        """When a user is moved between ou's, they should still be imported as the same user.
        They shouldn't be deleted and recreated, as this also deletes CoveredAccounts etc."""
        self.perform_ou_import(TEST_CORP, test_org)

        ted = Account.objects.get(first_name="Ted")
        CoveredAccount.objects.create(
            account=ted,
            scanner=basic_scanner,
            scan_status=basic_scanstatus,
        )

        for tester in TEST_CORP:
            if tester.get("firstName") == "Ted":
                tester["attributes"]["LDAP_ENTRY_DN"] = ["CN=Ted Testsen,OU=TheUCorp,O=Test Corp."]

        self.perform_ou_import(TEST_CORP, test_org)
        ted = Account.objects.get(first_name="Ted")

        assert CoveredAccount.objects.filter(account=ted).exists()

    def test_deprecated_imported_id(self, TEST_CORP, test_org):
        """After migration organizations 0068, users that were imported with keycloak had their
        distinguished name (which was previously used as imported id) moved to the new field
        disinguished_name.
        When importing a user that doesn't match any Account on imported_id,
        check if any Account matches on dn. If it does, correctly set its imported id."""
        # Arrange
        ted_dict = TEST_CORP[0]
        ted = Account.objects.create(
            organization=test_org,
            imported_id=None,
            imported=True,
            distinguished_name=ted_dict['attributes']['LDAP_ENTRY_DN'][0],
        )

        # Act
        self.perform_ou_import(TEST_CORP, test_org)
        ted.refresh_from_db()

        # Assert
        assert ted.imported_id == ted_dict['attributes']['LDAP_ID'][0]

    def test_error_on_no_import(self, test_org):
        """When nothing is imported, an error should be raised"""
        with pytest.raises(LDAPNothingImportedWarning):
            self.perform_ou_import([], test_org)

    def test_account_moved_after_migration_but_before_reimport(self, TEST_CORP, test_org):
        """If a user has been moved after applying migration organizations_0068, but before
        reimporting, the import shouldn't break.
        If they haven't been removed from keycloak, it is possible to figure out the connection,
        between previous account and newly imported user, through the keycloak id that we save
        in `uuid`."""
        # Arrange
        ted_dict = TEST_CORP[0]
        ted = Account.objects.create(
            organization=test_org,
            imported_id=None,
            imported=True,
            distinguished_name="CN=Ted Testsen,OU=TheUCorp,O=Test Corp.",
            uuid=ted_dict['id'],
        )

        # Act
        self.perform_ou_import(TEST_CORP, test_org)
        ted.refresh_from_db()

        # Assert
        assert ted.imported_id == ted_dict['attributes']['LDAP_ID'][0]

    def test_account_moved_after_migration_and_deleted_from_keycloak(self, TEST_CORP, test_org):
        """If a user has been moved after applying migration organizations_0068, but before
        reimporting, the import shouldn't break.
        If they have been removed and recreated in keycloak in the meantime, we have no (stable)
        way of identifying the matchin account object, so we have no other option than to
        delete the old account and create a new one."""
        # Arrange
        ted_dict = TEST_CORP[0]
        Account.objects.create(
            organization=test_org,
            imported_id=None,
            imported=True,
            distinguished_name="CN=Ted Testsen,OU=TheUCorp,O=Test Corp.",
        )

        # The only account is deleted here, which the removal guard would otherwise stop
        LDAPConfig.objects.filter(organization=test_org).update(removal_guard=False)

        # Act
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert
        assert Account.objects.filter(username=ted_dict['username']).exists()

    def test_account_moved_after_migration_alias(self, TEST_CORP, test_org):
        """If a user has been moved after applying migration organizations_0068, but before
        reimporting, the import shouldn't break. Even if they have an alias."""
        # Arrange
        ted_dict = TEST_CORP[0]
        ted = Account.objects.create(
            organization=test_org,
            imported_id=None,
            imported=True,
            distinguished_name="CN=Ted Testsen,OU=TheUCorp,O=Test Corp.",
            uuid=ted_dict['id'],
        )
        Alias.objects.create(
            account=ted,
            imported=True,
            imported_id=ted.distinguished_name +
            keycloak_actions.ALIAS_TYPE_IMPORTED_ID_SUFFIX['email'],
            _alias_type="email",
            _value=ted_dict["email"],
            )

        # Act
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert
        assert Alias.objects.filter(
            account=Account.objects.get(username=ted_dict["username"]),
            _alias_type="email",
            _value=ted_dict["email"],
        ).exists()

    @pytest.mark.parametrize("recipient_type,expected", [
        (["4"], True),  # SharedMailbox
        (["34359738368"], True),  # RemoteSharedMailbox
        (["1"], False),  # UserMailbox
        (None, False),  # No Exchange recipient
    ])
    def test_shared_mailbox_import(self, TEST_CORP, test_org, recipient_type, expected):
        """Accounts should be marked as shared when their recipient type is a (remote) shared
        mailbox."""
        # Arrange
        ted_dict = TEST_CORP[0]
        if recipient_type is not None:
            ted_dict["attributes"]["msExchRecipientTypeDetails"] = recipient_type

        # Act
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert<
        assert Account.objects.get(uuid=ted_dict["id"]).is_shared is expected

    def test_preferred_language(self, TEST_CORP, test_org):
        """The user's language from LDAP is kept, and cleared when it goes (T20)."""
        ted_dict = TEST_CORP[0]
        ted_dict["attributes"]["preferredLanguage"] = ["en"]
        self.perform_ou_import(TEST_CORP, test_org)
        assert Account.objects.get(uuid=ted_dict["id"]).preferred_language == "en"
        del ted_dict["attributes"]["preferredLanguage"]
        self.perform_ou_import(TEST_CORP, test_org)
        assert Account.objects.get(uuid=ted_dict["id"]).preferred_language == ""

    def test_shared_mailbox_unshared_on_reimport(self, TEST_CORP, test_org):
        """An account that stops being a shared mailbox should be unmarked on the next
        import."""
        # Arrange
        ted_dict = TEST_CORP[0]
        ted_dict["attributes"]["msExchRecipientTypeDetails"] = ["4"]
        self.perform_ou_import(TEST_CORP, test_org)
        ted_dict["attributes"]["msExchRecipientTypeDetails"] = ["1"]

        # Act
        self.perform_ou_import(TEST_CORP, test_org)

        # Assert
        assert not Account.objects.get(uuid=ted_dict["id"]).is_shared


def many_users(count):
    """`count` users in two OUs, with an email address each."""
    return [{
        "id": f"00000000-0000-4000-8000-{n:012d}",
        "username": f"user{n}@test.invalid",
        "firstName": "User",
        "lastName": str(n),
        "email": f"user{n}@test.invalid",
        "attributes": {
            "LDAP_ENTRY_DN": [f"CN=User {n},OU=Team {n % 2},O=Test Corp."],
            "LDAP_ID": [f"10000000-0000-4000-8000-{n:012d}"],
        },
    } for n in range(count)]


@pytest.mark.django_db
class TestKeycloakImportQueries:
    """The import reads the organization once, not once per user (T6)."""

    def queries_for_second_import(self, org, users):
        for _ in range(2):
            importer = keycloak_actions.KeycloakImporter(None)
            importer.org = org
            with CaptureQueriesContext(connection) as queries:
                importer.perform_import_raw(users, keycloak_actions.keycloak_dn_selector)
        return len(queries)

    def test_query_count_does_not_grow_with_users(self, test_org):
        LDAPConfig.objects.create(
                organization=test_org, hide_units_on_import=False,
                last_modified=datetime.datetime(2025, 9, 2, 12, 0, 0,
                                                tzinfo=datetime.timezone.utc),
                _ldap_password="topsecret", search_scope=1)
        few = self.queries_for_second_import(test_org, many_users(5))
        Account.objects.filter(organization=test_org).delete()
        many = self.queries_for_second_import(test_org, many_users(40))
        assert many == few

    def test_existing_data_is_kept_on_a_second_import(self, test_org):
        LDAPConfig.objects.create(
                organization=test_org, hide_units_on_import=False,
                last_modified=datetime.datetime(2025, 9, 2, 12, 0, 0,
                                                tzinfo=datetime.timezone.utc),
                _ldap_password="topsecret", search_scope=1)
        users = many_users(6)
        self.queries_for_second_import(test_org, users)
        accounts = Account.objects.filter(organization=test_org)
        assert accounts.count() == 6
        assert Position.employees.filter(account__organization=test_org).count() == 6
        assert Alias.objects.filter(account__organization=test_org).count() == 6


@pytest.mark.django_db
class TestKeycloakSynchronise:
    """Routine imports only read changed users; a full read is remembered (T5)."""

    @pytest.fixture
    def config(self, test_org):
        from unittest.mock import MagicMock
        from os2datascanner.projects.admin.import_services.models import Realm
        from django.utils.timezone import now
        Realm.objects.create(realm_id=test_org.slug, organization=test_org,
                             last_modified=now())
        config = LDAPConfig.objects.create(
                organization=test_org, vendor="other", username_attribute="cn",
                rdn_attribute="cn", uuid_attribute="uidNumber",
                user_obj_classes="inetOrgPerson", connection_protocol="ldap://",
                connection_url="ldap-server:389", users_dn="ou=Test,dc=magenta,dc=test",
                search_scope=2, bind_dn="cn=admin,dc=magenta,dc=test",
                last_modified=now(), ldap_password="testMAG")
        caller = MagicMock()
        caller.post.return_value.json.return_value = {"added": 1, "removed": 0}
        return config, caller

    def sync(self, test_org, config, caller):
        from os2datascanner.projects.admin.import_services.models import Realm
        importer = keycloak_actions.KeycloakImporter(Realm.objects.get(organization=test_org))
        return importer.synchronise(config, caller)

    def test_first_import_is_full_and_remembered(self, test_org, config):
        config, caller = config
        assert self.sync(test_org, config, caller) is True
        assert caller.post.call_args.args[0].endswith("action=triggerFullSync")
        config.refresh_from_db()
        assert config.last_full_sync is not None

    def test_next_import_reads_changed_users(self, test_org, config):
        config, caller = config
        self.sync(test_org, config, caller)
        config.refresh_from_db()
        first = config.last_full_sync
        assert self.sync(test_org, config, caller) is False
        assert caller.post.call_args.args[0].endswith("action=triggerChangedUsersSync")
        config.refresh_from_db()
        assert config.last_full_sync == first

    def test_failed_sync_is_not_remembered(self, test_org, config):
        from requests import HTTPError
        config, caller = config
        caller.post.return_value.raise_for_status.side_effect = HTTPError("boom")
        with pytest.raises(HTTPError):
            self.sync(test_org, config, caller)
        config.refresh_from_db()
        assert config.last_full_sync is None
