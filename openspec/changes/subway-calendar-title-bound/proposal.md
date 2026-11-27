# Bound generated Subway Calendar titles before approval

The latest Purchasing Exceptions Briefing run binds a 669-character generated report summary to event.summary, whose registered schema allows 200 characters. Calendar approval preparation rejects it with ACTION_INPUT_INVALID after mail and Sheets complete.

For Subway Calendar creation only, normalize oversized generated content titles before registered-schema validation and exact-payload approval. Prefer the same completed content result's title, otherwise bound the generated summary using the schema limit. Preserve descriptions, explicit inputs, timing, authority, receipts and historical runs. No hardcoded event text or schema limit. Deploy only to the dedicated Subway release.
