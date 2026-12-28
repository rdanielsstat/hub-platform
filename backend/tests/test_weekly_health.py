"""The weekly health check: .github/scripts/weekly_health.py and
.github/workflows/weekly-health.yml. Nothing here touches the network."""

import importlib.util
import json
import urllib.error
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

GITHUB = Path(__file__).resolve().parents[2] / ".github"
WORKFLOW = GITHUB / "workflows" / "weekly-health.yml"

_spec = importlib.util.spec_from_file_location(
    "weekly_health", GITHUB / "scripts" / "weekly_health.py"
)
weekly_health = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(weekly_health)

NOW = datetime(2027, 1, 4, 13, 17, tzinfo=UTC)
SITE = "https://hub.example"
GRAFANA = "https://grafana.example"
REPO = "https://api.github.com/repos/owner/repo"
SEARCH = f"{GRAFANA}/api/serviceaccounts/search?query=terraform"
TOKENS = f"{GRAFANA}/api/serviceaccounts/7/tokens"
ENV = {
    "SITE_URL": SITE,
    "GITHUB_REPOSITORY": "owner/repo",
    "GH_DISPATCH_TOKEN": "gh-test-value",
    "GRAFANA_AUTH": "grafana-test-value",
    "GRAFANA_URL": GRAFANA,
}


def _token(expiration: str | None, created: str = "2026-12-26T20:40:00Z") -> dict:
    return {"created": created, "expiration": expiration}


def _answers(
    github_expiry: str | None = "2027-03-26 20:39:12 UTC", tokens: list | None = None
) -> dict:
    if tokens is None:
        tokens = [_token("2027-03-27T00:00:00Z")]
    headers = {}
    if github_expiry:
        headers["github-authentication-token-expiration"] = github_expiry
    # The search matches part of a name, so a similar account comes back too.
    accounts = {
        "serviceAccounts": [
            {"id": 3, "name": "terraform-other"},
            {"id": 7, "name": "terraform"},
        ]
    }
    return {
        f"{SITE}/": (200, {}, b""),
        f"{SITE}/api/health": (200, {}, b""),
        REPO: (200, headers, b""),
        SEARCH: (200, {}, json.dumps(accounts).encode()),
        TOKENS: (200, {}, json.dumps(tokens).encode()),
    }


def _check(answers: dict, env: dict = ENV) -> list[str]:
    def fetch(url: str, token: str):
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return weekly_health.check(env, NOW, fetch)


def test_healthy_reports_nothing(capsys) -> None:
    assert _check(_answers()) == []
    assert "test-value" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "expiry", ["2027-01-10 20:39:12 UTC", "2027-01-10 12:39:12 -0800"]
)
def test_github_token_near_expiry(expiry: str) -> None:
    (problem,) = _check(_answers(github_expiry=expiry))
    assert "GH_DISPATCH_TOKEN" in problem and "2027-01-10" in problem


def test_grafana_token_near_expiry() -> None:
    (problem,) = _check(_answers(tokens=[_token("2027-01-18T00:00:00Z")]))
    assert "GRAFANA_AUTH" in problem and "in 13 days" in problem


def test_grafana_reads_the_newest_token() -> None:
    old = _token("2026-12-18T00:00:00Z", created="2026-10-17T15:54:00Z")
    new = _token("2027-03-27T00:00:00Z")
    assert _check(_answers(tokens=[old, new])) == []


def test_grafana_token_without_expiry_is_fine() -> None:
    assert _check(_answers(tokens=[_token(None)])) == []


@pytest.mark.parametrize("url, name", [(REPO, "GH_DISPATCH"), (SEARCH, "GRAFANA")])
def test_rejected_token(url: str, name: str) -> None:
    (problem,) = _check(_answers() | {url: (401, {}, b"")})
    assert name in problem and "401" in problem and "doesn't work" in problem


@pytest.mark.parametrize("url, name", [(REPO, "GH_DISPATCH"), (SEARCH, "GRAFANA")])
def test_a_service_outage_is_reported_without_blaming_the_token(
    url: str, name: str
) -> None:
    (problem,) = _check(_answers() | {url: (503, {}, b"")})
    assert name in problem and "unavailable (503)" in problem
    assert "doesn't work" not in problem


@pytest.mark.parametrize(
    "code, token, waited",
    [
        (503, "", weekly_health.RETRY_SITE),
        (503, "t", weekly_health.RETRY_CREDENTIAL),
        (401, "t", 0),
    ],
)
def test_fetch_retries_only_server_errors_and_gives_up(
    monkeypatch, code: int, token: str, waited: int
) -> None:
    clock = [0.0]

    def urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "", {}, None)

    monkeypatch.setattr(weekly_health.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(weekly_health.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        weekly_health.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)
    )
    assert weekly_health.fetch(SITE, token)[0] == code
    assert clock[0] == waited


@pytest.mark.parametrize(
    "answers",
    [
        _answers(github_expiry=None),
        _answers(github_expiry="soon"),
        _answers(tokens=[]),
        _answers() | {TOKENS: (403, {}, b"")},
        _answers() | {SEARCH: (200, {}, b"<html>")},
        _answers() | {REPO: TimeoutError()},
    ],
)
def test_a_check_that_cannot_complete_is_a_problem(answers: dict) -> None:
    assert len(_check(answers)) == 1


def test_missing_credentials() -> None:
    env = ENV | {"GH_DISPATCH_TOKEN": "", "GRAFANA_AUTH": ""}
    assert len(_check(_answers(), env)) == 2


def test_prod_down_does_not_hide_the_other_checks() -> None:
    answers = _answers(github_expiry="2027-01-10 20:39:12 UTC") | {
        f"{SITE}/": TimeoutError(),
        f"{SITE}/api/health": (503, {}, b""),
    }
    problems = _check(answers)
    assert len(problems) == 3
    assert "503" in problems[1]


# ---- report ----------------------------------------------------------


def _needs(**results: str) -> dict:
    return {
        job: {"result": results.get(job.replace("-", "_"), "success"), "outputs": {}}
        for job in weekly_health.JOBS
    }


def test_report_is_empty_when_everything_passed() -> None:
    assert weekly_health.report(_needs(), "https://run") == ""


def test_report_lists_only_what_failed_with_its_problems() -> None:
    needs = _needs(prod_and_tokens="failure")
    needs["prod-and-tokens"]["outputs"] = {"problems": '["`GRAFANA_AUTH` expires"]'}
    text = weekly_health.report(needs, "https://run")
    assert "  - `GRAFANA_AUTH` expires" in text
    assert "https://run" in text
    assert "**Dependencies:**" not in text


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_a_job_that_did_not_succeed_is_reported(result: str) -> None:
    assert "**Backend image:**" in weekly_health.report(_needs(image=result), "")


# ---- workflow --------------------------------------------------------


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def test_report_covers_every_other_job(workflow: dict) -> None:
    others = set(workflow["jobs"]) - {"report"}
    assert others == set(weekly_health.JOBS)
    assert others == set(workflow["jobs"]["report"]["needs"])


def test_only_the_report_can_write_and_only_issues(workflow: dict) -> None:
    assert workflow["permissions"] == {"contents": "read"}
    for name, job in workflow["jobs"].items():
        if name == "report":
            assert job["permissions"] == {"contents": "read", "issues": "write"}
        else:
            assert "permissions" not in job


def test_secrets_reach_only_the_credential_check(workflow: dict) -> None:
    for name, job in workflow["jobs"].items():
        assert ("secrets." in json.dumps(job)) == (name == "prod-and-tokens")
