"""History is dropped in blocks (V4 task H2), so the start of the window stays put for
several turns and a provider can keep reading the conversation from its cache."""

from assistant.conversations.service import HISTORY_BLOCK, HISTORY_LIMIT, history_start


def test_short_threads_send_everything():
    assert history_start(0) == 0
    assert history_start(HISTORY_LIMIT) == 0


def test_the_start_moves_a_block_at_a_time_and_never_sends_too_much():
    starts = [history_start(n) for n in range(HISTORY_LIMIT + 1, HISTORY_LIMIT + 31)]
    assert set(starts) == {10, 20, 30}
    for n in range(HISTORY_LIMIT + 1, 200):
        start = history_start(n)
        assert start % HISTORY_BLOCK == 0
        assert HISTORY_LIMIT - HISTORY_BLOCK < n - start <= HISTORY_LIMIT
