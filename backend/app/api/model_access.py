"""模型端点和凭据的共享校验面。"""
from __future__ import annotations

from app.api.schemas import ChatEndpoint
from app.core.config import deployment_allows_loopback
from app.core.errors import AppError
from app.tools.endpoint import EndpointRejection, validate_endpoint

__all__ = ["checked_credential", "checked_endpoint"]


def checked_endpoint(payload: "ChatEndpoint | dict"):
    data = payload.model_dump() if isinstance(payload, ChatEndpoint) else payload
    try:
        return validate_endpoint(data, allow_loopback=deployment_allows_loopback())
    except EndpointRejection as exc:
        raise AppError("model_unreachable", "模型端点不可用：请检查地址与部署形态。") from exc


def checked_credential(model_key: "str | None", egress: str) -> str:
    if model_key is not None and len(model_key) > 4096:
        raise AppError("invalid_argument", "模型凭据过长", {"field": "X-Model-Key"})
    if model_key is None:
        if egress == "remote":
            raise AppError("model_key_missing", "还没有配置模型凭据：请先在设置页填写 Key。")
        return ""
    if not model_key and egress == "remote":
        raise AppError("model_key_missing", "还没有配置模型凭据：请先在设置页填写 Key。")
    return model_key