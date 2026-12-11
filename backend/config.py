import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = Path(os.getenv("BOLE_CONFIG_FILE", ROOT / "config.json")).resolve()


def _load_config_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"无法读取配置文件 {path}：{error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"配置文件 {path} 顶层必须是 JSON 对象。")
    return data


def _env(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip() != "":
            return value.strip()
    return None


def _parse_ssl_verify(value: Any) -> bool | str:
    if isinstance(value, bool):
        return value
    cleaned = str(value).strip()
    lowered = cleaned.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return cleaned


_file_config = _load_config_file(CONFIG_FILE)
_db_config = _file_config.get("database") if isinstance(_file_config.get("database"), dict) else {}
_model_config = _file_config.get("model") if isinstance(_file_config.get("model"), dict) else {}

DATA_DIR = Path(os.getenv("BOLE_DATA_DIR", ROOT / ".local" / "data")).resolve()
DATABASE_URL = (_env("BOLE_DATABASE_URL") or str(_db_config.get("url") or "").strip())
if not DATABASE_URL:
    raise ValueError("请在 config.json 的 database.url 或环境变量 BOLE_DATABASE_URL 中配置数据库连接。")
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix("postgresql://")
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix("postgres://")

MODEL_MODE = (_env("BOLE_MODEL_MODE") or str(_model_config.get("mode") or "mock")).strip().lower()
MODEL_NAME = (_env("BOLE_MODEL", "BOLE_QWEN_MODEL") or str(_model_config.get("name") or "qwen-plus")).strip()
MODEL_URL = (
    _env("BOLE_BASE_URL", "BOLE_QWEN_BASE_URL") or str(_model_config.get("base_url") or "")
).strip().rstrip("/")
MODEL_API_KEY = (_env("BOLE_API_KEY", "DASHSCOPE_API_KEY") or str(_model_config.get("api_key") or "")).strip()

_raw_verify = _env("BOLE_MODEL_VERIFY_SSL")
if _raw_verify is not None:
    MODEL_VERIFY_SSL: bool | str = _parse_ssl_verify(_raw_verify)
elif "verify_ssl" in _model_config and _model_config["verify_ssl"] is not None:
    MODEL_VERIFY_SSL = _parse_ssl_verify(_model_config["verify_ssl"])
else:
    MODEL_VERIFY_SSL = MODEL_MODE == "qwen"

_raw_timeout = _env("BOLE_MODEL_TIMEOUT")
MODEL_TIMEOUT = float(_raw_timeout if _raw_timeout is not None else _model_config.get("timeout", 120))

_raw_effort = _env("BOLE_MODEL_REASONING_EFFORT")
if _raw_effort is not None:
    MODEL_REASONING_EFFORT = _raw_effort.lower()
elif _model_config.get("reasoning_effort") is not None:
    MODEL_REASONING_EFFORT = str(_model_config["reasoning_effort"]).strip().lower()
else:
    MODEL_REASONING_EFFORT = ""

MAIL_MODE = os.getenv("BOLE_MAIL_MODE", "mock").lower()
ALLOWED_HOSTS = [host.strip() for host in os.getenv(
    "BOLE_ALLOWED_HOSTS", "localhost,127.0.0.1",
).split(",") if host.strip()]
AUTH_USER = os.getenv("BOLE_AUTH_USER", "")
AUTH_PASSWORD = os.getenv("BOLE_AUTH_PASSWORD", "")
if bool(AUTH_USER) != bool(AUTH_PASSWORD):
    raise ValueError("BOLE_AUTH_USER and BOLE_AUTH_PASSWORD must be configured together")
MAX_UPLOAD = 10 * 1024 * 1024
MAX_TEXT = 60_000


if MAIL_MODE not in {"mock", "smtp"}:
    raise ValueError("BOLE_MAIL_MODE must be mock or smtp")
if MODEL_MODE != "mock" and urlsplit(MODEL_URL).scheme not in {"http", "https"}:
    raise ValueError("请在 config.json 的 model.base_url 或环境变量 BOLE_BASE_URL 中配置有效的 HTTP/HTTPS 地址。")
if MODEL_MODE == "qwen" and urlsplit(MODEL_URL).scheme != "https":
    raise ValueError("BOLE_MODEL_MODE=qwen 时 model.base_url 必须使用 HTTPS。")
