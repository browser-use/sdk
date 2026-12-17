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
print("Checked all four standalone quickstarts")
