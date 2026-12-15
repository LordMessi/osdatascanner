# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from .org_views import OrganizationListView, AddOrganizationView, UpdateOrganizationView, DeleteOrganizationView, OrganizationDeletionBlocked  # noqa
from .orgunit_views import OrganizationalUnitListView, OrganizationalUnitEditVisibility  # noqa
from .account_views import AccountDetailView, AccountListView, AliasCreateView, AliasDeleteView, ManagerDropdownView, DPODropdownView, OrgDPODropdownView, ManageSharedAccountListView, ManageSharedAccessView  # noqa
from .keycloak_sso_views import SSOCreateView, SSOUpdateView, SSOErrorView  # noqa
from .grants_meta_views import GrantListView, GrantRedirectUpdateView  # noqa
from .ews_views import EWSGrantCreateView, EWSGrantUpdateView  # noqa
from .googleapi_views import GoogleApiGrantCreateView, GoogleApiGrantUpdateView  # noqa
from .msgraph_views import MSGraphGrantRequestView, MSGraphGrantReceptionView, MSGraphGrantCreateView, MSGraphGrantUpdateView  # noqa
from .smb_views import SMBGrantCreateView, SMBGrantUpdateView  # noqa
from .admin_sign_in_views import AdminSignInView, GroupMappingUpdateView, GroupMappingDeleteView  # noqa
from .entra_sign_in_views import (AdminLoginView, EntraSignInStartView, EntraSignInCallbackView,  # noqa
                                  ADSignInStartView, ADSignInCallbackView)  # noqa
from .language_views import OrganizationLanguageView  # noqa
from .direct_permission_views import DirectPermissionsView  # noqa
from .person_views import PeopleSearchView, PersonPhotoView, PersonView  # noqa
