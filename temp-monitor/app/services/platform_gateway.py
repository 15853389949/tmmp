"""乙方平台只读网关：登录、验证码注册、指定时点数据查询。

平台登录请求使用其前端公开协议：AES(ECB)+RSA(PKCS1 v1.5)。
本模块不保存明文密码，不写平台数据，只查询指定时间截面的室温列表。
"""
from __future__ import annotations

import base64
import json
import os
import random
import time
from pathlib import Path
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.services.monitor_importer import coerce_collect_time

BASE_URL = "http://218.58.124.158:8060"
AUTH_PREFIX = "/AuthManager/"
DATA_PREFIX = "/ScaleWebService/"
KEY_FILE = Path(__file__).resolve().parents[2] / "platform_credential.key"

# 平台对无有效数据的测点会返回 "-"；这类行允许保留，但不得写为有效测温记录。
NO_DATA_TIME_MARKERS = {"", "-", "--", "—", "无", "null", "none"}

_AES_KEY = base64.b64decode("Q01EJjEzQjMy" + "RjAxOSY5QQ==")
_RSA_PUBLIC_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAy+jEC/tiCy3x/pg82ca+GvWwVWHVwPt9Q6WMNy50"
    "NqjHmXmrt1Ukuvl6h15hfEhbTgI0iUjD6Ccf7p7KxduUWKObV3lj3mLuKz9K1pmEmJC7hQQAUvyM0FPM+Trclg0"
    "3jWl4GT3umnV1bFQTMmGp04vdUIAJ8clvWvN7LOgq7ufkptGwpuQDM7osCQrVZAvR7kkkYJ1vJu8vZgTqZoKu2WV"
    "FXJBy9q9Lg8nckRZC6XayhxjMPZefQquzaCQ8JQFkhQIVzy+w0J3y6UlbTp3QAzwJS/jGdvCsb50maWMlTAf7zyTz"
    "x5WG1TSDC4P9nYMG38Yd1PA7LyfW2bJs0PXJwQIDAQAB"
)


class PlatformGatewayError(RuntimeError):
    """平台网关错误。"""


class PlatformAuthError(PlatformGatewayError):
    """登录失败或验证码错误。"""


def _fernet() -> Fernet:
    if not KEY_FILE.exists():
        key = Fernet.generate_key()
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
    return Fernet(KEY_FILE.read_bytes())


def encrypt_password(password: str) -> str:
    return _fernet().encrypt(password.encode("utf-8")).decode("ascii")


