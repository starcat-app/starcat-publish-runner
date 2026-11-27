# Starcat publish runner

GitHub-hosted fallback for delivering **already approved** Starcat Weekly AI
Highlights and GitHub Weekly imports when Studio is offline. Dispatch is
manual. This repository holds the execution code; the source repository and its
editorial files stay private. The workflow does not collect leads, generate
reports, upload images, or approve content.

## Run the fallback

1. Prepare and approve the complete edition in the private content repository.
   For AI Highlights, all images must already be uploaded and verified.
   Obtain the edition date or issue number, the full SHA of the pushed approved
   commit, and the bundle SHA-256 of that exact commit.
2. As `dong4j`, go to [Actions → Deliver prepared content](https://github.com/starcat-app/starcat-publish-runner/actions/workflows/prepared-delivery.yml)
   and select **Run workflow** on `main`. Set the inputs below. Check the
   `deliver` job itself; a skipped job is not a successful check.
3. Start in `ready`. If it passes and the exact edition is cleared for
   production, dispatch again with the **same edition, commit and digest** in
   `publish` mode. Check the live reader confirmation in the job. When a write
   may have been accepted but the job timed out, inspect the current reader or
   batch first; do not guess the outcome or submit different bytes.

| Input | Value |
| --- | --- |
| `kind` | `ai` for Weekly AI Highlights; `weekly` for GitHub Weekly |
| `edition` | ISO date (`YYYY-MM-DD`) for AI; positive issue number for Weekly |
| `commit` | Full 40-character approved source commit |
| `bundle_sha256` | 64-character digest of the exact committed delivery files |
| `mode` | `ready` checks inputs without writing; `check-live` checks an already-published edition with read-only requests; `publish` can write to production |
| `proof_batch` | Existing completed batch ID, required only for AI `check-live`; otherwise leave blank |

The bundle hash is SHA-256 of the compact UTF-8 JSON array of per-file SHA-256
hashes. AI file order: `edition.json`, `approval.json`, `zh-Hans.md`, `en.md` in
the edition directory. Weekly uses its one prepared import JSON file. This
outer digest differs from the editorial approval digest in `approval.json`.
Use the [private operator runbook](https://github.com/starcat-app/starcat-ai-events/blob/dev/docs/studio-fallback.md)
for the exact Git commands, preflight evidence and troubleshooting.

## Access and safety

- Only the owner account can dispatch or rerun the delivery job on protected
  `main`. `ready` uses a dedicated readiness environment. AI and Weekly each
  have a separate protected production environment.
- The organization-owned source App is scoped to read-only Contents and
  Metadata on the private source repository. The hosted runner fetches fixed
  file paths with a short-lived installation token, tries to revoke it
  afterward, and never executes source-repository code.
- Workflow credentials belong only in GitHub Actions environment secrets. Do not put
  credentials, manuscripts, original leads, or response bodies in Git, logs,
  run inputs or artifacts. An execution run uses public metadata and uploads
  no artifacts. See the private runbook for credential names and rotation.

Both hosted production read-only checks passed on 2026-11-27:
[AI Highlights](https://github.com/starcat-app/starcat-publish-runner/actions/runs/46001647661)
and [GitHub Weekly](https://github.com/starcat-app/starcat-publish-runner/actions/runs/46001654136).
Neither check submitted anything. **Fallback rehearsal** separately uses
synthetic contracts and an already-public CDN object, with no production write.
