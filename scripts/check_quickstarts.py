"""Exercise the standalone Markdown recipes without Cloud credentials or network access. Needs Node 22.13+, bash and jq."""

import re
import subprocess
from urllib.parse import urlsplit

from build_llms_full import DOCS, inline_snippets


def check_typescript(code: str) -> None:
    """Parse the code and reject top-level await, which fails in a CommonJS project."""
    assert not re.search(r"^(?=\S).*\bawait\b", code, re.M), "top-level await breaks CommonJS projects"
    parse = 'require("node:module").stripTypeScriptTypes(require("node:fs").readFileSync(0, "utf8"))'
    subprocess.run(["node", "-e", parse], input=code, text=True, check=True)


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
        elif kind == "ts":
            check_typescript(code)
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

assert "client.runs.cancel(run.id)" in agent and "wait_for_completion" in agent
assert "result.status.value" in agent and "Example Domain" in agent
# The TypeScript examples must run in an existing CommonJS project without changing its module type.
intro, human = ((DOCS / page / "quickstart.mdx").read_text().split('<Visibility for="agents">')[0] for page in ("cloud", "cloud/browser"))
for source, count in ((intro, 3), (human, 2)):
    tabs = re.findall(r"^```typescript[^\n]*\n(.*?)\n```$|<<'TS'\n(.*?)\nTS$", source, re.M | re.S)
    assert len(tabs) == count and "type=module" not in source
    for tab in tabs:
        check_typescript("".join(tab))
assert "<QuickPlaywrightTest />" in human and "hostedPage" in browser
# An existing Python project keeps its environment and Playwright version.
existing = browser.split("### Existing Python Playwright project")[1].split("\n### ")[0]
assert "<QuickPlaywrightPython />" in human
assert re.findall(r"(uv pip install|-m pip install|uv add) ([^`\n]+)", existing) == [
    ("uv pip install", "--python .venv/bin/python browser-use-sdk==3.15.0"),
    ("-m pip install", "browser-use-sdk==3.15.0"),
    ("uv add", "browser-use-sdk==3.15.0"),
], "add only the SDK to an existing project"
assert re.findall(r"^```bash\n(.*?)\n```$", existing, re.M | re.S) == ["uv pip install --python .venv/bin/python browser-use-sdk==3.15.0"]
# The TypeScript check must start one browser, whatever the project count or CI retries, and confirm the stop.
hosted = browser.split("### Existing TypeScript Playwright project")[1].split("\n## ")[0]
# List first. An empty --project runs a single unnamed project and is refused when projects have names.
assert re.findall(r"^```bash\n(.*?)\n```$", hosted, re.M | re.S) == [
    "npx playwright test browser-use-hosted.spec.ts --list --repeat-each=1 --no-deps",
    'npx playwright test browser-use-hosted.spec.ts --project="" --retries=0 --repeat-each=1 --no-deps',
]
assert hosted.index("starts its own browser") < hosted.index("```bash") < hosted.index("If two lines have the same `[name]`, or more than one has none, stop here") < hosted.index("--project=") and 'stopped?.status !== "stopped"' in hosted
owner = re.search(r"^  hostedCdpUrl: \[.*?^  \}, \{ timeout: 60_000 \}\],", hosted, re.M | re.S)
# The fixture that stops the browser must not wait for Chrome: a hung connect, newPage or close would skip the stop.
assert owner and "browsers.stop(" in owner[0].partition("} finally {")[2] and not re.search(r"connectOverCDP|newPage|\.close\(", owner[0]) and not re.search(r"^(?!\s*//).*\.close\(", hosted, re.M)
# Playwright and Puppeteer print the CDP URL, which can hold a token, when they fail to connect.
for page, count in (("cloud/browser", 3), ("cloud", 5)):
    source = (DOCS / page / "quickstart.mdx").read_text().split('<Visibility for="agents">')[0]
    blocks = re.findall(r"^```.*?^```$", source, re.M | re.S)
    connecting = [block for block in blocks if re.search(r"connect_over_cdp|connectOverCDP|puppeteer\.connect", block)]
    assert len(connecting) == count, page
    assert all(block.count("CDP connection failed: ") == 1 for block in connecting), f"{page}: hide the connection error"
# Playwright's newPage and title have no timeout: one deadline must cover them so the stop always runs.
deadline = r"asyncio\.wait_for\(read_title\(.*\), 60\)$|Promise\.race\(\[\n +(?:readTitle|checkTitle)\(.*\),\n.*\n.*, 60_000\)\.unref\(\)\),$"
for source, count in ((intro, 4), (human, 2), (browser, 3)):
    scripts = [block for block in re.findall(r"^```.*?^```$", source, re.M | re.S) if "browsers.create(" in block and re.search(r"chromium", block) and "base.extend" not in block]
    assert len(scripts) == count and all(re.search(deadline, block, re.M) and "browsers.stop(session.id)" in block.rpartition("finally")[2] for block in scripts), "a frozen Chrome must not block the stop"
# A stop that fails or leaves the browser active must exit nonzero, name the browser and hide the raw error.
confirm = {
    "python": r"finally:\n( +)try:\n +status = \(?(?:await )?client\.browsers\.stop\(session\.id\)\)?\.status\.value\n +except Exception:\n +status = \"unknown\"\n\1if status != \"stopped\":\n +raise RuntimeError\(f\"Stop not confirmed for browser \{session\.id\} ",
    "js": r"finally \{\n +const status = await client\.browsers\.stop\(session\.id\)\.then\(\(browser\) => browser\.status\)\.catch\(\(\) => \"unknown\"\);\n +if \(status !== \"stopped\"\) \{\n +console\.error\(`Stop not confirmed for browser \$\{session\.id\} .*\n +process\.exitCode = 1;",
}
for source, count in ((intro, 5), (human, 4), (browser, 3)):
    scripts = [block for block in re.findall(r"^```.*?^```$", source, re.M | re.S) if "browsers.create(" in block and "base.extend" not in block]
    assert len(scripts) == count and all(re.search(confirm["js" if "const session" in block else "python"], block) for block in scripts), "confirm the stop"
# The curl recipe must not create without jq, show an API error, reuse its key on a retry and keep the ID when cdpUrl is null.
curl_recipe = re.search(r"^```bash curl\n(.*?)\n```$", (DOCS / "cloud/browser/quickstart.mdx").read_text(), re.M | re.S)[1]
stub = '''
curl() {
  printf '%s\\n' "$@" | grep Idempotency-Key >&3
  if [ -n "${FAIL:-}" ]; then echo "API detail"; return 22; fi
  printf '{"id":"b1","cdpUrl":null}'
}
jq() { return 127; }
exec 3>&1
unset BROWSER_SESSION_ID BROWSER_CREATE_KEY
'''
assert curl_recipe.endswith("\nstart_browser")
script = stub + curl_recipe + '''
unset -f jq
FAIL=1; start_browser
FAIL=; start_browser
start_browser
echo "saved $BROWSER_SESSION_ID"'''
run = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
lines = run.stdout.splitlines()
assert len(lines) == 4 and lines[0] == lines[1] != "Idempotency-Key: " and lines[2:] == ["Browser b1", "saved b1"], lines
assert "API detail" in run.stderr, run.stderr
print("Checked all four standalone quickstarts and the curl recipe")
