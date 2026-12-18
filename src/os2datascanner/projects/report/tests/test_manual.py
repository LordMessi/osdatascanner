"""The Help page (T63): screenshots in the user's look and language (Danish, else English), a
light and a dark one, and every screenshot it names is in the static files."""
import re
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import translation

from .test_owner_status import drizzt, waterdeep  # noqa: F401 (fixtures)

STATIC = Path(__file__).resolve().parents[2] / "static"


def shots(page):
    """The screenshots a page shows, without the hash the static files storage adds."""
    found = re.findall(r'src="/static/(manualimages/help/[^"]+)"', page)
    return [re.sub(r"\.[0-9a-f]{12}(\.webp)$", r"\1", path) for path in found]


@pytest.mark.django_db
class TestManual:

    def get(self, client, account, language="da"):
        client.force_login(account.user)
        with translation.override(language):
            client.cookies["django_language"] = language
            return client.get(reverse("guide")).content.decode()

    def test_classic_look_in_danish(self, client, drizzt):  # noqa: F811
        found = shots(self.get(client, drizzt))
        assert found and all("_classic_" in s and s.endswith("_da.webp") for s in found)
        assert any("_light_" in s for s in found) and any("_dark_" in s for s in found)

    def test_clear_look(self, client, drizzt, waterdeep):  # noqa: F811
        waterdeep.report_theme = "clear"
        waterdeep.save()
        found = shots(self.get(client, drizzt))
        assert found and all("_clear_" in s for s in found)

    def test_every_named_screenshot_exists(self, client, drizzt, waterdeep):  # noqa: F811
        for theme in ("classic", "clear"):
            waterdeep.report_theme = theme
            waterdeep.save()
            for language in ("da", "en"):
                for path in shots(self.get(client, drizzt, language)):
                    assert (STATIC / path).is_file(), path

    def test_sections_follow_access(self, client, drizzt):  # noqa: F811
        page = self.get(client, drizzt, "en")
        assert 'id="start_page"' in page and 'id="results"' in page
        assert 'id="withheld"' not in page and 'id="dpo_overview"' not in page

    def test_other_languages_get_english_screenshots(self, rf, drizzt):  # noqa: F811
        from ..reportapp.views.manual_views import ManualMainView
        request = rf.get("/help/")
        request.user = drizzt.user
        view = ManualMainView()
        view.setup(request)
        for language, expected in (("da", "da"), ("de", "en"), ("tr", "en"), ("en", "en")):
            with translation.override(language):
                assert view.get_context_data()["shot_lang"] == expected

    def test_on_the_shared_page_frame(self, client, drizzt, waterdeep):  # noqa: F811
        waterdeep.report_theme = "clear"
        waterdeep.save()
        page = self.get(client, drizzt)
        # A whole page, with its scripts after the content, and the menu in the "Klar" look
        assert page.lstrip().lower().startswith("<!doctype html>")
        assert page.index('class="manual"') < page.index("js/modals/snackBars")
        assert 'id="sidemenu"' in page
