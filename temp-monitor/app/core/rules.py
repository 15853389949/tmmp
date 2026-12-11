"""业务规则常量与配置模型。

所有取值来自四份样表与甲方 8 项确认结论（BR-01 ~ BR-20），
对应开发文档第二章（四）业务规则清单。修改需经需求变更流程。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Season(str, Enum):
    """供能季"""
    HEATING = "heating"   # 供热季
    COOLING = "cooling"   # 供冷季


class PointType(str, Enum):
    """测点类型"""
    SPATIAL = "spatial"   # 空间测点 T01-T14
    WATER = "water"       # 供回水测点 G01/G02


class UserRole(str, Enum):
    """本地账号角色（对应开发文档第八章权限矩阵）"""
    ADMIN = "admin"       # 管理员：系统配置、账号、全量权限（偏系统配置）
    PARTY_A = "party_a"   # 甲方（用能方）：考核确认、结算审核、查询（偏业务办理）


DEFAULT_PROJECT_NAME = "淄博商厦总店冷热联供能源托管技术服务项目"
DEFAULT_SERVICE_UNIT = "山东泰和热力股份有限公司"


@dataclass(frozen=True)
class SeasonStandard:
    """供能季标准：营业时段 + 达标温度（单边界）

    temp_low / temp_high 为 None 表示该方向不设限：
    - 供热：t >= 18℃（18–22℃及以上，无上限）
    - 供冷：t <= 28℃（24及以下–28℃，无下限）
    """
    season: Season
    business_start: str          # HH:MM
    business_end: str            # HH:MM
    temp_low: Decimal | None
    temp_high: Decimal | None


# BR-03 / BR-04（2026-11-25 修正）：供热 8:00-21:30 18℃及以上；供冷 8:00-22:00 28℃及以下
SEASON_STANDARDS: dict[Season, SeasonStandard] = {
    Season.HEATING: SeasonStandard(
        season=Season.HEATING,
        business_start="08:00",
        business_end="21:30",
        temp_low=Decimal("18"),
        temp_high=None,
    ),
    Season.COOLING: SeasonStandard(
        season=Season.COOLING,
        business_start="08:00",
        business_end="22:00",
        temp_low=None,
        temp_high=Decimal("28"),
    ),
}

# BR-01 / BR-02 / BR-05 / BR-08：16 测点 × 3 次 = 48 次
TOTAL_POINTS = 16
MEASURE_TIMES_PER_MONTH = 3
TOTAL_COUNT = TOTAL_POINTS * MEASURE_TIMES_PER_MONTH  # 48

# BR-09：服务费基准
BASE_SERVICE_FEE = Decimal("205000.00")

# BR-10 / BR-11：扣费档位，从高到低顺序判断实现"含下界、不含上界"
# 恰好 95% 落入 >=95%（不扣），恰好 90% 落入 90%-95%（扣2%）
DEDUCT_TIERS = (
    (Decimal("0.95"), Decimal("0")),
    (Decimal("0.90"), Decimal("0.02")),
    (Decimal("0.85"), Decimal("0.05")),
    (Decimal("0.80"), Decimal("0.10")),
)
LOWEST_TIER_RATE = Decimal("0.15")   # <80% 扣 15% 并整改

# BR-15：损耗率固定 6%
LOSS_RATE = Decimal("0.06")

# BR-14：发票税率
INVOICE_TAX_RATE = Decimal("0.09")

# 量化精度
RATE_QUANTUM = Decimal("0.0000000001")   # 达标率保留 10 位
MONEY_QUANTUM = Decimal("0.01")          # 金额保留 2 位
PRICE_QUANTUM = Decimal("0.000001")      # 电价保留 6 位
