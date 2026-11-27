"""Read only fixed private input files. Never print inputs, URLs, response bodies or exceptions."""
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse as u
import urllib.request as url
from pathlib import Path

REPO = "starcat-app/starcat-ai-events"
RUNNER = "starcat-app/starcat-publish-runner"
GH = "https://api.github.com"
STARCAT = "https://starcat-api.fly.dev"
CAT = "ai-weekly-events"
LANG = ("zh-Hans", "en")
HEX = r"[0-9a-f]{64}"
LIMIT = 2**20


class Stop(Exception):
    pass


class HTTP(Stop):
    def __init__(self, status):
        self.status = status


def require(test, code="input"):
    if not test:
        raise Stop(code)


class NoRedirect(url.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(origin, path, token=None, body=None, headers=None, limit=LIMIT):
    hdr = {"User-Agent": "Starcat-Publish-Runner/1", "Accept": "application/json"}
    if token:
        hdr["Authorization"] = "Bearer " + token
    hdr.update(headers or {})
    if body is not None:
        hdr["Content-Type"] = "application/json"
    req = url.Request(origin + path, data=canonical(body) if body is not None else None, headers=hdr)
    try:
        with url.build_opener(url.ProxyHandler({}), NoRedirect()).open(req, timeout=20) as res:
            raw = res.read(limit + 1)
            require(len(raw) <= limit, "response-size")
            return raw, res.headers.get_content_type()
    except urllib.error.HTTPError as e:
        raise HTTP(e.code) from None


def obj(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out)
            out[k] = v
        return out
    value = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(value, dict))
    return value


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def app_token():
    client, installation = (os.environ.get(k, "") for k in ("CONTENT_APP_CLIENT_ID", "CONTENT_APP_INSTALLATION_ID"))
    require(re.fullmatch(r"[A-Za-z0-9_]{1,64}", client) and re.fullmatch(r"[1-9][0-9]{0,19}", installation), "app-config")
    pem = os.environ.pop("CONTENT_APP_PRIVATE_KEY", "")
    require(pem.startswith("-----BEGIN ") and len(pem) < 10000, "app-config")
    t = int(time.time())
    claim = b64(canonical({"alg": "RS256", "typ": "JWT"})) + b"." + b64(canonical({"iat": t-60, "exp": t+540, "iss": client}))
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "app.pem"
        with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(pem.rstrip() + "\n")
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=claim,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout
    info = obj(request(GH, f"/app/installations/{installation}/access_tokens", (claim + b"." + b64(sig)).decode(),
                       {"repositories": [REPO.split("/")[1]], "permissions": {"contents": "read"}})[0])
    require(info["permissions"].get("contents") == "read" and set(info["permissions"]) <= {"contents", "metadata"}, "app-scope")
    require([r["full_name"].lower() for r in info["repositories"]] == [REPO], "app-scope")
    return info["token"]


def paths(kind, edition):
    if kind == "weekly":
        require(re.fullmatch(r"[1-9][0-9]{0,5}", edition))
        return (f"weekly-imports/{edition}.json",)
    require(kind == "ai" and dt.date.fromisoformat(edition).isoformat() == edition)
    return tuple(f"digests/{edition}/{name}" for name in ("edition.json", "approval.json", *[l + ".md" for l in LANG]))


def collect(kind, edition, sha, expected, fetch):
    require(re.fullmatch(r"[0-9a-f]{40}", sha) and re.fullmatch(HEX, expected))
    files = tuple(fetch(path, sha) for path in paths(kind, edition))
    require(hmac.compare_digest(digest(canonical([digest(x) for x in files])), expected), "approval-digest")
    return files


def source(token):
    def fetch(path, sha):
        raw, _ = request(GH, f"/repos/{REPO}/contents/{u.quote(path, safe='/')}?ref={sha}", token,
                         headers={"Accept": "application/vnd.github+json"})
        item = obj(raw)
        require(item.get("path") == path and item.get("type") == "file" and item.get("encoding") == "base64", "source-file")
        data = base64.b64decode("".join(item["content"].splitlines()), validate=True)
        require(len(data) == item.get("size") and 0 < len(data) <= 500000, "source-file")
        return data
    return fetch


