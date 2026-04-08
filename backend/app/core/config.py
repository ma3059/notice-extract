from pydantic_settings import BaseSettings
from pydantic import BaseModel
import yaml
import os
from pathlib import Path


def _default_root() -> Path:
    env_root = os.getenv("NOTICE_EXTRACT_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[3]

class AppCfg(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8002

class PathsCfg(BaseModel):
    data_dir: str
    tasks_dir: str
    cache_dir: str
    tmp_dir: str
    prompts_dir: str

class TaskCfg(BaseModel):
    id_prefix: str = "task"
    keep_days: int = 7
    allow_overwrite: bool = False

class Settings(BaseSettings):
    app: AppCfg
    paths: PathsCfg
    task: TaskCfg

def _load_yaml(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _default_app_config() -> str:
    root = _default_root()
    candidates = [
        os.getenv("APP_CONFIG"),
        str(root / "configs" / "app.yaml"),
        "/app/configs/app.yaml",
        "configs/app.yaml",
    ]
    for p in candidates:
        if not p:
            continue
        if Path(p).exists():
            return p
    return str(root / "configs" / "app.yaml")


APP_CONFIG = _default_app_config()
settings = Settings(**_load_yaml(APP_CONFIG))
