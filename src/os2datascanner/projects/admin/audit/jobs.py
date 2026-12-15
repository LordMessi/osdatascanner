# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Audits the start and end of import jobs, and makes the running job the
actor for everything it changes."""

from contextlib import contextmanager
from operator import attrgetter

import structlog
from django.db import transaction

from .context import acting_as
from .recorder import Actor, Target, record

logger = structlog.get_logger("audit")


def is_import_job(job) -> bool:
    from ..import_services.models import (
            GoogleWorkspaceImportJob, LDAPImportJob, MSGraphImportJob, OS2moImportJob)
    return isinstance(job, (GoogleWorkspaceImportJob, LDAPImportJob,
                            MSGraphImportJob, OS2moImportJob))


def _organization(job):
    path = getattr(job, "organization_path", None)
    if not path:
        return None
    try:
        return attrgetter(path.replace("__", "."))(job)
    except AttributeError:
        return None


def _record(job, action, **context):
    with transaction.atomic():
        record(action, actor=Actor.for_import_job(job),
               organization=_organization(job),
               target=Target("import_job", str(job.pk), job.job_label),
               import_job=job.pk, context=context)


@contextmanager
def audited_job(job):
    """Runs the body as the given job. For import jobs, also records
    import.started before the body (which fails the job if it can't be
    recorded, as nothing it changed could be audited anyway)."""
    if not is_import_job(job):
        yield
        return

    _record(job, "import.started", job_type=type(job).__name__)
    with acting_as(Actor.for_import_job(job), import_job=job.pk):
        yield


def job_ended(job):
    """Records how an import job ended. The job has already ended by then, so
    a failure to record it is logged rather than raised: it mustn't stop the
    job runner from going on to the next job."""
    if not is_import_job(job):
        return
    try:
        _record(job, f"import.{job.exec_state.value}", job_type=type(job).__name__)
    except Exception:
        logger.exception("couldn't record the end of an import job", job=str(job.pk))
