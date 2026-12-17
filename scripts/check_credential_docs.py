#!/usr/bin/env python3
"""Run each code example of the credential guides against a local Go stack: python3 scripts/check_credential_docs.py <env.json of the harness>."""

from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["credentials", "restricted-api-keys", "oauth-client-credentials", "permissions", "audit-log"]
RUNNERS = {"python": "example.py", "typescript": "example.mts", "bash": "example.sh"}
PERMISSION = re.compile(r"`([a-z-]+:[a-z-]+)`")
# An example with one of these texts needs a part that the local stack does not have, so it is listed and not run.
NOT_ON_LOCAL_STACK = {
    "CredentialNotSupportedError": "API v2 is the legacy Python backend",
    "live_link": "the live link route is not on the branch credential-keys-rules",
    "liveLink": "the live link route is not on the branch credential-keys-rules",
    "audit-events": "the audit routes are on the branch audit-log-credential-limits",
}
# The restricted key of the harness has only the 3 browser permissions, so these examples run with the key of today.
NEEDS_MORE_PERMISSIONS = ("create_share", "createShare", "workspaces.list")


def examples() -> list[tuple[str, int, str, str]]:
    found = []
    for page in PAGES:
        text = (ROOT / "docs/cloud/guides" / f"{page}.mdx").read_text()
        for match in re.finditer(r"^```(\w+)[^\n]*\n(.*?)^```", text, re.M | re.S):
            if match.group(1) in RUNNERS:
                line = text.count("\n", 0, match.start()) + 1
                found.append((page, line, match.group(1), match.group(2)))
    return found


def localize(language: str, code: str, env: dict[str, str]) -> str:
    """Point an example at the local stack: the production origins, and the default API URL and issuer of the SDK clients."""
    api_origin = env["apiBaseUrl"].removesuffix("/api/v4")
    for origin in ("https://api.browser-use.com", "https://api.eu.browser-use.com"):
        code = code.replace(origin, api_origin)
    for origin in ("https://auth.browser-use.com", "https://auth.eu.browser-use.com"):
        code = code.replace(origin, env["issuer"])
    if language == "python":
        if "base_url" not in code:
            code = code.replace("BrowserUse(", f'BrowserUse(base_url="{env["apiBaseUrl"]}", ')
        if "issuer=" not in code:
            code = code.replace("OAuthClientCredentials(", f'OAuthClientCredentials(issuer="{env["issuer"]}", ')
    if language == "typescript":
        if "baseUrl" not in code:
            code = code.replace("new BrowserUse()", "new BrowserUse({})")
            code = code.replace("new BrowserUse({", f'new BrowserUse({{ baseUrl: "{env["apiBaseUrl"]}", ')
        if "issuer:" not in code:
            code = code.replace("new OAuthClientCredentials({", f'new OAuthClientCredentials({{ issuer: "{env["issuer"]}", ')
    return code


def command(language: str, file: Path, node_project: Path) -> list[str]:
    if language == "python":
        project = str(ROOT / "browser-use-python")
        return ["uv", "run", "--project", project, "--with", "playwright", "--with", "pyjwt[crypto]", "python", str(file)]
    if language == "typescript":
        return [str(node_project / "node_modules/.bin/tsx"), str(file)]
    return ["bash", "-euo", "pipefail", str(file)]


def node_project(work: Path) -> Path:
    """Make a Node project that resolves `browser-use-sdk` to the local build, with Playwright and tsx."""
    project = work / "node"
    project.mkdir()
    (project / "package.json").write_text('{"type": "module"}')
    subprocess.run(["pnpm", "build"], cwd=ROOT / "browser-use-node", check=True, capture_output=True)
    packages = [str(ROOT / "browser-use-node"), "playwright", "tsx"]
    subprocess.run(["npm", "install", "--no-audit", "--no-fund", *packages], cwd=project, check=True, capture_output=True)
    return project


def check_permission_names() -> list[str]:
    """Each permission name in a guide must be in the full list, so one replace renames all of them."""
    listed = set(PERMISSION.findall((ROOT / "docs/cloud/guides/permissions.mdx").read_text()))
    unknown = []
    for page in PAGES:
        for name in PERMISSION.findall((ROOT / "docs/cloud/guides" / f"{page}.mdx").read_text()):
            if name not in listed:
                unknown.append(f"{page}.mdx: `{name}` is not in the permission list")
    return unknown


def main() -> int:
    env = json.loads(Path(sys.argv[1]).read_text())
    failures = check_permission_names()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        node = node_project(work)
        # The fake edge has its own CA, and the package tools still need the public ones.
        bundle = work / "ca-bundle.pem"
        bundle.write_text(Path(ssl.get_default_verify_paths().cafile or "/etc/ssl/certs/ca-certificates.crt").read_text() + Path(env["caCertPem"]).read_text())
        for number, (page, line, language, code) in enumerate(examples()):
            name = f"{page}.mdx:{line} ({language})"
            reason = next((why for text, why in NOT_ON_LOCAL_STACK.items() if text in code), None)
            if reason:
                print(f"NOT RUN  {name}: {reason}")
                continue
            # A TypeScript example resolves its imports from the folder of the file, so it runs inside the Node project.
            folder = (node if language == "typescript" else work) / f"example-{number}"
            folder.mkdir()
            if page == "oauth-client-credentials" and "openssl" not in code:
                shutil.copy(env["oauthClientPrivateKeyPem"], folder / "private-key.pem")
            file = folder / RUNNERS[language]
            file.write_text(localize(language, code, env))
            key = env["keyOfToday"] if any(text in code for text in NEEDS_MORE_PERMISSIONS) else env["restrictedKey"]
            run_env = {
                **os.environ,
                "BROWSER_USE_API_KEY": key,
                "BROWSER_USE_RESTRICTED_KEY": env["restrictedKey"],
                "BROWSER_USE_CLIENT_ID": env["oauthClientId"],
                "SSL_CERT_FILE": str(bundle),
                "NODE_EXTRA_CA_CERTS": env["caCertPem"],
            }
            result = subprocess.run(
                command(language, file, node), cwd=folder, env=run_env, capture_output=True, text=True, timeout=300
            )
            if result.returncode == 0:
                print(f"PASS     {name}")
            else:
                print(f"FAIL     {name}")
                failures.append(f"{name}\n{result.stdout}{result.stderr}")
    for failure in failures:
        print(f"\n--- {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
