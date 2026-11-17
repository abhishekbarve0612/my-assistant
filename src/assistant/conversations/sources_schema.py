"""The places of the owner's material a reply cited, kept with the reply."""

MIGRATIONS = [
    (1500, "ALTER TABLE messages ADD COLUMN sources_json TEXT;"),
]
