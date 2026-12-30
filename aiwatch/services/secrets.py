"""DPAPI 加解密：用于 QQ 官方机器人 AppSecret 的落盘保护。

格式：`dpapi:<base64>`；明文以 `plain:` 前缀或裸文本表示（兼容手改配置）。
DPAPI 不可用时降级为明文，并在返回值中标注，由调用方决定是否提示。
"""

from __future__ import annotations

import base64
import logging

log = logging.getLogger(__name__)

PREFIX = "dpapi:"


def _crypt_protect(data: bytes) -> bytes | None:
    try:
        import win32crypt  # type: ignore

        blob = win32crypt.CryptProtectData(data, "AIWatch", None, None, None, 0)
        return blob
    except Exception as exc:  # noqa: BLE001 - 任何 DPAPI 失败都降级
        log.debug("DPAPI 加密不可用: %s", exc)
        return None


def _crypt_unprotect(blob: bytes) -> bytes | None:
    try:
        import win32crypt  # type: ignore

        return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1]
    except Exception as exc:  # noqa: BLE001
        log.debug("DPAPI 解密不可用: %s", exc)
        return None


def protect(secret: str) -> str:
    """加密为 `dpapi:<b64>`；失败返回明文。"""
    if not secret:
        return ""
    raw = _crypt_protect(secret.encode("utf-8"))
    if raw is None:
        return secret
    return PREFIX + base64.b64encode(raw).decode("ascii")


def unprotect(stored: str) -> str:
    """解密；非 dpapi 前缀原样返回。"""
    if not stored or not stored.startswith(PREFIX):
        return stored
    try:
        blob = base64.b64decode(stored[len(PREFIX) :])
    except (ValueError, TypeError):
        return ""
    raw = _crypt_unprotect(blob)
    if raw is None:
        return ""
    return raw.decode("utf-8", errors="replace")


def is_protected(stored: str) -> bool:
    return bool(stored) and stored.startswith(PREFIX)
