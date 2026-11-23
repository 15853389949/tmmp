"""本地附件存储服务。

项目仅本地运行：文件落在 storage/ 目录（按业务类型分目录），
数据库记录文件路径与 SHA256 哈希，防止签字件/发票被替换。
"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Attachment


def _storage_root() -> Path:
    root = Path(get_settings().storage_dir)
    if not root.is_absolute():
        root = Path.cwd() / root
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_attachment(
    db: Session,
    file: UploadFile,
    biz_type: str,
    biz_id: int,
    upload_by: str,
) -> Attachment:
    """保存上传文件到本地并登记（含 SHA256）。"""
    suffix = Path(file.filename or "").suffix[:16]
    rel_key = f"{biz_type}/{uuid.uuid4().hex}{suffix}"
    target = _storage_root() / rel_key
    target.parent.mkdir(parents=True, exist_ok=True)

    content = file.file.read()
    target.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    att = Attachment(
        biz_type=biz_type,
        biz_id=biz_id,
        file_name=file.filename or rel_key,
        object_key=rel_key,
        file_hash=digest,
        upload_by=upload_by,
        created_by=upload_by,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return att


def attachment_path(object_key: str) -> Path:
    """由 object_key 还原本地文件路径（校验路径穿越）。"""
    root = _storage_root().resolve()
    target = (root / object_key).resolve()
    if root not in target.parents and target != root:
        raise ValueError("非法附件路径")
    return target


def verify_attachment(db: Session, attachment_id: int) -> bool:
    """校验文件哈希是否与登记一致（防替换）。"""
    att = db.query(Attachment).filter(Attachment.id == attachment_id).first()
    if att is None:
        return False
    path = attachment_path(att.object_key)
    if not path.exists():
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == att.file_hash
