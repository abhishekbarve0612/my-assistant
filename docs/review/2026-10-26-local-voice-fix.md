# Local voice repair — 26 October 2026

The reported log contained two independent failures:

- MLX Audio 0.6.1 requires the configured TTS model on `GET /v1/audio/voices`. The assistant omitted it, producing repeated 400 responses while falling back to its built-in nine voices.
- `mlx_audio.server` uses `/Users/abhishekbarve/.local/share/uv/tools/mlx-audio/bin/python`. Misaki was installed by the owner in the project's `.venv`, which cannot satisfy imports in the isolated speech tool.

## Changes

`SpeechServer.status()` now sends `params={"model": self.config.tts_model}`. Regression coverage verifies model-specific discovery and fallback for compatible servers without a voice-list endpoint. The voice-test fixture ignores the owner's `.env` so phone-host authentication settings do not leak into disposable test databases.

The existing speech tool remains on MLX Audio 0.6.1 / Python 3.14.3. Its uv tool requirements now include `misaki[en]==0.9.4` and the official `en_core_web_sm` 3.8.0 wheel. English imports and phonemization succeed. The English model was installed explicitly because Misaki otherwise attempts a first-use spaCy download through pip inside the uv tool environment.

Setup step 10 documents the correct tool-scoped dependencies. The owner's project dependency additions in pyproject.toml and uv.lock remain untouched.

## Verification

- Regression observed failing before the model-query change; final `tests/test_voice.py`: 8 passed.
- Ruff check and formatting check pass for both changed Python files; `git diff --check` passes.
- Running MLX server: model-specific discovery returns HTTP 200 and 54 voices.
- Running MLX server: neutral test phrase produces a non-silent mono 24 kHz WAV, 88,844 bytes, 1.85 seconds.
- New assistant code, using a temporary database and the real local speech server: `/api/v1/voice` returns 54 voices; `/api/v1/voice/speak` returns the WAV successfully.

The existing assistant process still reports its old nine-voice fallback; restart it with `uv run python -m assistant run` to load the code change. The running speech server already generates audio after dependency installation. No owner chats/settings were changed and no paid model requests were made.

Initial model downloads and the upstream dependency deprecation warnings in the pasted log are separate from the failure. The speech endpoint's earlier 200 was sent before its streamed body failed; it did not indicate successful synthesis.
