import pytest

from tonable import taste


@pytest.fixture(autouse=True)
def own_taste_file(monkeypatch, tmp_path):
    """Tests never read or change the real taste profile of this computer."""
    monkeypatch.setattr(taste, "PATH", tmp_path / "home" / "taste.json")
