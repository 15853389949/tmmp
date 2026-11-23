"""中文大写金额转换。

对应开发文档第七章（七）：数字映射、位权、角分、元整。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

_DIGITS = "零壹贰叁肆伍陆柒捌玖"
_UNITS = ("", "拾", "佰", "仟")
_BIG_UNITS = ("", "万", "亿", "兆")


def _section_to_cn(value: int) -> str:
    """把 0-9999 的一节转为中文（不含节单位），如 2050 -> 贰仟零伍拾。"""
    parts: list[str] = []
    zero_pending = False
    for pos in range(3, -1, -1):
        digit = (value // (10 ** pos)) % 10
        if digit == 0:
            if parts:
                zero_pending = True
            continue
        if zero_pending:
            parts.append("零")
            zero_pending = False
        parts.append(_DIGITS[digit] + _UNITS[pos])
    return "".join(parts)


def _integer_to_cn(n: int) -> str:
    """把非负整数转为中文大写（不含'元'），按四位分节处理。"""
    if n == 0:
        return "零"

    groups: list[int] = []  # 低位在前：groups[0]=个节, groups[1]=万节...
    while n > 0:
        groups.append(n % 10000)
        n //= 10000

    result: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        value = groups[idx]
        # 低节需要补"零"的两种情形：本节不足1000（千位缺失），或高节末位为0
        if idx < len(groups) - 1 and result:
            high = groups[idx + 1]
            if value < 1000 or (high > 0 and high % 10 == 0):
                result.append("零")
        if value > 0:
            section_unit = _BIG_UNITS[idx] if idx < len(_BIG_UNITS) else "兆"
            result.append(_section_to_cn(value) + section_unit)

    text = "".join(result)
    while "零零" in text:
        text = text.replace("零零", "零")
    return text.rstrip("零") or "零"


def to_chinese_amount(amount: Decimal | str | int) -> str:
    """金额转人民币中文大写，如 205000.00 -> 贰拾万零伍仟元整。

    保留到分，四舍五入；小数全为 0 时以"整"结尾。
    """
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = value < 0
    value = abs(value)

    integer_part = int(value)
    cents = int((value - Decimal(integer_part)) * 100)
    jiao, fen = divmod(cents, 10)

    result = _integer_to_cn(integer_part) + "元"
    if jiao == 0 and fen == 0:
        result += "整"
    else:
        if jiao > 0:
            result += _DIGITS[jiao] + "角"
        elif fen > 0:
            result += "零"
        if fen > 0:
            result += _DIGITS[fen] + "分"

    return ("负" if negative else "") + result
