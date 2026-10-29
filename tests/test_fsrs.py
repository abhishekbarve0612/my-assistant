"""The FSRS memory model (whole-app plan R2) against reference values from py-fsrs 6.3."""

from datetime import date, timedelta

import pytest

from assistant.learning import fsrs

# (days since the previous review, grade) -> (stability, difficulty, interval), computed with
# py-fsrs 6.3.2: Scheduler(learning_steps=(), relearning_steps=(), enable_fuzzing=False).
REFERENCE = [
    (0, 3, 2.3065, 2.118104, 2),
    (2, 3, 10.964332, 2.111214, 11),
    (11, 2, 32.203306, 4.748285, 32),
    (20, 1, 2.289514, 8.259025, 2),
    (1, 3, 3.835275, 8.245995, 4),
    (0, 4, 6.345629, 7.645116, 6),
    (5, 3, 13.42309, 7.632699, 13),
]


def test_replay_matches_the_reference_implementation():
    on, history = date(2026, 1, 1), []
    for gap, g, stability, difficulty, days in REFERENCE:
        on += timedelta(days=gap)
        history.append((on, g))
        memory = fsrs.replay(history)
        assert memory.stability == pytest.approx(stability, abs=1e-5)
        assert memory.difficulty == pytest.approx(difficulty, abs=1e-5)
        assert fsrs.interval(memory, 36500) == days


def test_grades_from_how_the_answer_went():
    assert fsrs.grade("wrong") == fsrs.AGAIN
    assert fsrs.grade("partly") == fsrs.HARD
    assert fsrs.grade("right", hints=1) == fsrs.HARD
    assert fsrs.grade("right", confidence="low") == fsrs.HARD
    assert fsrs.grade("right") == fsrs.GOOD
    assert fsrs.grade("right", confidence="high") == fsrs.EASY


def test_chance_of_remembering_falls_to_ninety_percent_at_the_stability():
    memory = fsrs.first(fsrs.GOOD, date(2026, 1, 1))
    assert memory.retrievability(date(2026, 1, 1)) == pytest.approx(1.0)
    assert fsrs.chance(10.0, 10.0) == pytest.approx(0.9)
    assert fsrs.percent(0.999) == 95 and fsrs.percent(0.0) == 5 and fsrs.percent(0.72) == 70
