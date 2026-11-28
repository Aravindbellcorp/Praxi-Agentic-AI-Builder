- [x] Reproduce a sentence-ending spreadsheet link in the existing MIME test.
- [x] Keep trailing full stops outside generated HTML hyperlinks.
- [x] Verify MIME/connector tests, shared contracts and patch whitespace.

Verification: 36 connector/selected-account tests passed; shared contracts and
`git diff --check` passed. The saved affected email also reproduces the corrected
exact spreadsheet URL offline.

Deployed to Subway at 2026-11-28 15:20:43 UTC using the isolated
`.local/mail-link-hotfix-20261128T151227Z/app` release. Only
`connector_extension/mail_format.py` differs from the previous active source.
184 backend and 6 isolated PostgreSQL checks passed. An initial disposable
SQL_ASCII database caused six setup failures; they passed after recreating only
the test database as UTF8, with unchanged source and original successful stages
retained. Authenticated session and worker-health returned 200; database identity
was retained. No email was sent. Exact activation and rollback references are in
the private release's `deployment-result.json`.
