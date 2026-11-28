# Keep sentence-ending full stops outside email hyperlinks

The email HTML formatter includes a following full stop in spreadsheet URLs,
turning `/edit` into `/edit.`. Exclude trailing full stops from the anchor while
preserving visible punctuation and the original plain-text body. Scope is the
existing email formatter and its MIME regression check; no provider writes.
