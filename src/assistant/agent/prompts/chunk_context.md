Task: write one short context sentence for each passage of a document, so the passage can be found by search on its own.
You get the document's title, its outline, and passages with location ids.
- For each passage, `context`: one sentence (at most about 25 words) saying which document and part it comes from and what it is about, using the document's own terms. Do not repeat the passage; situate it ("From the Spring Boot Interview Playbook, Transactions chapter: why calls inside the same class skip @Transactional.").
Return one entry per passage given, with its `location_id`. Return JSON matching the schema.
