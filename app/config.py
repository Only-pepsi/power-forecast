import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _env_date(name, default):
    raw = os.environ.get(name, default).strip()
    try:
        datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        raise ValueError("%s 必须为 YYYY-MM-DD" % name) from None
    return raw


def load_env_file():
    """读取项目根 .env；已存在的环境变量优先。"""
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def load_config():
    load_env_file()
    analysis_start = _env_date("ANALYSIS_START_DATE", "2015-01-03")
    analysis_end = _env_date("ANALYSIS_END_DATE", "2016-08-31")
    if analysis_start > analysis_end:
        raise ValueError("ANALYSIS_START_DATE 不能晚于 ANALYSIS_END_DATE")
    return {
        "ENV_NAME": os.environ.get("APP_ENV", "development"),
        "DB_HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "DB_PORT": int(os.environ.get("DB_PORT", "3306")),
        "DB_NAME": os.environ.get("DB_NAME", "power_mvp"),
        "DB_USER": os.environ.get("DB_USER", "power_app"),
        "DB_PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "DB_CHARSET": os.environ.get("DB_CHARSET", "utf8mb4"),
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev-secret-local-only"),
        "ANALYSIS_START_DATE": analysis_start,
        "ANALYSIS_END_DATE": analysis_end,
        "FORECAST_MODEL_PATH": os.environ.get(
            "FORECAST_MODEL_PATH",
            str(
                ROOT
                / "models"
                / "forecast_lightgbm_train_2016-05-31_seed42.joblib"
            ),
        ),
    }
