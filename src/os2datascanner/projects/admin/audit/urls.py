# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.urls import path

from .views import (
        AuditEventDetailView, AuditEventExportView, AuditEventListView,
        RetentionDetailView, RetentionListView)

urlpatterns = [
    path('', AuditEventListView.as_view(), name='audit-list'),
    path('export/', AuditEventExportView.as_view(), name='audit-export'),
    path('<uuid:pk>/', AuditEventDetailView.as_view(), name='audit-detail'),
    path('retention/', RetentionListView.as_view(), name='audit-retention'),
    path('retention/<str:scope>/', RetentionDetailView.as_view(),
         name='audit-retention-detail'),
]
