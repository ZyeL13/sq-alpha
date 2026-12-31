"""Suite-wide isolation for persisted budget state.

The shared generation budget persists to cache/generation_budget.json
in production; tests must never consume (or be blocked by) the real
file, so every test gets its own tmp budget file."""
import pytest


@pytest.fixture(autouse=True)
def _isolate_generation_budget(tmp_path, monkeypatch):
    import storage.generation_budget as gb
    monkeypatch.setattr(
        gb, "GENERATION_BUDGET_FILE",
        str(tmp_path / "generation_budget.json"))
