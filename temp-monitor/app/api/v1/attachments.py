"""附件接口：本地签字件/发票/账单上传、下载、哈希校验。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, require_any_member
from app.database import get_db
from app.models import Attachment
from app.services.attachment import attachment_path, save_attachment, verify_attachment

router = APIRouter()


class AttachmentOut(BaseModel):
    id: int
    biz_type: str
    biz_id: int
    file_name: str
    file_hash: str
    upload_by: str

    model_config = {"from_attributes": True}


@router.post("/upload", response_model=AttachmentOut, status_code=201, summary="上传附件（签字件/发票/账单）")
def upload(
    biz_type: str,
    biz_id: int,
    file: UploadFile = File(...),
    current: CurrentUser = Depends(require_any_member),
    db: Session = Depends(get_db),
):
    att = save_attachment(db, file, biz_type, biz_id, current.username)
    return att


@router.get("/{attachment_id}/download", summary="下载附件")
def download(attachment_id: int, db: Session = Depends(get_db)):
    att = db.query(Attachment).filter(Attachment.id == attachment_id, Attachment.is_deleted.is_(False)).first()
    if att is None:
        raise HTTPException(status_code=404, detail="附件不存在")
    path = attachment_path(att.object_key)
    if not path.exists():
        raise HTTPException(status_code=404, detail="附件文件缺失")
    return FileResponse(path, filename=att.file_name)


@router.get("/{attachment_id}/verify", summary="校验附件哈希防替换")
def verify(attachment_id: int, db: Session = Depends(get_db)):
    ok = verify_attachment(db, attachment_id)
    return {"attachment_id": attachment_id, "hash_matched": ok}
