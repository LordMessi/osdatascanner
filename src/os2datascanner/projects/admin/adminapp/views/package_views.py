# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The installed packages (language packs and scanning packs), and importing, testing,
exporting and trying them (T42). Only for superusers: packages change the whole installation.
See os2datascanner.projects.packs and adminapp.pack_import."""

import io
import re
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils.safestring import mark_safe
from django.views import View
from django.views.generic import TemplateView

from os2datascanner import __version__
from os2datascanner.projects import language_packs
from os2datascanner.projects.pack_files import PackError
from os2datascanner.projects.packs import KINDS, all_statuses

from ...audit.context import actor_for_request
from .. import pack_import, pack_preview
from ..models.scan_packs import PendingPack


class SuperuserMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser


def _kind(key):
    kind = next((k for k in KINDS if k.key == key), None)
    if kind is None:
        raise Http404
    return kind


class PackageListView(SuperuserMixin, TemplateView):
    template_name = "packages/package_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_tab"] = "packages"
        context["statuses"] = all_statuses(settings)
        context["osds_version"] = __version__
        context["restart"] = language_packs.restart_status(settings)
        return context


class PackImportView(SuperuserMixin, TemplateView):
    """Upload a pack file: it is tested, nothing is installed yet."""
    template_name = "packages/pack_import.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_tab"] = "packages"
        context["kind"] = _kind(self.kwargs["kind"])
        context["max_mb"] = pack_import.MAX_UPLOAD[self.kwargs["kind"]] // (1024 * 1024)
        return context

    def post(self, request, *args, **kwargs):
        kind = _kind(kwargs["kind"]).key
        upload = request.FILES.get("file")
        if not upload:
            return self.render_to_response(self.get_context_data(error="no_file"))
        if upload.size > pack_import.MAX_UPLOAD[kind]:
            return self.render_to_response(self.get_context_data(error="too_large"))
        try:
            pending = pack_import.test(kind, upload.read(), upload.name, request.user,
                                       actor_for_request(request))
        except PackError as e:
            return self.render_to_response(self.get_context_data(error_text=str(e)))
        return redirect("pack_test", pk=pending.pk)


class PackTestView(SuperuserMixin, TemplateView):
    """The test report of an uploaded file, and its import under a chosen name."""
    template_name = "packages/pack_test.html"

    def get_pending(self):
        return get_object_or_404(PendingPack, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        pending = self.get_pending()
        report = pending.report
        context.update({
            "active_tab": "packages", "pending": pending, "report": report,
            "kind": _kind(pending.kind),
            "name": kwargs.get("name") or (report.get("upgrade") or {}).get("name")
            or report.get("name", ""),
        })
        return context

    def post(self, request, *args, **kwargs):
        pending = self.get_pending()
        name = request.POST.get("name", "")
        accept = request.POST.get("accept_overlap") == "on"
        try:
            pack_import.import_pending(pending, name, accept, actor_for_request(request))
        except PackError as e:
            return self.render_to_response(self.get_context_data(
                    import_error=str(e), name=name, accept_overlap=accept))
        return redirect(f"{_packages_url()}?imported={pending.kind}")


def _packages_url():
    from django.urls import reverse
    return reverse("packages")


class PackExportView(SuperuserMixin, View):
    def get(self, request, kind, identifier):
        _kind(kind)
        try:
            file_name, data = pack_import.export(kind, identifier, actor_for_request(request))
        except PackError as e:
            raise Http404(str(e)) from e
        response = HttpResponse(data, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{file_name}"'
        return response


class PackPreviewView(SuperuserMixin, TemplateView):
    """Try a text against the scanning packs, or look a text up in the language packs. The
    text is never stored or logged; the audit log only says that it was done."""
    template_name = "packages/pack_preview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        kind = _kind(self.kwargs["kind"])
        pending_pk = self.request.GET.get("pending") or self.request.POST.get("pending")
        pending = PendingPack.objects.filter(pk=pending_pk, kind=kind.key).first() \
            if pending_pk and str(pending_pk).isdigit() else None
        context.update({"active_tab": "packages", "kind": kind,
                        "pending": pending if pending and pending.passed else None})
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        text = request.POST.get("text", "")[:pack_preview.MAX_TEXT]
        context["text"] = text
        if text.strip():
            kind = context["kind"].key
            if kind == "scan":
                results = pack_preview.try_scan_packs(text, context["pending"])
                context["results"] = results
                context["found"] = [r for r in results if r.found]
            else:
                context["translations"] = pack_preview.look_up_translations(
                        text, getattr(settings, "LANGUAGE_PACK_DIR", "") or "",
                        context["pending"])
            pack_import._record(f"{kind}_pack.previewed", actor_for_request(request),
                                (f"{kind}_pack", "", ""), {"characters": len(text)})
        return self.render_to_response(context)


# How pack files work, and example pack sources to start from (T49)
EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "pack_examples"
DOCS_URL = "https://github.com/LordMessi/osdatascanner/blob/main/docs/"
EXAMPLES = {"scan": ("scanning", "example-scanning-pack-source.zip"),
            "language": ("language", "example-language-pack-source.zip")}


class PackDocsView(SuperuserMixin, TemplateView):
    """docs/pack-files.md, shown in the admin. The page is rendered without raw HTML, so the
    file can only add text, tables, lists and code."""

    template_name = "packages/pack_docs.html"

    def get_context_data(self, **kwargs):
        from markdown_it import MarkdownIt

        context = super().get_context_data(**kwargs)
        text = (EXAMPLES_DIR / "pack-files.md").read_text(encoding="utf-8")
        renderer = MarkdownIt("commonmark", {"html": False}).enable("table")
        html = renderer.render(text)
        # Links to the other documentation pages go to the published repository
        html = re.sub(r'href="([a-z0-9-]+\.md)(#[a-z0-9-]*)?"',
                      lambda m: f'href="{DOCS_URL}{m.group(1)}{m.group(2) or ""}"', html)
        context["document"] = mark_safe(html)  # nosec: raw HTML is off in the renderer
        return context


class PackExampleView(SuperuserMixin, View):
    """An example pack's source folder as a zip file. It is not a pack: it must be built and
    signed before it can be imported."""

    def get(self, request, kind):
        if kind not in EXAMPLES:
            raise Http404()
        folder, file_name = EXAMPLES[kind]
        root = EXAMPLES_DIR / folder
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(root).as_posix())
        response = HttpResponse(buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{file_name}"'
        return response
