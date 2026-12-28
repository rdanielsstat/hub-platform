"""The weekly health check's own logic (.github/workflows/weekly-health.yml).

    python weekly_health.py check    prod answers, and the two credentials
                                     that expire still work and have more
                                     than WARN_DAYS left
    python weekly_health.py report   turn the jobs' results (NEEDS, the
                                     workflow's needs context as JSON) into
                                     the tracking issue's text

`check` prints each problem, hands them to `report` through the job output
`problems`, and exits 1 if there are any. A check that can't be completed
is a problem too: it never passes by default. Token values are never
printed. Standard library only.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

WARN_DAYS = 14
# Seconds to keep retrying a server error or no answer: a little for prod,
# whose outages should show, and longer for GitHub and Grafana, where only
# the token matters.
RETRY_SITE = 20
RETRY_CREDENTIAL = 180
RETRY_WAIT = 10
SERVICE_ACCOUNT = "terraform"
RUNBOOK = '`ops/DEPLOYMENT.md`, "Credential rotation"'

# job in weekly-health.yml: (what it checks, what to do when it fails)
JOBS = {
    "dependencies": (
        "Dependencies",
        "A package has a HIGH or CRITICAL advisory, or the scan couldn't run. "
        "The run's log names the package and the fixed version.",
    ),
    "image": (
        "Backend image",
        "A fresh build of the backend image has a HIGH or CRITICAL "
        "vulnerability with a fix available, or the scan couldn't run. The "
        "run's log lists them.",
    ),
    "prod-and-tokens": (
        "Prod and credentials",
        "See the problems below. To replace a credential: " + RUNBOOK + ".",
    ),
}

# (status, headers, body). Raises OSError when there's no answer.
Fetch = Callable[[str, str], tuple[int, Mapping[str, str], bytes]]


def fetch(url: str, token: str = "") -> tuple[int, Mapping[str, str], bytes]:
    headers = {"User-Agent": "hub-weekly-health"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    deadline = time.monotonic() + (RETRY_CREDENTIAL if token else RETRY_SITE)
    while True:
        last = time.monotonic() >= deadline
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as res:
                return res.status, res.headers, res.read()
        except urllib.error.HTTPError as error:
            if error.code < 500 or last:
                return error.code, error.headers, b""
        except OSError:
            if last:
                raise
        time.sleep(RETRY_WAIT)


def refused(name: str, service: str, status: int) -> str:
    """A server error says nothing about the token, so don't blame it."""
    if status >= 500:
        return (
            f"{service} is unavailable ({status}), so `{name}` couldn't be "
            "checked. Run the check again before replacing it."
        )
    return f"`{name}` doesn't work: {service} answered {status}."


def check_site(url: str, fetch: Fetch) -> list[str]:
    problems = []
    for path in ("/", "/api/health"):
        try:
            status, _, _ = fetch(url + path, "")
        except OSError as error:
            problems.append(f"{url}{path} didn't answer ({type(error).__name__}).")
            continue
        if status != 200:
            problems.append(f"{url}{path} answered {status}, not 200.")
    return problems


def check_expiry(name: str, expires: datetime, now: datetime) -> list[str]:
    days = (expires - now).days
    print(f"{name}: works, expires {expires:%Y-%m-%d} ({days} days)")
    if days > WARN_DAYS:
        return []
    return [f"`{name}` expires on {expires:%Y-%m-%d}, in {days} days."]


def parse_github_expiry(value: str) -> datetime:
    """GitHub sends "2027-03-26 20:39:12 UTC", or an offset for UTC."""
    value = value.replace(" UTC", " +0000")
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S %z")


def check_github_token(token: str, repo: str, now: datetime, fetch: Fetch) -> list[str]:
    name = "GH_DISPATCH_TOKEN"
    if not token:
        return [f"`{name}` is not set."]
    status, headers, _ = fetch(f"https://api.github.com/repos/{repo}", token)
    if status != 200:
        return [refused(name, "GitHub", status)]
    value = headers.get("github-authentication-token-expiration")
    if not value:
        return [f"`{name}` works, but GitHub didn't say when it expires."]
    return check_expiry(name, parse_github_expiry(value), now)


def check_grafana_token(token: str, url: str, now: datetime, fetch: Fetch) -> list[str]:
    """Grafana can't say which token made the call, so this reads the
    newest one on the service account: rotation creates a new token."""
    name = "GRAFANA_AUTH"
    if not token or not url:
        return [f"`{name}` or the variable `GRAFANA_URL` is not set."]
    api = f"{url.rstrip('/')}/api/serviceaccounts"
    query = urllib.parse.urlencode({"query": SERVICE_ACCOUNT})
    status, _, body = fetch(f"{api}/search?{query}", token)
    if status != 200:
        return [refused(name, "Grafana", status)]
    ids = [
        account["id"]
        for account in json.loads(body)["serviceAccounts"]
        if account["name"] == SERVICE_ACCOUNT
    ]
    if len(ids) != 1:
        return [f"`{name}` works, but `{SERVICE_ACCOUNT}` wasn't found in Grafana."]
    status, _, body = fetch(f"{api}/{ids[0]}/tokens", token)
    tokens = json.loads(body) if status == 200 else []
    if not tokens:
        return [f"`{name}` works, but its expiry couldn't be read ({status})."]
    newest = max(tokens, key=lambda t: datetime.fromisoformat(t["created"]))
    if not newest.get("expiration"):
        print(f"{name}: works, never expires")
        return []
    return check_expiry(name, datetime.fromisoformat(newest["expiration"]), now)


def check(env: Mapping[str, str], now: datetime, fetch: Fetch = fetch) -> list[str]:
    problems = check_site(env["SITE_URL"], fetch)
    credentials = {
        "GH_DISPATCH_TOKEN": lambda: check_github_token(
            env.get("GH_DISPATCH_TOKEN", ""), env["GITHUB_REPOSITORY"], now, fetch
        ),
        "GRAFANA_AUTH": lambda: check_grafana_token(
            env.get("GRAFANA_AUTH", ""), env.get("GRAFANA_URL", ""), now, fetch
        ),
    }
    for name, run in credentials.items():
        try:
            problems += run()
        except (OSError, ValueError, KeyError, TypeError) as error:
            # The type only: a message could quote the answer.
            problems.append(f"`{name}` couldn't be checked ({type(error).__name__}).")
    return problems


def report(needs: Mapping[str, dict], run_url: str) -> str:
    """The issue's text, or "" when every job passed."""
    failed = [job for job in JOBS if needs.get(job, {}).get("result") != "success"]
    if not failed:
        return ""
    lines = ["The weekly health check found something to look at.", ""]
    for job in failed:
        title, advice = JOBS[job]
        lines.append(f"- **{title}:** {advice}")
        outputs = needs.get(job, {}).get("outputs") or {}
        for problem in json.loads(outputs.get("problems") or "[]"):
            lines.append(f"  - {problem}")
    lines += ["", f"Run: {run_url}", ""]
    lines.append("This issue closes itself when a later check passes.")
    return "\n".join(lines) + "\n"


def main(argv: list[str], env: Mapping[str, str] = os.environ) -> int:
    if argv == ["check"]:
        problems = check(env, datetime.now(UTC))
        for problem in problems:
            print(f"::error title=Weekly health::{problem}")
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"problems={json.dumps(problems)}\n")
        return 1 if problems else 0
    if argv == ["report"]:
        text = report(json.loads(env["NEEDS"]), env["RUN_URL"])
        with open(env["REPORT_FILE"], "w", encoding="utf-8") as f:
            f.write(text)
        print(text or "Everything passed.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
