"""Delivery notes for spoken interview answers: pace, fillers, length (scope review item 20)."""

from assistant.interview.delivery import fillers, for_question, summary


def item(*turns, question_id="q1"):
    return {
        "question_id": question_id,
        "spoken_turns": [{"text": t, "seconds": s} for t, s in turns],
    }


def test_fillers_are_counted_as_heard():
    found = fillers("Um, so basically, like, it's, you know, a heap. I like heaps. Uhh.")
    assert found == {"um": 1, "basically": 1, "like": 1, "you know": 1, "uh": 1}


def test_a_comfortable_answer_gets_no_notes():
    words = " ".join(["word"] * 140)  # 140 words in a minute
    got = for_question("java_spring", 1, item((words, 60)))
    assert got["pace"] == 140 and got["notes"] == [] and got["filler_rate"] == 0


def test_slow_and_a_long_stretch_are_noted():
    got = for_question("hld", 1, item((" ".join(["word"] * 300), 200)))
    assert got["pace"] == 90
    assert got["notes"][0].startswith("Slow") and "3 min 20 s" in got["notes"][1]


def test_story_answers_have_a_length_to_aim_for():
    short = for_question("hr", 1, item((" ".join(["word"] * 60), 25)))
    assert any("Short for a story answer" in n for n in short["notes"])
    long = for_question("hr", 1, item((" ".join(["word"] * 400), 170)))
    assert any("Long for a story answer (2 min 50 s)" in n for n in long["notes"])


def test_without_timing_or_speech():
    assert for_question("dsa", 1, item()) is None
    untimed = for_question("dsa", 1, item(("a few words", None)))
    assert untimed["pace"] is None and untimed["seconds"] is None
    assert summary("dsa", [item(), {"question_id": "q2", "spoken_turns": []}]) is None