def decrypt_password(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise PlatformGatewayError("平台凭据无法解密，请重新配置") from exc


def _aes_encrypt(text: str) -> str:
    data = text.encode("utf-8")
    pad_len = 16 - len(data) % 16
    data += bytes([pad_len]) * pad_len
    encryptor = Cipher(algorithms.AES(_AES_KEY), modes.ECB()).encryptor()
    return base64.b64encode(encryptor.update(data) + encryptor.finalize()).decode("ascii")


def _aes_decrypt(text: str) -> str:
    decryptor = Cipher(algorithms.AES(_AES_KEY), modes.ECB()).decryptor()
    data = decryptor.update(base64.b64decode(text)) + decryptor.finalize()
    return data[:-data[-1]].decode("utf-8")


def _rsa_encrypt(text: str) -> str:
    key = serialization.load_der_public_key(base64.b64decode(_RSA_PUBLIC_KEY))
    return base64.b64encode(key.encrypt(text.encode("utf-8"), padding.PKCS1v15())).decode("ascii")


def _compact(data: dict[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


class PlatformGateway:
    """一次在线读取会话。"""

    def __init__(self, timeout: float = 30.0):
        self.client = httpx.Client(base_url=BASE_URL, timeout=timeout, follow_redirects=True)
        self.token = ""
        self.user_id = 0
        self.company_id = 1

    def close(self) -> None:
        self.client.close()

    def login(self, username: str, password: str, captcha: str | None = None) -> None:
        timestamp = str(int(time.time() * 1000))
        if captcha:
            if not captcha.strip().lstrip("-").isdigit():
                raise PlatformAuthError("验证码答案必须为数字")
            answer = int(captcha.strip())
            captcha_mode = "manual"
        else:
            a, b = random.randint(1, 9), random.randint(1, 9)
            answer = a + b
            captcha_mode = f"auto({a}+{b})"

        verify_payload = _rsa_encrypt(_compact({"time": timestamp, "code": answer}))
        verify = self.client.post(
            AUTH_PREFIX + "account/setverifyCode",
            data={"encryptParam": verify_payload},
        )
        if verify.status_code != 200:
            raise PlatformAuthError("平台验证码注册失败")

        login_payload = _rsa_encrypt(
            _aes_encrypt(
                _compact(
                    {
                        "username": username,
                        "password": password,
                        "time": timestamp,
                        "code": answer,
                    }
                )
            )
        )
        response = self.client.post(
            AUTH_PREFIX + "account/login",
            content=login_payload,
            headers={"Content-Type": "application/json;charset=UTF-8"},
        )
        if response.status_code != 200 or not response.text:
            raise PlatformAuthError("平台登录失败")
        try:
            raw = response.text.strip()
            if raw.startswith("{"):
                message = json.loads(raw).get("msg") or "平台登录失败"
                raise PlatformAuthError(str(message))
            result = json.loads(_aes_decrypt(raw))
        except PlatformAuthError:
            raise
        except Exception as exc:
            raise PlatformAuthError("平台登录响应无法解析") from exc

        self.token = str(result.get("Accesstoken") or "")
        self.user_id = int(result.get("userId") or 0)
        if not self.token or not self.user_id:
            raise PlatformAuthError("平台账号或密码错误")
        self.captcha_mode = captcha_mode

    def resolve_company(self) -> None:
        response = self.client.post(
            DATA_PREFIX + "baseq/getUserCompany",
            params={"userId": self.user_id},
            headers={"Bearer": self.token},
        )
        if response.status_code != 200:
            raise PlatformGatewayError("平台公司信息读取失败")
        companies = response.json()
        if not isinstance(companies, list) or not companies:
            raise PlatformGatewayError("平台账号未绑定公司")
        selected = next(
            (c for c in companies if "泰和热力" in str(c.get("CompanyName") or "")),
            companies[0],
        )
        self.company_id = int(selected.get("Id") or 1)

    def fetch_time_slice(self, requested_time) -> list[dict[str, Any]]:
        """查询指定日期+时间的全部测点数据，只返回原始行。"""
        search_date = requested_time.strftime("%Y-%m-%d %H:%M:%S")
        rows: list[dict[str, Any]] = []
        page_num = 1
        total = None
        while True:
            params = {
                "userId": self.user_id,
                "companyId": self.company_id,
                "company_id": self.company_id,
                "search_date": search_date,
                "online_state": "",
                "is_supply": "",
                "room_is_valid": "0",
                "pageSize": "200",
                "pageNum": str(page_num),
                "orderByColumn": "",
                "isAsc": "",
            }
            response = self.client.post(
                DATA_PREFIX + "cwdh/roomTempQueryController/getRoomTempDataList",
                data=params,
                headers={"Bearer": self.token},
            )
            if response.status_code != 200:
                raise PlatformGatewayError("平台数据查询失败")
            result = response.json()
            if result.get("code") != 200:
                raise PlatformGatewayError(str(result.get("msg") or "平台数据查询失败"))
            total = int(result.get("total") or 0)
            batch = result.get("rows") or []
            rows.extend(batch)
            if len(rows) >= total or not batch:
                break
            page_num += 1
        if not rows:
            raise PlatformGatewayError(f"平台在 {search_date} 没有数据")

        selected = requested_time.replace(microsecond=0)
        for row in rows:
            raw_time = str(row.get("temp_data_time") or "").strip()
            if raw_time.lower() in NO_DATA_TIME_MARKERS:
                continue
            try:
                actual = coerce_collect_time(raw_time)
            except ValueError as exc:
                raise PlatformGatewayError(
                    f"平台返回时间格式无法识别：{raw_time}，已终止写入"
                ) from exc
            if actual != selected:
                raise PlatformGatewayError(
                    f"平台返回时间 {raw_time} 与所选时间 {search_date} 不一致，已终止写入"
                )
        return rows
