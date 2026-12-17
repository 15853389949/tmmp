"""平台检查 API。

独立于人工测温、月度考核与结算；检查单仅作辅助参考资料。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, require_admin
from app.database import get_db
from app.schemas import (
    PlatformCheckSheetDetailOut,
    PlatformCheckSheetIn,
    PlatformCheckSheetOut,
    PlatformCredentialIn,
    PlatformCredentialOut,
    PlatformImportCheckIn,
    PlatformOnlineCaptureIn,
    PlatformOnlineCaptureOut,
    PlatformOnlineCheckSheetIn,
    PlatformSlotOut,
)
from app.services.platform_check_service import (
    PlatformCheckConflictError,
    PlatformCheckError,
    analyze_import_batch,
    create_sheet_from_captures,
    create_sheet_from_import,
    delete_online_capture,
    delete_platform_check_sheet,
    get_active_credential,
    list_complete_slots,
    list_online_captures,
    list_sheets,
    resolve_season,
    save_online_capture,
    save_platform_credential,
    sheet_detail,
)
from app.services.platform_check_rules import parse_season, platform_in_business
from app.services.platform_gateway import (
    PlatformGateway,
    PlatformGatewayError,
    decrypt_password,
)

router = APIRouter()


def _bad_request(exc: PlatformCheckError) -> HTTPException:
    status_code = 409 if isinstance(exc, PlatformCheckConflictError) else 400
    return HTTPException(status_code=status_code, detail=str(exc))


@router.post("/import-check/{batch_id}", summary="导入批次全量检查")
def import_check(
    batch_id: int,
    payload: PlatformImportCheckIn | None = None,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(get_current_user),
):
    try:
        return analyze_import_batch(
            db,
            batch_id,
            operator=current.username,
            season_requested=payload.season if payload else None,
        )
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc


@router.get("/slots/{batch_id}", response_model=list[PlatformSlotOut], summary="可用于抽查的完整时间截面")
def complete_slots(
    batch_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    try:
        return list_complete_slots(db, batch_id)
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc


@router.post("/check-sheets", response_model=PlatformCheckSheetOut, summary="按3个导入时点生成平台检查单")
def create_check_sheet(
    payload: PlatformCheckSheetIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        return create_sheet_from_import(
            db,
            payload.source_batch_id,
            payload.slot_times,
            operator=current.username,
            season_requested=payload.season,
            note=payload.note,
            allow_conflict=payload.allow_conflict,
        )
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc


@router.get("/check-sheets", response_model=list[PlatformCheckSheetOut], summary="平台检查单列表")
def get_check_sheets(
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    return list_sheets(db)


@router.get("/check-sheets/{sheet_id}", response_model=PlatformCheckSheetDetailOut, summary="平台检查单详情")
def get_check_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    try:
        return sheet_detail(db, sheet_id)
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc


@router.delete("/check-sheets/{sheet_id}", status_code=204, summary="逻辑删除平台检查单")
def remove_check_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        delete_platform_check_sheet(db, sheet_id, current.username)
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc
    return Response(status_code=204)


@router.get("/credentials", response_model=PlatformCredentialOut | None, summary="查看平台凭据配置")
def get_credential(
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    return get_active_credential(db)


@router.post("/credentials", response_model=PlatformCredentialOut, summary="保存平台凭据（密码加密）")
def save_credential(
    payload: PlatformCredentialIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    return save_platform_credential(
        db,
        payload.username,
        payload.password,
        operator=current.username,
    )


@router.post("/online/capture", response_model=PlatformOnlineCaptureOut, summary="在线读取指定营业时点")
def online_capture(
    payload: PlatformOnlineCaptureIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    credential = get_active_credential(db)
    if credential is None:
        raise HTTPException(status_code=400, detail="尚未配置平台账号密码")
    try:
        season = parse_season(payload.season) or resolve_season(
            db, [payload.requested_time], None
        )
        if not platform_in_business(payload.requested_time, season):
            raise PlatformCheckError("所选时间不在平台检查营业时段内")
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc

    gateway = PlatformGateway()
    try:
        try:
            gateway.login(
                credential.username,
                decrypt_password(credential.password_encrypted),
                captcha=payload.captcha,
            )
            gateway.resolve_company()
            rows = gateway.fetch_time_slice(payload.requested_time)
            captcha_mode = gateway.captcha_mode
        except PlatformGatewayError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        capture = save_online_capture(
            db,
            credential.id,
            payload.requested_time.replace(microsecond=0),
            rows,
            captcha_mode,
            operator=current.username,
        )
        credential.last_verified_at = payload.requested_time
        db.commit()
        return {
            "capture_id": capture.id,
            "status": capture.status,
            "message": capture.message or "在线读取成功",
            "sheet_id": capture.sheet_id,
            "actual_time": capture.actual_time,
            "captcha_image": None,
        }
    finally:
        gateway.close()


@router.get("/online/captures", summary="在线读取记录")
def online_captures(
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    return list_online_captures(db)


@router.delete("/online/captures/{capture_id}", status_code=204, summary="逻辑删除在线读取记录")
def remove_online_capture(
    capture_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        delete_online_capture(db, capture_id, current.username)
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc
    return Response(status_code=204)


@router.post("/online/check-sheets", response_model=PlatformCheckSheetOut, summary="按3次在线读取生成检查单")
def create_online_check_sheet(
    payload: PlatformOnlineCheckSheetIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        return create_sheet_from_captures(
            db,
            payload.capture_ids,
            operator=current.username,
            season_requested=payload.season,
            note=payload.note,
            allow_conflict=payload.allow_conflict,
        )
    except PlatformCheckError as exc:
        raise _bad_request(exc) from exc