def ai_package(files, date, sha):
    issue, approved = obj(files[0]), obj(files[1])
    require(issue["edition_date"] == date and type(issue["sequence"]) is int and issue["sequence"] > 0)
    reviewer, reviewed = approved["reviewer"], approved["approved_at"]
    require(isinstance(reviewer, str) and 0 < len(reviewer.strip()) <= 200)
    require(dt.datetime.fromisoformat(reviewed.replace("Z", "+00:00")).utcoffset() is not None)
    require(re.fullmatch(HEX, approved["digest"]))
    reports, images = [], []
    require(isinstance(issue["events"], list) and 1 <= len(issue["events"]) <= 30)
    for event in issue["events"]:
        img = event["image"]
        asset, addr = img["asset"]["sha256"], img["cdn_url"]
        require(re.fullmatch(HEX, asset) and
                re.fullmatch(r"https://cdn\.dong4j\.site/source/image/" + asset + r"\.(webp|png|jpe?g|gif|avif)", addr), "image-policy")
        images.append((addr, asset))
    for lang, raw in zip(LANG, files[2:]):
        title, summary, md = issue["title"][lang], issue["summary"][lang], raw.decode()
        require(all(isinstance(s, str) and s.strip() for s in (md, title, summary)))
        require(all(addr in md for addr, _ in images), "image-set")
        reports.append(dict(edition_date=date, category=CAT, language=lang, title=title, summary=summary, markdown=md,
                            source_commit=sha, source_path=f"digests/{date}/{lang}.md", generated_at=issue["generated_at"],
                            cover=dict(kind="category", card_url=None, hero_url=None, fallback="orbit", alt=title)))
    return dict(idempotency_key=f"{CAT}:{date}:{sha}", source=CAT, source_repository=REPO, source_kind="editorial",
                source_sequence=issue["sequence"], reports=reports,
                approval=dict(digest=approved["digest"], reviewer=reviewer, reviewed_at=reviewed, content_commit=sha)), images


def verify_images(images):
    retried = 0
    for addr, expected in set(images):
        for attempt in range(2):
            try:
                raw, kind = request("https://cdn.dong4j.site", u.urlsplit(addr).path, limit=12*LIMIT)
            except OSError:
                if attempt:
                    raise
                retried += 1
                time.sleep(1)
                continue
            require(kind.startswith("image/") and digest(raw) == expected, "image-integrity")
            break
    print("CDN checks passed" + (" after a verified retry." if retried else " on first try."), flush=True)


def service(path, token, body=None, svc=None):
    return obj(request(STARCAT, path, token, body, {"X-SC-Svc": svc or "ai-events"}, limit=5*LIMIT)[0])["data"]


def poll(call, initial, complete, pending, tries, interval):
    value = initial
    for _ in range(tries):
        status = value["status"]
        if status == complete:
            return value
        require(status in pending, "batch-not-complete")
        time.sleep(interval)
        try:
            value = call()
        except HTTP as e:
            if e.status not in (429, 500, 502, 503, 504):
                raise
    raise Stop("batch-pending")


def ai_check_live(payload, reader, admin, batch_id, call=service):
    """Read-only: verify real service credentials and both visible revisions."""
    require(re.fullmatch(HEX, batch_id), "batch-id")
    proof = call("/internal/daily-radar/imports/" + batch_id, admin)
    require(proof["id"] == batch_id and proof["status"] == "complete" and proof["published"] == 2 and proof["failed"] == 0, "batch-result")
    for report in payload["reports"]:
        lang = report["language"]
        rid = f"{CAT}:{report['edition_date']}:{CAT}"
        path = "/api/v1/daily-radar/reports/" + u.quote(rid, safe="") + "?" + u.urlencode({"language": lang, "fallback": "false"})
        info = call(path, reader)
        revisions = [v["revision"] for v in proof["items"] if v.get("report_id") == rid and v.get("language") == lang]
        require(len(revisions) == 1 and info.get("revision") == revisions[0] and info.get("source", {}).get("commit") == report["source_commit"]
                and info.get("markdown") == report["markdown"] and info.get("content_language") == lang, "reader-mismatch")
    print("Production read-only check: both current translations verified.")


