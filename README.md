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
