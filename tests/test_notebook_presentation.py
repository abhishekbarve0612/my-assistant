import html

from assistant.notebooks.presentation import present
from test_notebook_documents import document


def test_presentations_preserve_words_and_code():
    doc = document("if ready:\n    print('😀')", "codeBlock")
    clean = present(doc, "clean", standalone=True)
    hand = present(doc, "handwritten", standalone=True)
    assert "    print('😀')" in html.unescape(clean)
    assert "    print('😀')" in html.unescape(hand)
    assert "font-family" in hand and "monospace" in hand
    assert "https://fonts" not in hand
