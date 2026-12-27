"""Exercise the standalone Markdown recipes without Cloud credentials or network access. Needs Node 22.13+, bash and jq."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from build_llms_full import DOCS, inline_snippets
from docs_versions import BROWSER_USE_SDK as SDK


def check_typescript(code: str, module: bool = False) -> None:
    """Parse the code and, unless it is for an ES module project, reject top-level await."""
    assert module or not re.search(r"^(?=\S).*\bawait\b", code, re.M), "top-level await breaks CommonJS projects"
    parse = 'require("node:module").stripTypeScriptTypes(require("node:fs").readFileSync(0, "utf8"))'
    subprocess.run(["node", "-e", parse], input=code, text=True, check=True)


def recipes(page: str) -> str:
    source = (DOCS / page / "quickstart.mdx").read_text()
    humans, agents = inline_snippets(source).split('<Visibility for="agents">')
    assert "live_view=False, cloud_timeout=5" not in humans, page
    assert "BROWSER_USE_API_KEY" in agents, page
    if page != "cloud/browser":
        endpoints = {urlsplit(url).hostname for url in re.findall(r"https://[\w.-]+/api/v4/browsers", agents)}
        assert endpoints == {"api.browser-use.com", "api.eu.browser-use.com"}, page
    return check_syntax(page, agents)


def check_syntax(page: str, agents: str) -> str:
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
        elif kind == "text":
            pass
        elif kind == "bash":
            subprocess.run(["bash", "-n"], input=code, text=True, check=True)
        else:
            raise ValueError(f"{page}: no syntax check for {info!r}")
    return agents


library = recipes("open-source")
cloud = recipes("cloud")
short = recipes("cloud/browser")
browser = check_syntax("production-scripts", inline_snippets((DOCS / "cloud/browser/production-scripts.mdx").read_text()))
agent = recipes("cloud/agent")
for page in (library, cloud):
    first = re.findall(r"^```python[^\n]*\n(.*?)\n```$", page, re.M | re.S)[0]
    assert "from browser_use import Agent, Browser" in first and "browser_use_sdk" not in first
    assert "live_view=False" in first and "cloud_timeout=5" in first
    assert "is_done()" in first and 'title != "Example Domain"' in first
    assert "--python .venv/bin/python browser-use==" in page

assert "client.runs.cancel(run.id)" in agent and "wait_for_completion" in agent
assert "result.status.value" in agent and "Example Domain" in agent
# People see the short scripts first. The long scripts, which also confirm the stop, sit in closed rows below them.
SHORT = "minutes, then it stops itself"
BLOCK = re.compile(r"^```.*?^```\n", re.M | re.S)


def human_view(page: str) -> tuple[str, list[str]]:
    """The human part of a quickstart without its short scripts, and those scripts without fence and install comment."""
    source = (DOCS / page / "quickstart.mdx").read_text().split('<Visibility for="agents">')[0]
    scripts = [re.sub(r"^```.*\n(?:(?:#|//) \w+ install .*\n)?|```\n$", "", block) for block in BLOCK.findall(source) if SHORT in block]
    return BLOCK.sub(lambda block: "" if SHORT in block[0] else block[0], source), scripts


# The TypeScript examples must run in an existing CommonJS project without changing its module type.
(intro, intro_short), (human, human_short) = map(human_view, ("cloud", "cloud/browser"))
for source, count in ((intro, 3), (human, 2)):
    tabs = re.findall(r"^```typescript[^\n]*\n(.*?)\n```$|<<'TS'\n(.*?)\nTS$", source, re.M | re.S)
    assert len(tabs) == count and "type=module" not in source
    for tab in tabs:
        check_typescript("".join(tab))
assert "<QuickPlaywrightTest />" in human and "hostedPage" in browser
# The browser quickstart opens with one short script per language, and links the long ones.
assert "/cloud/browser/production-scripts)" in short and len(short) < 8_500, "keep the agent view of the browser quickstart short"
(short_python,), (short_node,) = (re.findall(rf"^```{kind}\n(.*?)\n```$", short, re.M | re.S) for kind in ("python", "ts"))
assert short.index(short_python) < short.index(short_node) < 3_000 - len(short_node), "both scripts must stay at the top of the page"
# People and agents get the same short scripts. Only the Playwright TypeScript one is not in the agent view, so it runs below.
assert intro_short == human_short and len(human_short) == 3, "keep the short scripts of both pages the same"
assert [human_short[0], human_short[2]] == [f"{short_python}\n", f"{short_node}\n"], "keep the short scripts the same for people and agents"
short_playwright = human_short[1]
check_typescript(short_playwright)
own_browser = [re.findall(r"^```python Browser Use · Python\n(?:# pip install [^\n]*\n)?(.*?)\n```$", (DOCS / page / "quickstart.mdx").read_text(), re.M | re.S)[0] for page in ("cloud", "cloud/browser")]
assert own_browser[0] == own_browser[1] and "live_view=False" in own_browser[0] and "cloud_timeout=5" in own_browser[0], "keep the short Browser Use script the same, capped and without its private live view URL"
# Every script that people see must at least parse. The hosted agent page installs an ES module project, so its await is fine.
for page in ("cloud", "cloud/browser", "cloud/agent", "open-source"):
    source = inline_snippets((DOCS / page / "quickstart.mdx").read_text()).split('<Visibility for="agents">')[0]
    for kind, code in re.findall(r"^```(python|typescript|ts|bash)\b[^\n]*\n(.*?)\n```$", source, re.M | re.S):
        if kind == "python":
            compile(code, page, "exec")
        elif kind == "bash":
            subprocess.run(["bash", "-n"], input=code, text=True, check=True)
        else:
            check_typescript(code, module=page == "cloud/agent")
assert all(block.count('"CDP connection failed"') == 1 for block in human_short), "hide the connection error"
# An existing Python project keeps its environment and Playwright version.
existing = browser.split("### Existing Python Playwright project")[1].split("\n### ")[0]
assert "<QuickPlaywrightPython />" in human
assert re.findall(r"(uv pip install|-m pip install|uv add) ([^`\n]+)", existing) == [
    ("uv pip install", f"--python .venv/bin/python browser-use-sdk=={SDK}"),
    ("-m pip install", f"browser-use-sdk=={SDK}"),
    ("uv add", f"browser-use-sdk=={SDK}"),
], "add only the SDK to an existing project"
assert re.findall(r"^```bash\n(.*?)\n```$", existing, re.M | re.S) == [f"uv pip install --python .venv/bin/python browser-use-sdk=={SDK}"]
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
    source = human_view(page)[0]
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
# Ctrl-C and SIGTERM at any step must stop the one browser once and exit 1, also when the create answers after the signal.
# A create refused with 429 is retried with the same key, but not after a signal or when Retry-After is over 10 seconds.
node_stub = """
const limits = process.env.LIMITED.split(" ").filter(Boolean);
if (process.env.RANDOM) {
  const timeout = setTimeout;
  Math.random = () => Number(process.env.RANDOM);
  globalThis.setTimeout = (callback, ms) => (console.error(`wait ${ms}`), timeout(callback, ms === 60_000 ? ms : 0));
}
const step = async (name) => {
  console.error(`step ${name}`);
  if (!process.env.AT.split(" ").includes(name)) return;
  process.kill(process.pid, process.env.SIGNAL);
  await new Promise((resolve) => setTimeout(resolve, 100));
  if (name !== "create" && name !== "stop") await new Promise(() => {});
};
const page = {goto: () => step("goto"), title: async () => (await step("title"), "Example Domain")};
const newPage = async () => (await step("newPage"), page);
const connect = async () => {
  await step("connect");
  return {newPage, contexts: () => [{newPage}], close: async () => {}, disconnect: async () => {}};
};
export const chromium = {connectOverCDP: connect};
export default {connect};
export class BrowserUse {
  constructor({maxRetries = 3}) {
    this.browsers = {
      create: async (body, {idempotencyKey = crypto.randomUUID()} = {}) => {
        const send = () => (console.error(`key ${idempotencyKey}`), step("create"));
        await send();
        const limit = limits.shift();
        const retryAfter = limit === "none" ? undefined : Number(limit);
        if (limit && process.env.AT === "backoff") setTimeout(step, 100, "backoff");
        if (limit && !maxRetries) throw Object.assign(Error("limited"), {statusCode: 429, retryAfter});
        if (limit) await new Promise((resolve) => setTimeout(resolve, 1000)).then(send);
        return {id: "b1", cdpUrl: "ws://SECRET-cdp"};
      },
      stop: async (id) => (await step("stop"), {status: id === "b1" && maxRetries ? "stopped" : "active"}),
    };
  }
}
"""
(node_script,) = [code for code in re.findall(r"^```js\n(.*?)\n```$", browser, re.M | re.S) if "checkTitle" in code]
with tempfile.TemporaryDirectory() as folder:
    Path(folder, "stub.mjs").write_text(node_stub)
    main = Path(folder, "main.mjs")
    main.write_text(re.sub(r'"(browser-use-sdk/v4|playwright-core|puppeteer-core)"', '"./stub.mjs"', node_script))
    for args in ([], ["puppeteer"]):
        steps = ("", "create", "connect", "newPage", "goto", "title", "stop", "create stop")
        for at, limited in (*((at, "") for at in steps), ("", "1"), ("", "11"), ("create", "1"), ("backoff", "1")):
            for signal in ("SIGINT", "SIGTERM") if at else ("",):
                env = {**os.environ, "AT": at, "SIGNAL": signal, "LIMITED": limited, "RANDOM": ""}
                run = subprocess.run(["node", main, *args], capture_output=True, text=True, timeout=30, env=env)
                case = (args, at, signal, limited, run)
                retried, refused = limited == "1" and not at, limited == "11" or bool(limited and at)
                assert run.returncode == (1 if at or refused else 0) and "SECRET" not in run.stdout + run.stderr, case
                assert run.stderr.count("step create\n") == 1 + retried and run.stderr.count("step stop\n") == 1 - refused, case
                keys = re.findall("^key (.*)$", run.stderr, re.M)
                assert len(keys) == 1 + retried and len(set(keys)) == 1 and len(keys[0]) == 36, case
                assert run.stdout == ("Example Domain\n" if at in ("", "stop") and not refused else ""), case
                assert "create" not in at or "step connect\n" not in run.stderr, case
    # Each retry waits for the longer of 1, 2, 4 seconds and Retry-After, plus up to 250 ms of jitter, 10 seconds at most. The fourth 429 is final.
    for limited, random, waits in (
        ("none none none", "0", [1000, 2000, 4000]),
        ("none none none none", "0.5", [1125, 2125, 4125]),
        ("0 5 3", "0.5", [1125, 5125, 4125]),
        ("9 10", "0.5", [9125, 10000]),
    ):
        env = {**os.environ, "AT": "", "LIMITED": limited, "RANDOM": random}
        run = subprocess.run(["node", main], capture_output=True, text=True, timeout=30, env=env)
        refused = len(limited.split()) == 4
        assert [float(ms) for ms in re.findall("^wait (.*)$", run.stderr, re.M) if ms != "60000"] == waits, (limited, run)
        assert run.returncode == refused and run.stderr.count("step create\n") == len(waits) + 1 and run.stderr.count("step stop\n") == 1 - refused, (limited, run)
        assert len(set(re.findall("^key (.*)$", run.stderr, re.M))) == 1, (limited, run)
# The short scripts stop the one browser once, whatever step fails, and never print the CDP URL.
python_stub = """
import os, types
URL = "ws://SECRET-cdp"
def step(name):
    print(f"step {name}")
    if os.environ["AT"] == name:
        raise RuntimeError(f"failed at {URL if name == 'connect' else name}")
