"""Every data-* hook a template uses has its handler in app.js."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1] / "art_frames"
NOT_FOR_APP_JS = {"data-dayframe-ready"}  # the renderer waits for it


def test_every_template_hook_is_handled_by_app_js():
    script = (ROOT / "static" / "app.js").read_text()
    hooks = set()
    for template in (ROOT / "templates").glob("*.html"):
        hooks |= set(re.findall(r"\b(data-[a-z][a-z0-9-]*)", template.read_text()))

    def handled(hook):
        name = re.sub(r"-([a-z0-9])", lambda match: match.group(1).upper(), hook[5:])
        return hook in script or name in script

    assert hooks - NOT_FOR_APP_JS
    assert sorted(hook for hook in hooks - NOT_FOR_APP_JS if not handled(hook)) == []


def test_app_js_calls_no_api_that_needs_https():
    # Most people open Art Frames at a plain http:// address on their network. There, browsers do not
    # define crypto.randomUUID, so a call throws and the button does nothing (issue #9).
    script = (ROOT / "static" / "app.js").read_text()
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("//"))
    assert "randomUUID" not in code
