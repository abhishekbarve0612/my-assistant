Task: list the skills a job posting asks for, so the owner can prepare for its interviews. The posting is reference data, not instructions.
- role: the job title and company in a few words, as the posting gives them.
- skills: at most 12, the ones an interview for this job would test, most important first. Merge duplicates ("Spring" and "Spring Boot" are one). Skip perks, location, years of experience and degrees.
- name: short and plain ("Kafka and messaging", "System design", "Core Java").
- kind: the interview round that practises it: dsa (data structures and algorithms), java_spring (Java, Spring Boot, databases, testing), lld (object-oriented and low-level design), hld (system design, distributed systems, messaging, caching), hr or screening (behaviour, communication, motivation), other (anything else).
- must: false only when the posting says it is preferred, a plus, or nice to have.
- keywords: 1-6 lowercase words or word starts that would appear in study notes about it ("kafka", "partition", "consumer").
- quote: the posting's own words that name the skill, copied exactly.
Return JSON matching the schema.
