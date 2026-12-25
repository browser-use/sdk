"""Exercise the standalone Markdown recipes without Cloud credentials or network access."""

import re
import subprocess
from urllib.parse import urlsplit

from build_llms_full import DOCS, inline_snippets


def recipes(page: str) -> str:
    source = (DOCS / page / "quickstart.mdx").read_text()
    humans, agents = inline_snippets(source).split('<Visibility for="agents">')
    assert "live_view=False, cloud_timeout=5" not in humans, page
    assert "BROWSER_USE_API_KEY" in agents, page
    endpoints = {urlsplit(url).hostname for url in re.findall(r"https://[\w.-]+/api/v4/browsers", agents)}
    assert endpoints == {"api.browser-use.com", "api.eu.browser-use.com"}, page
    assert "<Quick" not in agents, page
    blocks = re.findall(r"^```([^\n]*)\n(.*?)\n```$", agents, re.M | re.S)
    assert blocks and len(blocks) * 2 == agents.count("```"), page
    for info, code in blocks:
        kind = info.split()[0] if info.strip() else ""
        if kind == "python":
            compile(code, page, "exec")
        elif kind == "js":
            subprocess.run(["node", "--input-type=module", "--check"], input=code, text=True, check=True)
        elif kind == "bash":
            subprocess.run(["bash", "-n"], input=code, text=True, check=True)
        else:
            raise ValueError(f"{page}: no syntax check for {info!r}")
    return agents


library = recipes("open-source")
cloud = recipes("cloud")
browser = recipes("cloud/browser")
agent = recipes("cloud/agent")
for page in (library, cloud, browser):
    first = re.findall(r"^```python[^\n]*\n(.*?)\n```$", page, re.M | re.S)[0]
    assert "from browser_use import Agent, Browser" in first and "browser_use_sdk" not in first
    assert "live_view=False" in first and "cloud_timeout=5" in first
    assert "is_done()" in first and 'title != "Example Domain"' in first
    assert "--python .venv/bin/python browser-use==" in page

assert "finally:\n        client.browsers.stop(session.id)" in browser
assert "finally {\n  await client.browsers.stop(session.id)" in browser
assert "client.runs.cancel(run.id)" in agent and "wait_for_completion" in agent
assert "result.status.value" in agent and "Example Domain" in agent
# The curl recipe must keep the browser ID when cdpUrl is null and reuse its key after a lost answer.
curl_recipe = re.search(r"^```bash curl\n(.*?)\n```$", (DOCS / "cloud/browser/quickstart.mdx").read_text(), re.M | re.S)[1]
stub = '''
curl() {
  printf '%s\\n' "$@" | grep Idempotency-Key >&3
  [ -n "${LOST:-}" ] || printf '{"id":"b1","cdpUrl":null}'
  [ -z "${LOST:-}" ]
}
exec 3>&1 2>/dev/null
unset BROWSER_SESSION_ID BROWSER_CREATE_KEY
'''
script = stub + "LOST=1\n" + curl_recipe + '\nLOST=\nstart_browser\nstart_browser\necho "saved $BROWSER_SESSION_ID"'
lines = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.splitlines()
assert len(lines) == 4 and lines[0] == lines[1] != "Idempotency-Key: " and lines[2:] == ["Browser b1", "saved b1"], lines
print("Checked all four standalone quickstarts and the curl recipe")
