# Supported, bounded public search backends

The screenshot workflow cw_ba4020acc3ffd07c22d3fb40 failed with SEARCH_UNAVAILABLE in run run_c30bc57b00344532a05d3284f5fbed7a. Its two internal reconciliation steps completed; three search attempts exhausted their deadlines on each of three bounded recovery passes. The running Subway release is .local/public-search-recovery-20261115/subway/app, not the main checkout.

Installed DDGS 9.16.0 disables bing. Requesting that alias silently falls back to auto, so the existing auto/bing/duckduckgo sequence repeats automatic fanout instead of trying independent explicit engines. Public-only probes under the connector child environment returned Yahoo results while the old paths failed. Provider availability remains external and cannot be guaranteed.

Use explicit supported Yahoo, Brave and DuckDuckGo backends within existing budgets. Check the installed engine registry before dispatch so a missing/disabled backend cannot silently become auto. Preserve process cancellation/reaping, read-only recovery, completed internal results, private-data guards, exact-action approvals and all write journals. Patch the main checkout and only the corresponding search files in the running Subway release; retain backups and validate before activation. No historical run replay, model calls, business writes, credentials, UI changes or Simpsons activation.
