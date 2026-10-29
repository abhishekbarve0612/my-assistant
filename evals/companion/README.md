# Companion evaluation inputs

`scenarios.json` freezes twelve synthetic scenarios across six areas before implementation. Mechanical assertions belong in focused API/service tests; human questions require reviewing real outputs and never count as demo passes. The scenarios contain no owner data.

Existing runner: `python -m evals.v1.run --demo --feel`. Live evaluation uses that runner with explicit `--live --budget-usd`; no new spending runner is added. Run CLI demo checks from a temporary directory with this repository on PYTHONPATH to avoid reading the owner's .env. Tests ignore dotenv through tests/conftest.py; settings-specific tests may still pass an explicit _env_file.

Do not edit frozen prompts to improve results. Record missing functionality as not_available, failures as failures, and unperformed human assessments as pending. Planned workflow observers will reference these stable scenario IDs.
