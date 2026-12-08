from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import create_access_token
from app.models.entities import OAuthState, WechatUser


def _safe_redirect_path(path: str | None) -> str:
    if not path or not path.startswith("/"):
        return "/customer-buy"
    # 防止开放重定向
    if path.startswith("//"):
        return "/customer-buy"
    return path


def _build_frontend_url(path: str, sale_id: str | None, live_id: str | None, token: str | None = None) -> str:
    settings = get_settings()
    base = settings.app_domain.rstrip("/")
    params: dict[str, str] = {}
    if sale_id:
        params["saleId"] = sale_id
    if live_id:
        params["liveId"] = live_id
    qs = f"?{urlencode(params)}" if params else ""
    frag = f"#token={token}" if token else ""
    return f"{base}{_safe_redirect_path(path)}{qs}{frag}"


async def upsert_wechat_user(
    session: AsyncSession,
    openid: str,
    sale_id: str | None = None,
) -> WechatUser:
    user = await session.scalar(select(WechatUser).where(WechatUser.openid == openid))
    if user is None:
        user = WechatUser(openid=openid, first_sale_id=sale_id or None)
        session.add(user)
        await session.flush()
    elif not user.first_sale_id and sale_id:
        # 仅首次绑定，已有值后不再覆盖
        user.first_sale_id = sale_id
        await session.flush()
    return user


async def create_oauth_url(
    session: AsyncSession,
    sale_id: str | None,
    live_id: str | None,
    redirect_path: str = "/customer-buy",
    mock_openid: str = "mock_openid_001",
) -> dict:
    settings = get_settings()
    safe_path = _safe_redirect_path(redirect_path)

    if settings.effective_pay_mode == "mock":
        user = await upsert_wechat_user(session, mock_openid, sale_id)
        await session.commit()
        token = create_access_token(
            subject=user.openid,
            scope="h5",
            extra={"uid": user.id},
        )
        return {
            "mock": True,
            "token": token,
            "openid": user.openid,
            "auth_url": _build_frontend_url(safe_path, sale_id, live_id, token=token),
        }

    state_str = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    session.add(
        OAuthState(
            state=state_str,
            sale_id=sale_id or None,
            live_id=live_id or None,
            redirect_path=safe_path,
            used=False,
            expires_at=expires_at,
        )
    )
    await session.commit()

    callback_url = f"{settings.app_domain.rstrip('/')}/api/wechat/callback"
    qs = urlencode(
        {
            "appid": settings.wechat_mp_app_id,
            "redirect_uri": callback_url,
            "response_type": "code",
            "scope": "snsapi_base",
            "state": state_str,
        }
    )
    auth_url = f"https://open.weixin.qq.com/connect/oauth2/authorize?{qs}#wechat_redirect"
    return {"mock": False, "auth_url": auth_url}


async def handle_oauth_callback(
    session: AsyncSession,
    code: str,
    state_str: str,
) -> str:
    settings = get_settings()
    record = await session.scalar(select(OAuthState).where(OAuthState.state == state_str))
    now = datetime.now(timezone.utc)
    if record is None or record.used:
        raise ValueError("无效或已使用的授权 state")
    expires = record.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        raise ValueError("授权 state 已过期，请重新打开链接")

    record.used = True
    await session.flush()

    if settings.effective_pay_mode == "mock":
        openid = "mock_openid_001"
    else:
        url = "https://api.weixin.qq.com/sns/oauth2/access_token"
        params = {
            "appid": settings.wechat_mp_app_id,
            "secret": settings.wechat_mp_app_secret,
            "code": code,
            "grant_type": "authorization_code",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, params=params)
            data = resp.json()
        openid = data.get("openid")
        if not openid:
            raise ValueError(f"微信换取 OpenID 失败: {data}")

    user = await upsert_wechat_user(session, openid, record.sale_id)
    await session.commit()

    token = create_access_token(
        subject=user.openid,
        scope="h5",
        extra={"uid": user.id},
    )
    return _build_frontend_url(record.redirect_path, record.sale_id, record.live_id, token=token)
