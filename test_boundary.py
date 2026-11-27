"""Exercise accepted and rejected bundles without access to any real edition."""
import base64
import contextlib
import hashlib
import io
import os
import unittest
from unittest.mock import patch
from boundary import (CAT, GH, LANG, HTTP, Stop, ai_package, ai_publish, canonical, collect, digest,
                      paths, source)
from weekly_delivery import deliver, normalize

MARKER = hashlib.sha256(("fixture-v2/" + os.environ.get("GITHUB_RUN_ID", "local")).encode()).hexdigest()
SHA = "a" * 40
DATE = "2026-01-01"
IMG = "https://cdn.dong4j.site/source/image/" + "3" * 64 + ".png"


def docs():
    issue = dict(edition_date=DATE, sequence=1, generated_at=DATE + "T00:00:00Z",
                 title={l: MARKER for l in LANG}, summary={l: "Synthetic " + MARKER for l in LANG},
                 events=[dict(image=dict(asset=dict(sha256="3"*64), cdn_url=IMG))])
    approval = dict(reviewer="Synthetic", approved_at=issue["generated_at"], digest="b"*64)
    return (canonical(issue), canonical(approval), *((MARKER+"\n"+IMG).encode() for _ in LANG))


class Delivery(unittest.TestCase):
    def content(self, tamper=False, missing=False):
        files = docs()
        loc = paths("ai", DATE)
        def respond(origin, path, token, headers):
            self.assertEqual(origin, GH)
            self.assertEqual(token, "fixture-only")
            self.assertTrue(path.endswith("?ref=" + SHA))
            name = path.split("/contents/")[1].split("?")[0]
            i = loc.index(name)
            if missing and i == 1:
                raise HTTP(404)
            f = files[i] + (b"!" if tamper and i == 2 else b"")
            return canonical(dict(path=name, type="file", encoding="base64", size=len(f), content=base64.b64encode(f).decode())), "application/json"
        expected = digest(canonical([digest(f) for f in files]))
        with patch("boundary.request", respond):
            return collect("ai", DATE, SHA, expected, source("fixture-only"))

    def test_digest_rejects_altered_and_missing(self):
        with self.assertRaises(Stop):
            self.content(tamper=True)
        with self.assertRaises(HTTP):
            self.content(missing=True)
        with self.assertRaises(Stop):
            collect("weekly", "../139", SHA, "1"*64, lambda *_: self.fail("unexpected fetch"))

    def test_ai_readback_and_no_duplicate(self):
        p, images = ai_package(self.content(), DATE, SHA)
        self.assertEqual(len(images), 1)
        submitted = []
        def call(path, key, body=None):
            if path.startswith("/internal/"):
                self.assertEqual(key, "admin")
                submitted.append(body)
                self.assertEqual(body, p)
                return dict(id="9"*64, status="complete", published=2, failed=0,
                            items=[dict(report_id=f"{CAT}:{DATE}:{CAT}", language=l, revision=l) for l in LANG])
            self.assertEqual(key, "reader")
            if not submitted:
                raise HTTP(404)
            r = next(x for x in p["reports"] if "language="+x["language"] in path)
            return dict(source=dict(commit=SHA), markdown=r["markdown"], revision=r["language"], content_language=r["language"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            ai_publish(p, "reader", "admin", call)
            ai_publish(p, "reader", "admin", call)
        self.assertEqual(len(submitted), 1)
        self.assertNotIn(MARKER, output.getvalue())

    def test_weekly_readback_and_no_duplicate(self):
        source_url = "https://www.bilibili.com/video/BV1234567890/"
        manifest = dict(issue=999, author_uid=65564239, bvid="BV1234567890", source_url=source_url, published_date=DATE,
                        description_verified=True, video_title="GitHub 一周热点第 999 期",
                        description=MARKER + "\nhttps://github.com/fixture/sample",
                        repositories=[dict(owner="fixture", repo="sample", gh_repo_id=123, title=MARKER)])
        payload, ids, _ = normalize(canonical(manifest), "999")
        submitted = []
        ident = "ef000000-0000-0000-0000-000000000000"
        def call(path, key, body=None, svc=None):
            self.assertEqual(svc, "weekly")
            if path.startswith("/api/"):
                self.assertEqual(key, "reader")
                if not submitted:
                    raise HTTP(404)
                return dict(repo=dict(gh_repo_id=123, source_entries=[dict(source_code="ai_intelligence", source_url=source_url)]))
            self.assertEqual(key, "admin")
            if path == "/internal/sources?manual_import=true":
                return [dict(code="ai_intelligence", enabled=True, manual_import_enabled=True)]
            if path == "/internal/imports":
                submitted.append(body)
                self.assertEqual(body, payload)
                return dict(batch_id=ident)
            return dict(status="success", batch_id=ident, source_code="ai_intelligence", idempotency_key=payload["idempotency_key"],
                        total=1, success=1, discarded=0, items=[dict(gh_repo_id=123, status="success")])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            deliver(payload, ids, source_url, "reader", "admin", call, pause=0)
            deliver(payload, ids, source_url, "reader", "admin", call, pause=0)
        self.assertEqual(len(submitted), 1)
        self.assertNotIn(MARKER, output.getvalue())


if __name__ == "__main__":
    unittest.main()