def ai_publish(payload, reader, admin, call=service):
    reports = payload["reports"]
    date = reports[0]["edition_date"]
    rid = f"{CAT}:{date}:{CAT}"
    detail = lambda lang: call("/api/v1/daily-radar/reports/" + u.quote(rid, safe="") +
                               "?" + u.urlencode({"language": lang, "fallback": "false"}), reader)
    def matches(report, info):
        return (info.get("source", {}).get("commit") == report["source_commit"]
                and info.get("markdown") == report["markdown"] and info.get("content_language") == report["language"])
    def current(report):
        try:
            return detail(report["language"])
        except HTTP as e:
            if e.status == 404:
                return {}
            raise
    if all(matches(r, current(r)) for r in reports):
        print("Both versions already current. No submission.")
        return
    base = "/internal/daily-radar/imports"
    batch = call(base, admin, payload)
    batch_id = batch["id"]
    require(re.fullmatch(HEX, batch_id), "batch-id")
    batch = poll(lambda: call(base + "/" + batch_id, admin), batch, "complete", {"pending", "processing", "queued", "running"}, 120, 2)
    require(batch["id"] == batch_id and batch["published"] == 2 and batch["failed"] == 0, "batch-result")
    for report in reports:
        lang = report["language"]
        revisions = [v["revision"] for v in batch["items"] if v.get("report_id") == rid and v.get("language") == lang]
        info = detail(lang)
        require(len(revisions) == 1 and matches(report, info) and info.get("revision") == revisions[0], "reader-mismatch")
    print("Both current translations verified.")


def main():
    mode, kind, edition, sha, expected = (os.environ.get(k, "") for k in ("MODE", "KIND", "EDITION", "COMMIT", "BUNDLE_SHA256"))
    require(os.environ.get("GITHUB_REPOSITORY") == RUNNER and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_ACTOR") == "dong4j" and os.environ.get("GITHUB_TRIGGERING_ACTOR") == "dong4j", "trusted-trigger")
    require(mode in ("ready", "check-live", "publish"))
    print("Checking approved input.", flush=True)
    token = app_token()
    try:
        files = collect(kind, edition, sha, expected, source(token))
    finally:
        try:
            # Best effort: the installation token expires even if revocation is unavailable.
            q = url.Request(GH + "/installation/token", headers={"Authorization": "Bearer " + token,
                            "User-Agent": "Starcat-Publish-Runner/1"}, method="DELETE")
            with url.build_opener(url.ProxyHandler({}), NoRedirect()).open(q, timeout=8):
                pass
        except OSError:
            pass
    if kind == "ai":
        payload, images = ai_package(files, edition, sha)
        verify_images(images)
        if mode != "ready":
            reader, admin = (os.environ.get(k, "") for k in ("AI_READ", "AI_ADMIN"))
            require(reader and admin and reader != admin, "service-config")
            if mode == "publish":
                ai_publish(payload, reader, admin)
            else:
                ai_check_live(payload, reader, admin, os.environ.get("PROOF_BATCH", ""))
    else:
        # The Weekly checker uses the same pinned input and no script from the source tree.
        import weekly_delivery
        weekly_delivery.run(files[0], edition, mode)
    print("Finished.")


def cli():
    try:
        main()
    except HTTP as e:
        print(f"Stopped: upstream HTTP {e.status}.", file=sys.stderr)
        sys.exit(1)
    except Stop as e:
        # Stop codes are literals in this module, never fields from data or remote errors.
        print(f"Stopped: {e}.", file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("Stopped: invalid data or unavailable service.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    cli()
