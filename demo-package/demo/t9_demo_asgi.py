# T9 demo only: the admin app, with Entra replaced by the made-up directory in
# t9_fake.py, so the new pages can be tried on the test VM. Never deployed.
import os

from os2datascanner.projects.admin.asgi import application  # noqa: F401 (sets Django up)
from os2datascanner.projects.admin.import_services import msgraph_preview
from os2datascanner.projects.admin.import_services.views import (
        msgraph_scope_forms, msgraph_scope_views)
import t9_fake


def fake_directory(grant, session):
    return t9_fake.directory_for(int(os.environ.get("DEMO_STAGE", "2")))


for module in (msgraph_preview, msgraph_scope_forms, msgraph_scope_views):
    module.directory_for = fake_directory
