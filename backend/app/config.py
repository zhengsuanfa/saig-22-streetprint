"""Runtime configuration. Reads process env, then the repo-root .env (gitignored).

Secrets are never logged or returned by any endpoint; only "configured / not configured" is exposed.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
FIXTURES_DIR = REPO_ROOT / "docs" / "fixtures"
FONT_PATH = BACKEND_ROOT / "assets" / "fonts" / "ZCOOLXiaoWei-Regular.ttf"
FONT_SHA256 = "a42b620140f493db42f741351dfbf343c0936d58588ee8004b8b2a218d997ff1"
APP_VERSION = "0.1.0"


def _read_dotenv(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


@dataclass
class Settings:
    env: str
    host: str
    port: int
    data_dir: Path
    admin_token: str = field(repr=False)  # secrets never appear in a repr / traceback
    cors_origins: List[str]
    saig_base_url: str
    saig_api_key: str = field(repr=False)
    saig_image_model: str
    saig_image_size: str
    saig_timeout_s: float
    allow_judge_ai: bool
    saig_model: str = "qwen4-max"
    saig_vision_model: str = "qwen4-max"
    saig_image_timeout_s: float = 120.0
    saig_max_concurrency: int = 2
    saig_max_retries: int = 2
    saig_rate_per_min: int = 20
    saig_vision_check: bool = True
    # 火山方舟（Volcano Engine Ark）：SAIG 限流 / 无额度 / 不可用时的图像生成备用；只有 key 存在才算已配置
    volc_api_key: str = field(default="", repr=False)
    volc_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    volc_image_model: str = "doubao-seedream-4-0-20260415"
    master_px: int = 3600
    # 公开评委模式：只开放评委演示会话，管理令牌一律不认，按 IP 与总量限流（见 app/api/public_mode.py）
    public_judge: bool = False
    client_ip_header: str = ""
    public_rpm_per_ip: int = 300
    public_costly_per_ip_hour: int = 20
    public_costly_per_hour: int = 60
    public_demos_per_ip_hour: int = 10
    extra: Dict[str, str] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "streetprint.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def saig_configured(self) -> bool:
        """Text/vision chat needs base URL + key; image generation additionally needs an image model name."""
        return bool(self.saig_base_url and self.saig_api_key)

    @property
    def saig_image_configured(self) -> bool:
        return bool(self.saig_configured and self.saig_image_model)

    @property
    def is_test(self) -> bool:
        return self.env == "test"


def load_settings() -> Settings:
    file_env = {} if os.environ.get("STREETPRINT_IGNORE_DOTENV") == "1" else _read_dotenv(REPO_ROOT / ".env")

    def get(name: str, default: str = "") -> str:
        if name in os.environ:
            return os.environ[name]
        return file_env.get(name, default)

    env = get("STREETPRINT_ENV", "dev")
    default_port = "9122" if env == "test" else "8122"
    data_dir = Path(get("STREETPRINT_DATA_DIR", f"var/{env}"))
    if not data_dir.is_absolute():
        data_dir = REPO_ROOT / data_dir
    s = Settings(
        env=env,
        host=get("STREETPRINT_HOST", "127.0.0.1"),
        port=int(get("STREETPRINT_PORT", default_port)),
        data_dir=data_dir,
        admin_token=get("STREETPRINT_ADMIN_TOKEN", ""),
        cors_origins=[o.strip() for o in get("STREETPRINT_CORS_ORIGINS", "http://127.0.0.1:5122,http://127.0.0.1:6122").split(",") if o.strip()],
        saig_base_url=get("SAIG_BASE_URL", "").rstrip("/"),
        saig_api_key=get("SAIG_API_KEY", ""),
        saig_image_model=get("SAIG_IMAGE_MODEL", "qwen-image-2.0") or "qwen-image-2.0",
        saig_image_size=get("SAIG_IMAGE_SIZE", "2048x2048") or "2048x2048",
        saig_timeout_s=float(get("SAIG_TIMEOUT_S", "60") or 60),
        allow_judge_ai=get("STREETPRINT_ALLOW_JUDGE_AI", "1") == "1",  # judge demo calls real AI by default; 0 = rules only
        saig_model=get("SAIG_MODEL", "qwen4-max") or "qwen4-max",
        saig_vision_model=get("SAIG_VISION_MODEL", "") or get("SAIG_MODEL", "qwen4-max") or "qwen4-max",
        saig_image_timeout_s=float(get("SAIG_IMAGE_TIMEOUT_S", "120") or 120),
        saig_max_concurrency=max(1, int(get("SAIG_MAX_CONCURRENCY", "2") or 2)),
        saig_max_retries=min(4, max(0, int(get("SAIG_MAX_RETRIES", "2") or 2))),
        saig_rate_per_min=max(1, int(get("SAIG_RATE_PER_MIN", "20") or 20)),
        saig_vision_check=(get("SAIG_VISION_CHECK", "1") or "1") == "1",
        volc_api_key=get("VOLC_ARK_API_KEY", ""),
        volc_base_url=(get("VOLC_ARK_BASE_URL", "") or "https://ark.cn-beijing.volces.com/api/v3").rstrip("/"),
        volc_image_model=get("VOLC_ARK_IMAGE_MODEL", "") or "doubao-seedream-4-0-20260415",
        master_px=int(get("STREETPRINT_MASTER_PX", "3600")),
        public_judge=get("STREETPRINT_PUBLIC_JUDGE", "0") == "1",
        client_ip_header=(get("STREETPRINT_CLIENT_IP_HEADER", "") or "").strip(),
        public_rpm_per_ip=max(10, int(get("STREETPRINT_PUBLIC_RPM_PER_IP", "300") or 300)),
        public_costly_per_ip_hour=max(1, int(get("STREETPRINT_PUBLIC_COSTLY_PER_IP_HOUR", "20") or 20)),
        public_costly_per_hour=max(1, int(get("STREETPRINT_PUBLIC_COSTLY_PER_HOUR", "60") or 60)),
        public_demos_per_ip_hour=max(1, int(get("STREETPRINT_PUBLIC_DEMOS_PER_IP_HOUR", "10") or 10)),
    )
    for d in (s.data_dir, s.files_dir, s.tmp_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s


settings = load_settings()
