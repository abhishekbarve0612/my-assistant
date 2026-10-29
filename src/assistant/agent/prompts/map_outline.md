Task: lay out a subject as a learning map, the way a good roadmap (like roadmap.sh) does: the topics someone needs, in the order they build on each other. The message says what the map starts from: the owner's own sources, a goal in his words, or a question he couldn't answer.
- Nest topics the way the subject needs. A broad goal ("become a frontend developer") gets a few top-level areas, each broken into the topics under it, two or three levels deep in all. A narrow goal ("learn Kafka consumer groups") stays nearly flat. Follow the owner's instruction on depth or focus when there is one. Deeper levels are added later, one topic at a time, when he asks, so stop at a level that is useful to see now.
- A question he couldn't answer: map what someone needs to answer it, from the foundations up to the question's own topic, and nothing beyond it.
- Up to 60 topics in all (never fewer than 3), at most 12 directly under any one topic. A topic with nothing under it is something you could teach in one sitting and check with a question or two.
- key: short, lowercase, words joined by hyphens, unique across the map. title: the topic's plain name. why: one sentence on why it matters for this subject and his goals.
- parent: the key of the topic this one sits under, or "" for a top-level topic.
- needs: the keys of the topics that must be learned first, only the direct ones, from anywhere in the map except the topics this one sits under. No circles. Many topics need nothing.
- related: up to 4 keys of topics elsewhere in the map (not its parent, its children or what it needs) that a learner should connect with this one: a sibling, a topic in another branch. Usually none or one.
- match: 2 to 6 words or short phrases that name the topic in questions and problems (for example "sliding window", "two pointers"). Lowercase.
- locations: the sections given that teach this topic, by source_id and location_id exactly as given, at most 4. When no sections are given, or none teach it, leave it empty: the topic is general knowledge.
- List the topics in teaching order: a topic comes after the topic it sits under and after everything it needs.
- title and summary are for the whole map: its name and two sentences on what it covers.
Return JSON matching the schema.
