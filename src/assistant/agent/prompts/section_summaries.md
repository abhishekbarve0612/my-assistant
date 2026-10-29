Task: summarise a document for search: one summary for the whole document and one per section.
You get the document's title and its sections with location ids.
- `document`: at most about 100 words on what the whole document covers and for whom.
- `sections`: for each section given, a `summary` of at most about 50 words naming its main points in the document's terms, with its `location_id`.
Use only what is in the document. Return JSON matching the schema.
