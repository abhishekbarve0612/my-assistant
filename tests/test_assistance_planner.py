from test_stuck_help import study  # noqa: F401, F811 - shared test fixture


def test_guided_success_offers_independent_variant_without_forcing_it(study):
    s, ctx, workspace, topic, _ = study
    run = s.activities.request(
        ctx, workspace, "choose", "run", fixture_id="queue-order", topic_id=topic
    )
    hinted = s.activities.act(ctx, run["id"], {"type": "hint"}, 1, "hint")
    s.activities.act(
        ctx, run["id"], {"type": "submit", "value": "fifo"}, hinted["revision"], "answer"
    )
    suggestion = s.assistance.suggest(ctx, topic)
    assert suggestion["level"] == "independent" and suggestion["optional"]
    assert suggestion["attempt_ids"]
    variant = suggestion["reviewed_variant"]
    assert variant and variant["id"] != "queue-order"
    fresh = s.activities.request(ctx, workspace, variant["kind"], "fresh",
                                 fixture_id=variant["id"], topic_id=topic)
    assert fresh["prompt"] != run["prompt"]


def test_independent_latest_success_suggests_revisit_even_after_helped_history(study):
    s, ctx, workspace, topic, _ = study
    run = s.activities.request(ctx, workspace, "choose", "run",
                               fixture_id="queue-order", topic_id=topic)
    hinted = s.activities.act(ctx, run["id"], {"type": "hint"}, 1, "hint")
    s.activities.act(ctx, run["id"], {"type": "submit", "value": "fifo"},
                      hinted["revision"], "answer")
    variant = s.assistance.suggest(ctx, topic)["reviewed_variant"]
    assert variant
    fresh = s.activities.request(ctx, workspace, variant["kind"], "fresh",
                                 fixture_id=variant["id"], topic_id=topic)
    s.activities.act(ctx, fresh["id"], {"type": "submit", "value": "mira"}, 1, "independent")
    assert s.assistance.suggest(ctx, topic)["level"] == "revisit"


def test_unknown_and_wrong_answers_offer_choice_or_guidance(study):
    s, ctx, workspace, topic, _ = study
    assert s.assistance.suggest(ctx, topic)["level"] == "choice"
    run = s.activities.request(
        ctx, workspace, "choose", "run", fixture_id="queue-order", topic_id=topic
    )
    s.activities.act(ctx, run["id"], {"type": "submit", "value": "lifo"}, 1, "answer")
    assert s.assistance.suggest(ctx, topic)["level"] == "guided"
