# -*- coding: utf-8 -*-
"""集中配置：从项目根目录 .env 读取，缺省值保证 pytest / 首次运行可直接跑。"""
import os
import pathlib
import secrets

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def _load_dotenv():
    path = BASE_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()

DB_URL = os.getenv("DATABASE_URL", "sqlite:///" + (DATA_DIR / "ticket_agent.db").as_posix())
JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
if not JWT_SECRET:
    JWT_SECRET = secrets.token_urlsafe(48)
    print("[config] 未设置 JWT_SECRET，已生成临时随机密钥（重启后登录态失效）；生产请在 .env 设置 >=32 字节随机串")
elif len(JWT_SECRET.encode("utf-8")) < 32:
    raise RuntimeError('JWT_SECRET 长度不足（至少 32 字节）：可用 python -c "import secrets; print(secrets.token_urlsafe(48))" 生成')
JWT_ALG = "HS256"
JWT_TTL_MINUTES = int(os.getenv("JWT_TTL_MINUTES", "720"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",")
    if origin.strip()
]

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
LLM_ENABLED = os.getenv("LLM_ENABLED", "1") != "0"

# 自动/建议/转人工 的决策阈值（可在 .env 覆盖，面试时可讲"为什么是这三个数"）
AUTO_CONFIDENCE = float(os.getenv("AUTO_CONFIDENCE", "0.80"))
AUTO_MAX_AMOUNT = float(os.getenv("AUTO_MAX_AMOUNT", "300"))
RETRIEVE_TOP_K = int(os.getenv("RETRIEVE_TOP_K", "3"))
RETRIEVE_MIN_SCORE = float(os.getenv("RETRIEVE_MIN_SCORE", "3.0"))