def call(name, result=None):
    return lambda *args, **kwargs: (step(name), result)[1]
class Context:
    def __init__(self, value=None): self.value = value
    def __enter__(self): return self.value or self
    def __exit__(self, *error): return False
class BrowserUse(Context):
    browsers = types.SimpleNamespace(
        create=lambda *, timeout: (step("create"), types.SimpleNamespace(id="b1", cdp_url=URL))[1],
        stop=lambda id: (step(f"stop {id}"), types.SimpleNamespace(status=types.SimpleNamespace(value="stopped")))[1])
page = types.SimpleNamespace(goto=call("goto"), title=call("title", "Example Domain"))
browser = types.SimpleNamespace(contexts=[types.SimpleNamespace(new_page=call("newPage", page))])
sync_playwright = lambda: Context(types.SimpleNamespace(chromium=types.SimpleNamespace(connect_over_cdp=call("connect", browser))))
"""
short_node_stub = """
const url = "ws://SECRET-cdp";
const step = async (name, result) => {
  console.log(`step ${name}`);
  if (process.env.AT === name) throw Error(`failed at ${name === "connect" ? url : name}`);
  return result;
};
const page = {goto: () => step("goto"), title: () => step("title", "Example Domain")};
export const chromium = {connectOverCDP: (target) => target !== url ? Promise.reject(Error("wrong URL")) : step("connect", {contexts: () => [{newPage: () => step("newPage", page)}], close: async () => {}})};
export default {connect: ({browserWSEndpoint}) => browserWSEndpoint !== url ? Promise.reject(Error("wrong connect option")) : step("connect", {newPage: () => step("newPage", page), disconnect: async () => {}})};
export class BrowserUse {
  browsers = {create: ({timeout}) => step(timeout ? "create" : "create without timeout", {id: "b1", cdpUrl: url}), stop: (id) => step(`stop ${id}`, {status: "stopped"})};
}
"""
with tempfile.TemporaryDirectory() as folder:
    Path(folder, "stub.py").write_text(python_stub)
    Path(folder, "main.py").write_text(re.sub(r"^from (browser_use_sdk\.v4|playwright\.sync_api) ", "from stub ", short_python, flags=re.M))
    Path(folder, "stub.mjs").write_text(short_node_stub)
    Path(folder, "main.mts").write_text(re.sub(r'"(browser-use-sdk/v4|puppeteer-core)"', '"./stub.mjs"', short_node))
    Path(folder, "playwright.mts").write_text(re.sub(r'"(browser-use-sdk/v4|playwright-core)"', '"./stub.mjs"', short_playwright))
    for command in ([sys.executable, "main.py"], ["node", "--experimental-strip-types", "main.mts"], ["node", "--experimental-strip-types", "playwright.mts"]):
        for at in ("", "create", "connect", "newPage", "goto", "title"):
            run = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=30, env={**os.environ, "AT": at})
            case = (command, at, run)
            assert (run.returncode != 0) == bool(at) and "SECRET" not in run.stdout + run.stderr, case
            assert run.stdout.count("step create\n") == 1 and run.stdout.count("step stop b1") == (at != "create"), case
            assert run.stdout.endswith("stopped\n") == (at != "create") and ("Example Domain" in run.stdout) == (not at), case
# The curl recipe must not create without jq, must reuse its key on a retry and must keep the ID until the API confirms the stop of that browser.
# It must not print an API response: these can hold the CDP and live URLs.
curl_page = (DOCS / "cloud/browser/quickstart.mdx").read_text()
curl_start, curl_stop = re.search(r"^```bash curl\n(.*?)\n```$.*?^```bash\n(stop_browser\(\) .*?)\n```$", curl_page, re.M | re.S).groups()
assert curl_start.endswith("\nstart_browser") and curl_stop.endswith("\nstop_browser")
stub = r"""
curl() {
  case "$*" in
    *PATCH*browsers/b1\ *'{"action":"stop"}'*) echo "stop" >&3 ;;
    *) printf '%s\n' "$@" | grep Idempotency-Key >&3 ;;
  esac
  case "$*" in *"--fail -sS "*) ;; *) echo "curl without --fail -sS" >&3 ;; esac
  printf '%s' "$REPLY_BODY"
  [ "${REPLY_EXIT:-0}" = 0 ] || echo "curl: ($REPLY_EXIT) status" >&2
  return "${REPLY_EXIT:-0}"
}
exec 3>&1
unset BROWSER_SESSION_ID BROWSER_USE_CDP_URL BROWSER_CREATE_KEY
BROWSER_USE_API_KEY=SECRET-key
state() { echo "$1 $? ${BROWSER_SESSION_ID:-none}"; }
"""
created = '{"id":"b1","status":"active","cdpUrl":"SECRET-cdp","liveUrl":"SECRET-live"}'


def curl_run(script: str) -> tuple[list[str], list[str]]:
    outputs = []
    for shell in filter(shutil.which, ("bash", "zsh")):
        run = subprocess.run([shell, "-c", stub + script], capture_output=True, text=True, check=True)
        assert "SECRET" not in run.stdout + run.stderr, (shell, run)
        outputs.append((run.stdout.splitlines(), run.stderr.splitlines()))
    same = [([re.sub(r"[0-9a-f]{32}", "KEY", line) for line in out], err) for out, err in outputs]
    assert all(output == same[0] for output in same), outputs
    return outputs[0]


lines, errors = curl_run(f"""
jq() {{ return 127; }}
{curl_start}
state no-jq
unset -f jq
REPLY_BODY='{{"detail":"SECRET-detail"}}' REPLY_EXIT=22; start_browser; state failed
REPLY_BODY='<html>SECRET-html' REPLY_EXIT=0; start_browser; state malformed
REPLY_BODY='{{"id":"b1","cdpUrl":null,"liveUrl":"SECRET-live"}}'; start_browser; state restricted
start_browser; state second""")
assert lines[0] == "no-jq 1 none" and lines[1] == lines[3] == lines[5] != "Idempotency-Key: ", lines
assert [lines[2], lines[4], *lines[6:]] == ["failed 1 none", "malformed 1 none", "Browser b1", "restricted 1 b1", "second 1 b1"], lines
no_id = [
    "No browser ID received. Fix any error above, then run start_browser again in this shell.",
    "With a full-access EU key, first stop any new browser at https://cloud.eu.browser-use.com",
]
ticket = "No direct CDP URL. Get a one-use ticket for this browser or stop it."
assert errors == ["curl: (22) status", *no_id, *no_id, ticket, "Stop browser b1 first."], errors

stopped = created.replace("active", "stopped")
for body, code in (
    (created, 0),
    (stopped.replace("b1", "b2"), 0),
    ("<html>SECRET-html stopped", 0),
    (stopped[:-1], 0),
    ("null", 0),
    ("", 0),
    ('{"detail":"SECRET-detail"}', 22),
    ("", 52),
    (stopped, 18),
):
    lines, errors = curl_run(f"""
REPLY_BODY='{created}'; {curl_start}
REPLY_BODY='{body}' REPLY_EXIT={code}; {curl_stop}
state unconfirmed
start_browser; state second
REPLY_BODY='{stopped}' REPLY_EXIT=0
jq() {{ return 127; }}
stop_browser; state no-jq
unset -f jq
stop_browser; state retry
echo "cdp ${{BROWSER_USE_CDP_URL:-none}} key ${{BROWSER_CREATE_KEY:-none}}"
""")
    assert lines[1:] == [
        "Browser b1", "stop", "unconfirmed 1 b1", "second 1 b1", "stop", "no-jq 1 b1",
        "stop", "Stopped browser b1", "retry 0 none", "cdp none key none",
    ], (body, code, lines)  # fmt: skip
    unconfirmed = [
        "Stop not confirmed for browser b1. Run stop_browser again, or stop it in the dashboard:",
        "US https://cloud.browser-use.com or EU https://cloud.eu.browser-use.com",
    ]
    status = [f"curl: ({code}) status"] if code else []
    assert errors[: len(status) + 3] == [*status, *unconfirmed, "Stop browser b1 first."] and errors[-2:] == unconfirmed, (body, code, errors)
print("Checked all four standalone quickstarts and the curl recipe")
