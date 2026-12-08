from pathlib import Path

from app.config import Settings


def test_settings_load_env_file_independent_of_working_directory(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("STORAGE_BACKEND=local\nSTORAGE_LOCAL_ROOT=media\n", encoding="utf-8")
    working_directory = tmp_path / "backend"
    working_directory.mkdir()

    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    monkeypatch.delenv("STORAGE_LOCAL_ROOT", raising=False)
    monkeypatch.setattr(Settings, "model_config", {**Settings.model_config, "env_file": env_file})
    monkeypatch.chdir(working_directory)

    settings = Settings()
    assert settings.storage_backend == "local"
    assert settings.storage_local_root == "media"


def test_default_env_file_is_absolute_project_path():
    env_file = Path(Settings.model_config["env_file"])
    assert env_file == Path(__file__).resolve().parents[2] / ".env"
