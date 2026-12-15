# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The icon font only has the icons listed in icons.json; any other name is
shown as its raw text (see docs/frontend/icons.md)."""

import json
import re
from pathlib import Path

PROJECTS = Path(__file__).resolve().parents[3]
ICON = re.compile(r'class="[^"]*material-symbols[^"]*"[^>]*>\s*([a-z_0-9]+)\s*<')


def test_templates_only_use_icons_in_the_font():
    manifest = PROJECTS / "static" / "fonts" / "materialsymbols" / "icons.json"
    icons = set(json.loads(manifest.read_text(encoding="utf-8"))["icons"])
    missing = {(str(path.relative_to(PROJECTS)), name)
               for path in PROJECTS.glob("**/templates/**/*.html")
               for name in ICON.findall(path.read_text(encoding="utf-8"))
               if name not in icons}
    assert not missing, f"add these to icons.json and run compileicons: {sorted(missing)}"
