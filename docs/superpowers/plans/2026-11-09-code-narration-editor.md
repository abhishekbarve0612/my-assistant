# Code narration and temporary inline editing

Owner approved the proposed behavior and requested implementation, clarifying that editing stays inside the existing code box.

1. Add a bounded, inert convention linking hidden spoken explanations to displayed code. Generate both in the original model response. Keep display and speech interpretation consistent, including recovered unfenced Java. Legacy replies receive a neutral fallback rather than an invented explanation.
2. Add syntax highlighting and temporary editing inside each existing code box, preserving original saved text. Copy uses current editor contents; Reset restores original. Do not execute code or send edits to the model. Keep normal keyboard editing accessible and avoid trapping Tab unexpectedly.
3. Test hidden-content filtering, ordered speech substitution, streaming/incomplete annotations, legacy snippets, literal code safety, editing/copy/reset and preservation of original source.
4. Independently review the integrated changes, run appropriate web/backend checks, build a fresh self-contained Mac bundle, run packaged audio checks, update the installed app with rollback retained, and visually verify behavior without changing personal conversations.
