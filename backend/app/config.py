from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PayMode = Literal["qrcode", "wechat_v3", "mock"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    app_domain: str = Field(default="http://127.0.0.1:5177")

    database_url: str = Field(default="sqlite+aiosqlite:///./data/demo.db")
    redis_url: str = Field(default="")

    jwt_secret: str = Field(default="dev-change-me-to-a-strong-secret-key-32chars")
    jwt_expire_hours: int = Field(default=24 * 7)

    pay_mode: PayMode | None = None
    wechat_mock_mode: bool = Field(default=True)
    wechat_mp_app_id: str = Field(default="")
    wechat_mp_app_secret: str = Field(default="")

    wechat_pay_mch_id: str = Field(default="")
    wechat_pay_api_v3_key: str = Field(default="")
    wechat_pay_cert_serial_no: str = Field(default="")
    wechat_pay_private_key_path: str = Field(default="./certs/apiclient_key.pem")
    wechat_pay_public_key_id: str = Field(default="")
    wechat_pay_public_key_path: str = Field(default="./certs/pub_key.pem")
    wechat_pay_notify_url: str = Field(default="")

    order_pay_timeout_minutes: int = Field(default=30)
    pay_review_remind_hours: int = Field(default=24, gt=0)
    auto_complete_days: int = Field(default=15)

    wecom_webhook_url: str = Field(default="")
    wecom_mention_mobiles: str = Field(default="")
    ship_remind_hours: str = Field(default="4,24")

    company_name: str = Field(default="方寸集物演示商城")
    company_license_info: str = Field(default="虚构品牌 · 作品展示")
    service_phone: str = Field(default="")

    upload_dir: str = Field(default="./uploads")
    enable_scheduler: bool = Field(default=True)

    @field_validator("pay_mode", mode="before")
    @classmethod
    def empty_pay_mode(cls, value: str | None) -> str | None:
        return value.strip() or None if isinstance(value, str) else value

    @property
    def effective_pay_mode(self) -> PayMode:
        return self.pay_mode or ("mock" if self.wechat_mock_mode else "wechat_v3")

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def mention_mobile_list(self) -> list[str]:
        return [m.strip() for m in self.wecom_mention_mobiles.split(",") if m.strip()]

    @property
    def ship_remind_hour_levels(self) -> list[int]:
        levels: list[int] = []
        for item in self.ship_remind_hours.split(","):
            item = item.strip()
            if item.isdigit():
                val = int(item)
                if val > 0:
                    levels.append(val)
        return sorted(set(levels))

    def validate_safety(self) -> None:
        if self.is_production and self.effective_pay_mode == "mock":
            raise RuntimeError(
                "安全检查失败：APP_ENV=production 时禁止使用 mock 支付，服务拒绝启动！"
            )
        if self.is_production and "change-me" in self.jwt_secret:
            raise RuntimeError(
                "安全检查失败：生产环境必须配置强随机 JWT_SECRET！"
            )

    def ensure_dirs(self) -> None:
        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite"):
            # Extract sqlite path like sqlite+aiosqlite:///./data/demo.db
            raw_path = self.database_url.split("///", 1)[-1]
            if raw_path and raw_path != ":memory:":
                Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
