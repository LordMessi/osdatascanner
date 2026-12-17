# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.urls import path

from . import client_views, role_views, views

urlpatterns = [
    path(
            "background_job/<uuid:pk>/status",
            views.render_background_job_status_widget,
            name="background_job_status_widget"),
    path(
            "background_job/<uuid:pk>/cancel",
            views.cancel_background_job,
            name="background_job_cancel"),
    path("roles/", role_views.RoleListView.as_view(), name="role-list"),
    path("roles/add/", role_views.RoleFormView.as_view(), name="role-add"),
    path("roles/<int:pk>/", role_views.RoleFormView.as_view(), name="role-edit"),
    path("roles/<int:pk>/delete/", role_views.RoleDeleteView.as_view(), name="role-delete"),
    path("customers/", client_views.ClientListView.as_view(), name="client-list"),
    path("customers/add/", client_views.ClientFormView.as_view(), name="client-add"),
    path("customers/<uuid:pk>/", client_views.ClientFormView.as_view(), name="client-edit"),
    path("customers/<uuid:pk>/delete/", client_views.ClientDeleteView.as_view(),
         name="client-delete"),
]
