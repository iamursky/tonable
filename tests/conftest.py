import pytest

from tonable import drafts, study, style, taste


@pytest.fixture(autouse=True)
def own_taste_file(monkeypatch, tmp_path):
    """Tests never read or change the real files in ~/.tonable."""
    monkeypatch.setattr(taste, "PATH", tmp_path / "home" / "taste.json")
    monkeypatch.setattr(drafts, "PATH", tmp_path / "home" / "drafts.json")
    monkeypatch.setattr(study, "FOLDER", tmp_path / "home" / "studies")
    monkeypatch.setattr(style, "FOLDER", tmp_path / "home" / "models")
