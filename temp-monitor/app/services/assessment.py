"""考核任务服务：月度任务生成、测温录入、48 次明细汇总。

核心口径（BR-01/02/05/06/07/08）：
- 每月固定 3 次测温，16 测点（空间 T01-T14 + 机房供回水 G01/G02）= 48 次；
- 所有测温数据来自人工录入/导入；
- 仅营业时段内的数据参与达标判定。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.calculator import judge_qualified
from app.core.rules import (
    MEASURE_TIMES_PER_MONTH,
    PointType,
    Season,
    TOTAL_POINTS,
)
from app.schemas import RoundProgress, TaskProgressOut
from app.models import (
    Assessment,
    AssessmentDeduction,
    AssessmentItem,
    Point,
    PowerSettlement,
    Reading,
    ServiceSettlement,
)


def derive_service_period(month: str) -> tuple[date, date]:
    """按考核月份派生默认服务期：上月 15 日至本月 14 日。"""
    y, m = map(int, month.split("-"))
    start_year, start_month = (y - 1, 12) if m == 1 else (y, m - 1)
    return date(start_year, start_month, 15), date(y, m, 14)


def _normalize_task_dates(
    month: str,
    season: str,
    service_start: date | None,
    service_end: date | None,
    measure_dates: list[str],
) -> tuple[str, date, date, list[str], str]:
    """校验任务日期口径：服务期合法、测温日期落在期内、供能季由调用方指定。"""
    if season not in {s.value for s in Season}:
        raise ValueError("供能季须为 heating 或 cooling，不能由系统推断")
    derived_start, derived_end = derive_service_period(month)
    start = service_start or derived_start
    end = service_end or derived_end
    if start > end:
        raise ValueError("服务期开始日不能晚于结束日")
    if len(measure_dates) != MEASURE_TIMES_PER_MONTH:
        raise ValueError(f"测温日期必须固定 {MEASURE_TIMES_PER_MONTH} 次")
    dates: list[str] = []
    for raw in measure_dates:
        d = date.fromisoformat(raw)
        if not start <= d <= end:
            raise ValueError(f"测温日期 {raw} 不在服务期 {start} 至 {end} 内")
        dates.append(d.isoformat())
    # 任务月份跟随服务期结束月，确保档案与结算口径一致
    return end.strftime("%Y-%m"), start, end, dates, season


def _judge_values(
    db: Session,
    point_no: str,
    measure_time: datetime,
    season: str,
    temp_value: Decimal | None,
    compliance: str | None,
) -> tuple[Point, bool | None, bool]:
    """公共判定：定位测点并按营业时段/温度口径判定达标。"""
    point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
    if point is None:
        raise ValueError(f"测点 {point_no} 不存在")
    qualified = judge_qualified(
        point_type=PointType(point.point_type),
        season=Season(season),
        measure_time=measure_time.time(),
        temp_value=temp_value,
        compliance=compliance,
    )
    in_business = qualified or _in_business(measure_time, season)
    return point, (qualified if in_business else None), in_business


def month_bounds(month: str) -> tuple[date, date]:
    y, m = map(int, month.split("-"))
    start = date(y, m, 1)
    end = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return start, end


def create_month_task(
    db: Session,
    month: str,
    measure_dates: list[str],
    season: str,
    service_start: date | None = None,
    service_end: date | None = None,
) -> Assessment:
    """创建月度考核任务与 48 条明细骨架。"""
    final_month, start, end, dates, final_season = _normalize_task_dates(
        month, season, service_start, service_end, measure_dates
    )

    existing = db.scalar(select(Assessment).where(Assessment.month == final_month))
    if existing and not existing.is_deleted:
        raise ValueError(f"月份 {final_month} 已存在考核任务")

    points = db.scalars(
        select(Point).where(Point.is_deleted.is_(False)).order_by(Point.point_no)
    ).all()
    if len(points) != TOTAL_POINTS:
        raise ValueError(f"测点应为 {TOTAL_POINTS} 处（T01-T14 + G01/G02），当前 {len(points)} 处")

    task = Assessment(
        month=final_month,
        season=final_season,
        service_start=start,
        service_end=end,
        measure_dates=dates,
        qualified_count=0,
        total_count=TOTAL_POINTS * MEASURE_TIMES_PER_MONTH,
        pass_rate=Decimal("0"),
        status="进行中",
    )
    db.add(task)
    db.flush()

    for point in points:
        for seq in range(1, MEASURE_TIMES_PER_MONTH + 1):
            db.add(
                AssessmentItem(
                    assess_id=task.id,
                    point_id=point.id,
                    measure_seq=seq,
                    is_qualified=False,
                    judge_basis="温度" if point.point_type == PointType.SPATIAL.value else "符合性",
                )
            )
    db.commit()
    db.refresh(task)
    return task


def _validate_reading_value(point: Point, temp_value: Decimal | None, compliance: str | None) -> None:
    """有效值口径：空间测点须填数值温度；供回水须填符合/异常。"""
    if point.point_type == PointType.WATER.value:
        if compliance not in ("符合", "异常"):
            raise ValueError(f"供回水测点 {point.point_no} 须填「符合」或「异常」")
    elif temp_value is None:
        raise ValueError(f"空间测点 {point.point_no} 须填写温度值")


def _assert_task_editable(db: Session, assess_id: int | None) -> Assessment | None:
    """测温写入门禁：已绑定任务仅「进行中」可录入；散记录不受限。"""
    if assess_id is None:
        return None
    task = db.get(Assessment, assess_id)
    if task is None or task.is_deleted:
        raise ValueError("考核任务不存在")
    if task.status != "进行中":
        raise ValueError(f"任务已处于「{task.status}」，测温记录已冻结；须先到月度考核解封")
    return task


def _assert_deduction_editable(db: Session, assess_id: int) -> Assessment:
    """其他扣减仅在考核任务进行中允许录入和修改。"""
    task = db.get(Assessment, assess_id)
    if task is None or task.is_deleted:
        raise ValueError("考核任务不存在")
    if task.status != "进行中":
        raise ValueError(f"任务已处于「{task.status}」，其他扣减已冻结；须先解封或申请变更")
    return task


def list_deductions(db: Session, assess_id: int) -> list[AssessmentDeduction]:
    return list(db.scalars(
        select(AssessmentDeduction)
        .where(
            AssessmentDeduction.assess_id == assess_id,
            AssessmentDeduction.is_deleted.is_(False),
        )
        .order_by(AssessmentDeduction.item_no, AssessmentDeduction.id)
    ).all())


def deduction_total(db: Session, assess_id: int) -> Decimal:
    return sum((row.amount for row in list_deductions(db, assess_id)), Decimal("0"))


def create_deduction(
    db: Session,
    *,
    assess_id: int,
    subject: str,
    amount: Decimal,
    note: str,
    attachment_id: int | None,
    operator: str,
) -> AssessmentDeduction:
    task = _assert_deduction_editable(db, assess_id)
    subject = subject.strip()
    note = note.strip()
    if not subject:
        raise ValueError("扣减事项不能为空")
    if not note:
        raise ValueError("扣减说明不能为空")
    if amount <= 0:
        raise ValueError("扣减金额必须大于 0")
    if attachment_id is not None and attachment_id <= 0:
        raise ValueError("附件ID无效")
    next_no = 1 + len(list_deductions(db, assess_id))
    row = AssessmentDeduction(
        assess_id=assess_id,
        item_no=next_no,
        subject=subject,
        amount=amount,
        note=note,
        attachment_id=attachment_id,
        created_by=operator,
        updated_by=operator,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_deduction(
    db: Session,
    row: AssessmentDeduction,
    *,
    subject: str,
    amount: Decimal,
    note: str,
    operator: str,
) -> AssessmentDeduction:
    _assert_deduction_editable(db, row.assess_id)
    if not subject.strip() or not note.strip():
        raise ValueError("扣减事项和说明不能为空")
    if amount <= 0:
        raise ValueError("扣减金额必须大于 0")
    row.subject = subject.strip()
    row.amount = amount
    row.note = note.strip()
    row.updated_by = operator
    db.commit()
    db.refresh(row)
    return row


def delete_deduction(db: Session, row: AssessmentDeduction, operator: str) -> None:
    _assert_deduction_editable(db, row.assess_id)
    row.is_deleted = True
    row.updated_by = operator
    db.commit()


def _assert_no_duplicate(
    db: Session, *, assess_id: int | None, point_id: int, measure_seq: int,
    exclude_id: int | None = None,
) -> None:
    """同一任务、同一测点、同一轮次不得重复录入（仅任务内判重）。"""
    if assess_id is None:
        return
    q = select(Reading.id).where(
        Reading.assess_id == assess_id,
        Reading.point_id == point_id,
        Reading.measure_seq == measure_seq,
        Reading.is_deleted.is_(False),
    )
    if exclude_id is not None:
        q = q.where(Reading.id != exclude_id)
    if db.scalar(q.limit(1)) is not None:
        raise ValueError(f"测点第 {measure_seq} 次测温已录入，请勿重复录入；如需更正请编辑原记录")


def record_reading(
    db: Session,
    *,
    point_no: str,
    measure_time: datetime,
    measure_seq: int,
    season: str,
    temp_value: Decimal | None = None,
    compliance: str | None = None,
    assess_id: int | None = None,
    extra: dict | None = None,
    commit: bool = True,
) -> Reading:
    """录入一条测温记录并即时判定达标（仅营业时段内参与判定）。"""
    _assert_task_editable(db, assess_id)
    point, qualified, in_business = _judge_values(
        db, point_no, measure_time, season, temp_value, compliance
    )
    _validate_reading_value(point, temp_value, compliance)
    _assert_no_duplicate(db, assess_id=assess_id, point_id=point.id, measure_seq=measure_seq)
    reading = Reading(
        point_id=point.id,
        assess_id=assess_id,
        measure_time=measure_time,
        measure_seq=measure_seq,
        temp_value=temp_value,
        compliance=compliance,
        is_qualified=qualified,
        in_business_hour=in_business,
        season=season,
        extra=extra,
    )
    db.add(reading)
    if commit:
        db.commit()
        db.refresh(reading)
    else:
        db.flush()
    return reading


def validate_reading_rows(
    db: Session, *, assess_id: int, season: str, rows: list[dict]
) -> list[tuple[Point, datetime, int, Decimal | None, str | None]]:
    """整单预校验：任务内重复 + 同文件重复 + 有效值，全部通过才允许写入。"""
    _assert_task_editable(db, assess_id)
    seen: set[tuple[int, int]] = set()
    prepared = []
    for idx, row in enumerate(rows, start=2):
        point = db.scalar(select(Point).where(Point.point_no == row["point_no"], Point.is_deleted.is_(False)))
        if point is None:
            raise ValueError(f"第{idx}行：测点 {row['point_no']} 不存在")
        seq = row["measure_seq"]
        if not 1 <= seq <= MEASURE_TIMES_PER_MONTH:
            raise ValueError(f"第{idx}行：测温次序须为 1-3")
        key = (point.id, seq)
        if key in seen:
            raise ValueError(f"第{idx}行：同文件内测点 {point.point_no} 第 {seq} 次重复")
        seen.add(key)
        _assert_no_duplicate(db, assess_id=assess_id, point_id=point.id, measure_seq=seq)
        _validate_reading_value(point, row.get("temp_value"), row.get("compliance"))
        prepared.append((point, row["measure_time"], seq, row.get("temp_value"), row.get("compliance")))
    return prepared


def insert_validated_rows(
    db: Session,
    *,
    assess_id: int,
    season: str,
    prepared: list[tuple[Point, datetime, int, Decimal | None, str | None]],
) -> int:
    """写入已预校验的行，同一事务提交；供批量/导入整单使用。"""
    for point, measure_time, seq, temp_value, compliance in prepared:
        qualified = judge_qualified(
            point_type=PointType(point.point_type),
            season=Season(season),
            measure_time=measure_time.time(),
            temp_value=temp_value,
            compliance=compliance,
        )
        in_business = qualified or _in_business(measure_time, season)
        db.add(Reading(
            point_id=point.id, assess_id=assess_id, measure_time=measure_time,
            measure_seq=seq, temp_value=temp_value, compliance=compliance,
            is_qualified=qualified if in_business else None,
            in_business_hour=in_business, season=season,
        ))
    db.commit()
    return len(prepared)


def update_reading(
    db: Session,
    reading: Reading,
    *,
    point_no: str,
    measure_time: datetime,
    measure_seq: int,
    season: str,
    temp_value: Decimal | None = None,
    compliance: str | None = None,
    assess_id: int | None = None,
) -> Reading:
    """修改已有测温记录并重算达标判定（原记录 ID 不变，历史关联保持有效）。"""
    if reading.assess_id is not None and reading.assess_id != assess_id:
        _assert_task_editable(db, reading.assess_id)
    _assert_task_editable(db, assess_id)
    point, qualified, in_business = _judge_values(
        db, point_no, measure_time, season, temp_value, compliance
    )
    _validate_reading_value(point, temp_value, compliance)
    _assert_no_duplicate(
        db, assess_id=assess_id, point_id=point.id, measure_seq=measure_seq,
        exclude_id=reading.id,
    )
    reading.point_id = point.id
    reading.measure_time = measure_time
    reading.measure_seq = measure_seq
    reading.temp_value = temp_value
    reading.compliance = compliance
    reading.is_qualified = qualified
    reading.in_business_hour = in_business
    reading.season = season
    reading.assess_id = assess_id
    db.commit()
    db.refresh(reading)
    return reading


def _in_business(measure_time: datetime, season: str) -> bool:
    from app.core.calculator import in_business_hours

    return in_business_hours(measure_time.time(), Season(season))


def _rejudge_reading(db: Session, reading: Reading, season: str) -> None:
    """按指定供能季重判一条已有测温记录，并把结果写回快照。

    供回水测点按"符合/异常"判定，空间测点按温度阈值判定；
    营业时段外不参与判定（is_qualified 置 None）。
    汇总核算调用它，使判定始终与任务当前供能季一致。
    """
    reading.season = season
    reading.in_business_hour = _in_business(reading.measure_time, season)
    if not reading.in_business_hour:
        reading.is_qualified = None
        return
    point = db.get(Point, reading.point_id)
    if point is None or point.is_deleted:
        raise ValueError(f"测点已不存在，无法重算判定（测温记录 {reading.id}）")
    reading.is_qualified = judge_qualified(
        point_type=PointType(point.point_type),
        season=Season(season),
        measure_time=reading.measure_time.time(),
        temp_value=reading.temp_value,
        compliance=reading.compliance,
    )


def task_progress(db: Session, assess_id: int) -> TaskProgressOut:
    """按有效值统计三轮录入进度，用于完成提示与汇总按钮门禁。"""
    task = db.get(Assessment, assess_id)
    if task is None or task.is_deleted:
        raise ValueError("考核任务不存在")
    points = {
        p.id: p for p in db.scalars(
            select(Point).where(Point.is_deleted.is_(False))
        ).all()
    }
    valid: dict[tuple[int, int], bool] = {}
    for r in db.scalars(
        select(Reading).where(
            Reading.assess_id == assess_id, Reading.is_deleted.is_(False)
        )
    ).all():
        point = points.get(r.point_id)
        if point is None or r.measure_seq not in (1, 2, 3):
            continue
        if point.point_type == PointType.WATER.value:
            ok = r.compliance in ("符合", "异常")
        else:
            ok = r.temp_value is not None
        if ok:
            valid[(r.point_id, r.measure_seq)] = True
    total_expected = len(points) * MEASURE_TIMES_PER_MONTH
    rounds = []
    for seq in range(1, MEASURE_TIMES_PER_MONTH + 1):
        missing = [
            p.point_no for p in points.values()
            if (p.id, seq) not in valid
        ]
        count = len(points) - len(missing)
        rounds.append(RoundProgress(
            measure_seq=seq,
            valid_count=count,
            completed=count == len(points),
            missing_points=missing,
        ))
    total_valid = sum(r.valid_count for r in rounds)
    all_completed = total_valid == total_expected
    return TaskProgressOut(
        task_id=task.id,
        month=task.month,
        total_valid=total_valid,
        total_expected=total_expected,
        all_completed=all_completed,
        can_summarize=all_completed and task.status == "进行中",
        rounds=rounds,
    )


def summarize_assessment(db: Session, assess_id: int) -> Assessment:
    """按录入测温重算 48 条明细与达标率，写入考核任务。"""
    from app.core.calculator import calc_pass_rate

    task = db.get(Assessment, assess_id)
    if task is None:
        raise ValueError("考核任务不存在")
    if task.status == "已锁定":
        raise ValueError("已锁定任务不可重新汇总，须先解封")
    if task.status != "进行中":
        raise ValueError(f"当前状态 {task.status} 不允许汇总")

    readings = db.scalars(
        select(Reading).where(
            Reading.assess_id == assess_id,
            Reading.is_deleted.is_(False),
        )
    ).all()
    # 汇总门禁：48 条明细必须有对应测温记录，避免空任务算出 0% 并被卡死。
    items = db.scalars(
        select(AssessmentItem).where(AssessmentItem.assess_id == assess_id)
    ).all()
    progress = task_progress(db, assess_id)
    if not progress.all_completed:
        raise ValueError(
            f"尚有 {progress.total_expected - progress.total_valid} 条有效测温未录入，录全 48 条后才能汇总"
        )
    readings_map_all = {(r.point_id, r.measure_seq): r for r in readings}
    # 先按任务当前供能季重判每条记录：季节变更后判定标准随之切换，
    # 让"汇总核算"名副其实，无需重新录入即可自愈。
    for reading in readings:
        _rejudge_reading(db, reading, task.season)

    readings_map = {
        (r.point_id, r.measure_seq): r for r in readings if r.in_business_hour
    }

    qualified = 0
    for item in items:
        reading = readings_map.get((item.point_id, item.measure_seq))
        item.is_qualified = bool(reading and reading.is_qualified)
        item.manual_reading_id = reading.id if reading else None
        if item.is_qualified:
            qualified += 1

    task.qualified_count = qualified
    task.total_count = len(items)
    task.pass_rate = calc_pass_rate(qualified)
    if task.status == "进行中":
        task.status = "待签字"

    # 受控变更或解封后重新汇总：同步仍待确认的服务费结算单。
    from app.services.settlement import finalize_pending_change, sync_service_settlement_from_task

    settlement = sync_service_settlement_from_task(db, task)
    db.commit()
    if settlement is not None:
        finalize_pending_change(db, "service", settlement.id, task)
        db.commit()
    db.refresh(task)
    return task


def update_month_task(
    db: Session, task: Assessment, month: str, measure_dates: list[str], season: str | None = None,
) -> Assessment:
    """修改月度任务（月份/三次测温日期），供能季沿用人工指定值。"""
    if len(measure_dates) != MEASURE_TIMES_PER_MONTH:
        raise ValueError(f"每月测温次数固定 {MEASURE_TIMES_PER_MONTH} 次")
    dates = [date.fromisoformat(d).isoformat() for d in measure_dates]

    duplicate = db.scalar(
        select(Assessment).where(
            Assessment.month == month,
            Assessment.id != task.id,
            Assessment.is_deleted.is_(False),
        )
    )
    if duplicate:
        raise ValueError(f"月份 {month} 已存在考核任务")

    old_season = task.season
    new_season = season or old_season
    if new_season not in {s.value for s in Season}:
        raise ValueError("供能季须为 heating 或 cooling")
    season_changed = new_season != old_season

    task.month = month
    task.season = new_season
    task.measure_dates = dates
    for reading in db.scalars(
        select(Reading).where(Reading.assess_id == task.id, Reading.is_deleted.is_(False))
    ).all():
        reading.season = new_season
        if season_changed:
            # 仅当供能季真正变化后原判定标准才失效，交由用户重新汇总核算。
            # 只改月份/日期但季节不变时保留原判定，避免误伤已有核算结果。
            reading.is_qualified = None
    db.commit()
    db.refresh(task)
    return task


def lock_task(db: Session, task: Assessment, sign_file_id: int | None = None) -> Assessment:
    """签字锁定任务：待签字 → 已锁定，此后达标率与测温记录冻结。"""
    if task.status != "待签字":
        raise ValueError(f"当前状态 {task.status} 不允许锁定，仅待签字任务可锁定")
    task.status = "已锁定"
    if sign_file_id is not None:
        task.sign_file_id = sign_file_id
    db.commit()
    db.refresh(task)
    return task


def change_unlock_task(db: Session, task: Assessment) -> Assessment:
    """受控变更：已锁定任务在结算单申请变更时退回到进行中。"""
    if task.status != "已锁定":
        raise ValueError(f"当前状态 {task.status} 不允许执行受控变更")
    task.status = "进行中"
    db.flush()
    return task


def unseal_task(db: Session, task: Assessment) -> Assessment:
    """解封任务：待签字 → 进行中，允许重新修改测温并再次汇总。次数不限。"""
    if task.status != "待签字":
        raise ValueError(f"当前状态 {task.status} 不允许解封，仅待签字任务可解封")
    task.status = "进行中"
    db.commit()
    db.refresh(task)
    return task


def delete_month_task(db: Session, task: Assessment) -> None:
    """撤销空任务：仅"进行中且无任何测温记录"的任务可删。

    一旦录了数据或已汇总/锁定，就不允许删除——纠错应走解封或变更流程，
    避免已录工时作废、结算档案出现悬空引用。
    """
    if task.status != "进行中":
        raise ValueError(f"当前状态 {task.status} 的任务不可删除，仅未录入的进行中任务可撤销")
    has_reading = db.scalar(
        select(Reading.id).where(
            Reading.assess_id == task.id, Reading.is_deleted.is_(False)
        ).limit(1)
    )
    if has_reading is not None:
        raise ValueError("该任务已有测温记录，不可删除；如需纠错请解封后修改")
    for model in (ServiceSettlement, PowerSettlement):
        conditions = [model.month == task.month]
        assess_id_col = getattr(model, "assess_id", None)
        if assess_id_col is not None:
            conditions.append(assess_id_col == task.id)
        if db.scalar(select(model).where(or_(*conditions))):
            raise ValueError("该任务已生成结算单，不可删除")

    task.is_deleted = True
    items = db.scalars(
        select(AssessmentItem).where(
            AssessmentItem.assess_id == task.id, AssessmentItem.is_deleted.is_(False)
        )
    ).all()
    for item in items:
        item.is_deleted = True
    for reading in db.scalars(
        select(Reading).where(Reading.assess_id == task.id, Reading.is_deleted.is_(False))
    ).all():
        reading.assess_id = None
