"""Validate and deliver a prepared Weekly manifest; never log repository fields."""
import datetime as dt
import hashlib
import os
import re
from boundary import GH, HTTP, canonical, obj, poll, request, require, service

SOURCE = "ai_intelligence"
NAME = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}"
LINK = re.compile(r"https://github\.com/(" + NAME + r")/?(?=$|[\s<>)\]，。；?#])", re.I)


def normalize(raw, issue):
    doc = obj(raw)
    require(str(doc["issue"]) == issue and doc["author_uid"] == 65564239 and doc["description_verified"] is True)
    bvid = doc["bvid"]
    require(re.fullmatch(r"BV[A-Za-z0-9]{10}", bvid))
    source_url = "https://www.bilibili.com/video/" + bvid + "/"
    require(doc["source_url"] == source_url)
    date = doc["published_date"]
    require(dt.date.fromisoformat(date).isoformat() == date and dt.date.fromisoformat(date) <= dt.date.today())
    require(re.search(r"github一周热点(?:第)?" + issue + r"期", re.sub(r"\s+", "", doc["video_title"]), re.I))
    description, entries = doc["description"], doc["repositories"]
    require(isinstance(description, str) and 1 <= len(description) <= 32000)
    require(isinstance(entries, list) and 1 <= len(entries) <= 20)
    links = {x.lower().removesuffix(".git") for x in LINK.findall(description)}
    names, ids, rows = set(), {}, []
    for entry in entries:
        owner, repo, gid, label = (entry[k] for k in ("owner", "repo", "gh_repo_id", "title"))
        full = owner + "/" + repo
        require(re.fullmatch(NAME, full) and full.lower() in links and full.lower() not in names)
        require(type(gid) is int and 0 < gid < 2**63 and gid not in ids)
        require(isinstance(label, str) and 1 <= len(label.strip()) <= 300 and label.strip() in description)
        rows.append(dict(owner=owner, repo=repo, title=label.strip(), source_url=source_url))
        names.add(full.lower())
        ids[gid] = full.lower()
    payload = dict(source_code=SOURCE, repositories=rows)
    payload["idempotency_key"] = SOURCE + ":auto:" + hashlib.sha256(canonical(payload)).hexdigest()[:20]
    return payload, ids, source_url


def check_github(ids):
    token = os.environ.get("GITHUB_PUBLIC_READ", "")
    require(token, "github-public-check-config")
    for gid, name in ids.items():
        try:
            res = obj(request(GH, f"/repositories/{gid}", token)[0])
        except HTTP as e:
            require(False, "github-public-check-http-" + str(e.status))
        require(res["id"] == gid and res["private"] is False and res["full_name"].lower() == name, "repository-identity")


def states(ids, source_url, reader, call):
    result = set()
    for gid in ids:
        try:
            data = call(f"/api/v1/repos/{gid}", reader, svc="weekly")
        except HTTP as e:
            if e.status == 404:
                result.add("absent")
                continue
            raise
        repo, events = data["repo"], data.get("events") or []
        require(repo["gh_repo_id"] == gid)
        visible = [e for e in repo.get("source_entries") or [] if e["source_code"] == SOURCE]
        if any(e["source_url"].rstrip("/") == source_url.rstrip("/") for e in visible):
            result.add("covered")
        elif visible or any(e["source_code"] == SOURCE for e in events):
            result.add("conflict")
        else:
            result.add("absent")
    return result


def deliver(payload, ids, source_url, reader, admin, call=service, pause=5):
    status = states(ids, source_url, reader, call)
    if status == {"covered"}:
        print("Already visible. No submission.")
        return
    require(status == {"absent"}, "reader-conflict")
    configs = call("/internal/sources?manual_import=true", admin, svc="weekly")
    require(any(x["code"] == SOURCE and x["enabled"] is True and x["manual_import_enabled"] is True for x in configs), "source-policy")
    path = "/internal/imports"
    accepted = call(path, admin, payload, svc="weekly")
    ident = accepted["batch_id"]
    require(re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", ident), "batch-id")
    get = lambda: call(path + "/" + ident, admin, svc="weekly")
    batch = poll(get, get(), "success", {"pending", "processing"}, 420, pause)
    require(batch["batch_id"] == ident and batch["source_code"] == SOURCE and batch["idempotency_key"] == payload["idempotency_key"]
            and batch["total"] == batch["success"] == len(ids) and batch["discarded"] == 0
            and len(batch["items"]) == len(ids) and {x["gh_repo_id"] for x in batch["items"] if x["status"] == "success"} == set(ids), "batch-result")
    require(states(ids, source_url, reader, call) == {"covered"}, "reader-mismatch")
    print("Current Weekly provenance verified.")


def run(raw, issue, mode):
    payload, ids, source_url = normalize(raw, issue)
    check_github(ids)
    if mode != "ready":
        reader, admin = (os.environ.get(k, "") for k in ("WEEKLY_READ", "WEEKLY_ADMIN"))
        require(reader and admin and reader != admin, "service-config")
        if mode == "publish":
            deliver(payload, ids, source_url, reader, admin)
        else:
            state = states(ids, source_url, reader, service)
            require(state == {"covered"}, "reader-mismatch")
            configs = service("/internal/sources?manual_import=true", admin, svc="weekly")
            require(any(x["code"] == SOURCE and x["enabled"] is True and x["manual_import_enabled"] is True for x in configs),
                    "source-policy")
            print("Production read-only check: current Weekly provenance verified.")
