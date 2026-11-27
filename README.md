# Starcat publish runner

This public repository contains GitHub Actions rehearsal code only. It does not
store editorial content, production credentials, or publishing artifacts.

The **Fallback rehearsal** workflow is manually dispatched from `main`. It runs
two independent checks: a protected environment with a disposable marker and a
local submit/poll/read-back fixture, and standard HTTPS plus SHA-256 validation
of an already-public CDN object. Neither job can write to a production service.

There is no production publishing path in this repository yet. Before enabling
one, confirm hosted CDN access, keep the editorial repository private, use a
repository-scoped read identity, and enforce branch restrictions plus controlled
release credentials. Never test with production secrets or unreviewed content.

## Prepared delivery

`Deliver prepared content` accepts a full source commit and a bundle SHA-256
calculated by the trusted dispatching operator from the already approved files.
Use `ready` first; it never calls the production write endpoints. `publish`
uses a separate protected environment for each service. Only the owner can
dispatch this workflow from `main`. It does not generate or change drafts,
prepare images, or execute anything from the content repository.

The bundle hash is the SHA-256 of a compact JSON array of the SHA-256 hashes of
the exact file bytes, in this order:

- AI issue: `edition.json`, `approval.json`, `zh-Hans.md`, `en.md`
  in its edition directory.
- Weekly: the one prepared import JSON file for the issue.

Use the source commit's bytes, not a mutable checkout. The approved SHA and
bundle hash must come from the same review, not from an untrusted dispatch
request. GitHub run metadata is public; no titles, descriptions, filenames
from the source response, private documents, image redirects or API response
bodies belong in workflow outputs. This workflow uploads no artifacts.

Source access requires an organization-owned GitHub App installed only on the
content repository, with repository **Contents: read** and automatically
granted read-only Metadata. Set the App client and installation IDs via
`CONTENT_APP_CLIENT_ID` and `CONTENT_APP_INSTALLATION_ID`; store its private key
only as the `CONTENT_APP_PRIVATE_KEY` environment secret. The scoped installation
token is revoked after fetching the exact paths (otherwise it expires). Do not
substitute a personal account's CLI token. Environment secrets for publishing
are separate from the read-only readiness environment.

After connecting production credentials, `check-live` verifies the approved
historical edition's live reader state and the service's admin-read access
without submitting anything. For a bilingual AI check, supply the known
completed publish batch ID as `proof_batch`. For Weekly, leave it blank.
