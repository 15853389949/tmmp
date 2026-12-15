"""服务费结算单、转供电费结算单与考核表的 PDF/DOCX 导出。

PDF 使用说明书附录的黄金 HTML，由本机 Edge 无头打印；DOCX 使用真实 Word
表格与样式，保持相同设计系统。本模块只读业务数据，不修改数据库。
"""
from __future__ import annotations

import os
import subprocess
import time
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from pathlib import Path
from tempfile import mkdtemp
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from pypdf import PdfReader

from app.core.rules import DEFAULT_PROJECT_NAME

PDF_MEDIA_TYPE = "application/pdf"
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

BRAND = "0E8B8B"
BRAND_DARK = "0A6A6A"
BRAND_LIGHT = "E7F5F4"
BRAND_LIGHTER = "F3FBFA"
INK = "16292B"
MUTED = "5C7375"
LINE = "C9E3E1"
LINE_SOFT = "DCECEB"
WHITE = "FFFFFF"
FONT_CN = "Microsoft YaHei"
FONT_EN = "Arial"
PARTY_A = "淄博商厦总店"
PARTY_A_EN = "ZIBO SHANGXIA DEPARTMENT STORE"


class DocumentExportError(RuntimeError):
    """导出失败，可直接返回给前端。"""


def _dec(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def _money(value: Any) -> str:
    return f"¥ {_dec(value):,.2f} 元"


def _percent(value: Any) -> str:
    return f"{_dec(value) * 100:.2f}%"


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _header_project(project_name: str) -> str:
    prefix = PARTY_A
    return project_name[len(prefix):] if project_name.startswith(prefix) else project_name


def _service_context(data: dict[str, Any]) -> dict[str, Any]:
    task = data.get("task") or {}
    total = int(task.get("total_count") or 0)
    qualified = int(task.get("qualified_count") or 0)
    all_qualified = total > 0 and qualified == total
    return {
        **data,
        "task": task,
        "all_qualified": all_qualified,
        "conclusion": "全部达标" if all_qualified else "部分达标",
        "service_period": f"{task.get('service_start') or '—'} 至 {task.get('service_end') or '—'}",
        "header_project": _header_project(str(data.get("project_name") or "")),
    }


_COMMON_CSS = r"""
:root{--brand:#0e8b8b;--brand-dark:#0a6a6a;--brand-light:#e7f5f4;--brand-lighter:#f3fbfa;--ink:#16292b;--muted:#5c7375;--line:#c9e3e1;--line-soft:#dceceb;}
*{box-sizing:border-box;margin:0;padding:0;}
html,body{background:#fff;font-family:"Microsoft YaHei","PingFang SC","Helvetica Neue",Arial,sans-serif;color:var(--ink);}
.sheet{width:210mm;min-height:297mm;padding:24mm 13mm 16mm;background:#fff;position:relative;}
.masthead{display:flex;align-items:center;justify-content:space-between;padding-bottom:6px;}
.brand-left{display:flex;align-items:center;gap:9px;}
.emblem{width:46px;height:46px;border-radius:50%;background:var(--brand);display:flex;align-items:center;justify-content:center;flex:none;box-shadow:inset 0 0 0 3px #fff,inset 0 0 0 5px var(--brand);}
.emblem svg{width:30px;height:30px;}
.brand-name{line-height:1.15;}
.brand-name .cn{font-size:17px;font-weight:800;color:var(--brand-dark);letter-spacing:1px;}
.brand-name .en{font-size:7.5px;color:var(--muted);letter-spacing:.4px;margin-top:2px;}
.brand-center{text-align:center;flex:1;padding:0 8px;}
.brand-center .co{font-size:15px;letter-spacing:3px;color:var(--brand-dark);font-weight:700;}
.brand-center .ttl{font-size:26px;letter-spacing:8px;color:var(--brand-dark);font-weight:800;margin-top:2px;}
.doc-badge{font-size:8.5px;color:#fff;background:var(--brand);padding:3px 7px;border-radius:3px;letter-spacing:.5px;white-space:nowrap;}
.doc-badge.outline{color:var(--brand-dark);background:#fff;border:1px solid var(--brand);font-weight:700;}
.rule{height:0;border-top:2.5px solid var(--brand);border-bottom:1px solid var(--brand);margin-top:8px;}
.info-grid{margin-top:12px;display:grid;grid-template-columns:repeat(4,1fr);row-gap:11px;column-gap:14px;}
.field{display:flex;flex-direction:column;gap:3px;min-width:0;}
.field .lbl{font-size:9.5px;color:var(--brand);font-weight:700;letter-spacing:.5px;}
.field .val{font-size:12px;color:var(--ink);font-weight:600;line-height:1.35;}
.field .val.sm{font-size:11px;}
.kpis{margin-top:14px;display:grid;grid-template-columns:repeat(3,1fr);gap:10px;}
.kpi{background:linear-gradient(120deg,var(--brand-lighter),var(--brand-light));border:1px solid var(--line);border-radius:4px;padding:10px 13px;min-height:66px;position:relative;overflow:hidden;}
.kpi::after{content:"";position:absolute;right:-14px;bottom:-20px;width:80px;height:80px;background:radial-gradient(circle at 30% 30%,rgba(14,139,139,.14),transparent 70%);border-radius:50%;}
.kpi .k-lbl{font-size:11px;color:var(--brand-dark);font-weight:700;}
.kpi .k-val{font-size:20px;color:var(--ink);font-weight:800;margin-top:6px;letter-spacing:.3px;}
.kpi .k-val .unit{font-size:11px;font-weight:600;color:var(--muted);margin-left:2px;}
.kpi .k-val.big{font-size:19px;color:var(--brand-dark);}
.kpi .k-val em{font-style:normal;font-size:12px;color:var(--muted);font-weight:600;}
.sec-tab{display:inline-block;background:var(--brand-light);border-left:4px solid var(--brand);border-radius:0 4px 4px 0;padding:5px 12px;font-size:12.5px;font-weight:800;color:var(--brand-dark);letter-spacing:.5px;}
.sec-meta{float:right;font-size:9.5px;color:var(--muted);padding-top:7px;}
.foot{margin-top:14px;border-top:1px solid var(--line-soft);padding-top:7px;display:flex;align-items:center;justify-content:space-between;font-size:9px;color:var(--muted);}
.foot .pg{color:var(--brand-dark);font-weight:700;}
.foot .qr{width:44px;height:44px;background:repeating-linear-gradient(45deg,#335 0 2px,#fff 2px 4px);border:1px solid var(--line);opacity:.75;border-radius:2px;}
@page{size:A4;margin:0;}
@media print{html,body{background:#fff;}.sheet{box-shadow:none;margin:0;width:210mm;min-height:297mm;}}
"""

_SERVICE_CSS = _COMMON_CSS + r"""
.body-grid{margin-top:14px;display:grid;grid-template-columns:1.62fr 1fr;gap:14px;align-items:start;}
.kv2{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:8px;font-size:10.5px;}
.kv2 td{border:1px solid var(--line);padding:7px 8px;word-break:break-all;}
.kv2 td.k{background:#f7fbfa;color:var(--muted);font-weight:600;width:27%;white-space:nowrap;}
.kv2 td.v{font-weight:700;color:var(--ink);width:23%;}
.kv2 td.v.r{text-align:right;color:var(--brand-dark);font-variant-numeric:tabular-nums;}
table.dt{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:8px;font-size:11px;}
table.dt th,table.dt td{border:1px solid var(--line);padding:7px 9px;vertical-align:middle;}
table.dt td.lbl-cell{background:#f7fbfa;color:var(--muted);font-weight:600;white-space:nowrap;}
table.dt td.val-cell{color:var(--ink);font-weight:600;white-space:nowrap;}
table.dt td.num{text-align:right;font-variant-numeric:tabular-nums;font-weight:700;color:var(--brand-dark);white-space:nowrap;}
table.dt tr.total td{background:var(--brand-lighter);font-weight:800;}
table.dt tr.total td.num{color:var(--brand-dark);font-size:10px;}
.note{margin-top:9px;font-size:9px;line-height:1.7;color:var(--muted);}
.note b{color:var(--brand-dark);}
.panel{border:1px solid var(--line);border-radius:4px;overflow:hidden;}
.panel-h{background:var(--brand-light);color:var(--brand-dark);font-size:12px;font-weight:800;padding:6px 12px;border-bottom:1px solid var(--line);letter-spacing:.5px;}
.panel-b{padding:12px;}
.pay-lbl{font-size:10px;color:var(--muted);font-weight:600;}
.pay-amt{font-size:23px;color:var(--brand-dark);font-weight:800;text-align:right;letter-spacing:.5px;font-variant-numeric:tabular-nums;white-space:nowrap;}
.pay-amt .cur{font-size:14px;}.pay-amt .unit{font-size:12px;font-weight:600;color:var(--muted);margin-left:2px;}
.upper{margin-top:8px;font-size:10.5px;color:var(--ink);background:var(--brand-lighter);border:1px dashed var(--line);border-radius:3px;padding:7px 9px;line-height:1.6;}
.upper .t{color:var(--brand);font-weight:700;}
.analysis{margin-top:12px;font-size:10px;color:#40595b;line-height:1.7;}
.analysis .item{display:flex;gap:6px;margin-bottom:6px;}
.analysis .no{flex:none;width:16px;height:16px;border-radius:50%;background:var(--brand);color:#fff;font-size:9px;font-weight:700;display:flex;align-items:center;justify-content:center;}
.analysis .item b{color:var(--brand-dark);}
.sigs{margin-top:16px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:26px;font-size:11px;color:var(--muted);}
.sigs .line{border-bottom:1px solid #9fb4b4;padding-bottom:5px;min-height:42px;margin-top:4px;}
"""

_ASSESSMENT_CSS = _COMMON_CSS + r"""
table.dt{width:100%;border-collapse:collapse;margin-top:8px;font-size:10.5px;table-layout:fixed;}
table.dt th,table.dt td{border:1px solid var(--line);padding:5.5px 8px;text-align:center;}
table.dt th{background:var(--brand-light);color:var(--brand-dark);font-weight:800;white-space:nowrap;}
table.dt td.pt{text-align:left;font-weight:700;color:var(--brand-dark);white-space:nowrap;}
table.dt td.loc{text-align:left;color:var(--ink);white-space:nowrap;}
table.dt td.v{font-variant-numeric:tabular-nums;color:#33494b;}
table.dt td.ok{color:var(--brand);font-weight:700;}
table.dt td.cnt{color:var(--brand-dark);font-weight:800;font-variant-numeric:tabular-nums;}
table.dt tbody tr:nth-child(even){background:#fafdfc;}
.stat-strip{margin-top:10px;border:1px solid var(--line);border-radius:4px;overflow:hidden;display:grid;grid-template-columns:repeat(6,1fr);}
.stat-strip .cell{padding:9px 6px;text-align:center;border-right:1px solid var(--line-soft);background:var(--brand-lighter);}
.stat-strip .cell:last-child{border-right:0;background:var(--brand-light);}
.stat-strip .n{font-size:16px;font-weight:800;color:var(--brand-dark);font-variant-numeric:tabular-nums;}
.stat-strip .l{font-size:9px;color:var(--muted);margin-top:2px;}
.deduct{margin-top:12px;border:1px solid var(--line);border-radius:4px;padding:9px 12px;font-size:11px;}
.deduct .h{color:var(--brand-dark);font-weight:800;margin-bottom:4px;}.deduct .c{color:var(--ink);}
.note{margin-top:9px;font-size:9px;line-height:1.7;color:var(--muted);}.note b{color:var(--brand-dark);}
@media print{.sheet{padding-top:20mm;}table.dt th,table.dt td{padding:4px 8px;}}
"""

_POWER_CSS = _ASSESSMENT_CSS + r"""
table.dt td.total-label{background:var(--brand-light);color:var(--brand-dark);font-weight:800;}
table.dt td.total-value{background:var(--brand-light);color:var(--brand-dark);font-weight:800;}
.sigs{margin-top:14px;display:grid;grid-template-columns:repeat(3,1fr);gap:20px;font-size:9.5px;color:var(--muted);}
.sigs .line{border-bottom:1px solid var(--line);min-height:30px;margin-top:4px;}
"""

_EMBLEM = """<div class="emblem"><svg viewBox="0 0 40 40" fill="none"><path d="M8 36V15L20 6L32 15V36H8Z" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"/><rect x="16" y="24" width="8" height="12" fill="#fff"/><rect x="11.5" y="18" width="5" height="5" fill="#fff"/><rect x="23.5" y="18" width="5" height="5" fill="#fff"/></svg></div>"""


def _masthead(title: str, project_name: str, badge: str, outline: bool = False) -> str:
    return f"""<div class="masthead"><div class="brand-left">{_EMBLEM}<div class="brand-name"><div class="cn">{PARTY_A}</div><div class="en">{PARTY_A_EN}</div></div></div><div class="brand-center"><div class="co">{_e(_header_project(project_name))}</div><div class="ttl">{_e(title)}</div></div><div class="doc-badge{' outline' if outline else ''}">{_e(badge)}</div></div><div class="rule"></div>"""


def _footer() -> str:
    return f"""<div class="foot"><div>{PARTY_A}（甲方） · {_e(DEFAULT_SERVICE_UNIT)}（乙方）</div><div class="pg">第 1 页 / 共 1 页</div></div>"""


DEFAULT_SERVICE_UNIT = "山东泰和热力股份有限公司"


def render_service_html(raw: dict[str, Any]) -> str:
    data = _service_context(raw)
    task = data["task"]
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    project_name = str(data.get("project_name") or "")
    pass_rate = _percent(data.get("pass_rate"))
    deduct_rate = _percent(data.get("deduct_rate"))
    payable = _money(data.get("payable_amount"))
    base = _money(data.get("base_amount"))
    deduct = _money(data.get("deduct_amount"))
    other = _money(data.get("other_deduct_amount"))
    payable_cn = str(data.get("payable_chinese") or "")
    qualified = int(task.get("qualified_count") or 0)
    total = int(task.get("total_count") or 0)
    no_deduction = _dec(data.get("deduct_amount")) == 0 and _dec(data.get("other_deduct_amount")) == 0
    result_text = "无考核扣减及其他扣减项" if no_deduction else "考核扣减及其他扣减按明细核算"
    analysis_first = (
        f"本期考核 <b>{qualified} 次</b>测温全部达标，达标率 <b>{pass_rate}</b>。"
        if data["all_qualified"] else
        f"本期考核达标 <b>{qualified} / {total} 次</b>，达标率 <b>{pass_rate}</b>。"
    )
    same_as_base = _dec(data.get("payable_amount")) == _dec(data.get("base_amount"))
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>服务费结算单</title><style>{_SERVICE_CSS}</style></head><body><main class="sheet">
{_masthead('服务费结算单', project_name, '结 算 单 据')}
<div class="info-grid">
<div class="field"><span class="lbl">结算月份</span><span class="val">{_e(data.get('month'))}</span></div>
<div class="field"><span class="lbl">单据编号</span><span class="val">#{_e(data.get('id'))}</span></div>
<div class="field"><span class="lbl">服务期间</span><span class="val sm">{_e(data['service_period'])}</span></div>
<div class="field"><span class="lbl">供能季</span><span class="val">{_e(task.get('season'))}</span></div>
<div class="field" style="grid-column:span 2;"><span class="lbl">考核单位（甲方）</span><span class="val">{PARTY_A}</span></div>
<div class="field"><span class="lbl">服务单位（乙方）</span><span class="val sm">{_e(service_unit)}</span></div>
<div class="field"><span class="lbl">项目名称</span><span class="val sm">{_e(project_name)}</span></div>
</div>
<div class="kpis"><div class="kpi"><div class="k-lbl">应付金额（人民币）</div><div class="k-val big">{_e(payable)}</div></div><div class="kpi"><div class="k-lbl">考核达标率</div><div class="k-val">{_e(pass_rate)}</div></div><div class="kpi"><div class="k-lbl">考核扣费率</div><div class="k-val">{_e(deduct_rate)}</div></div></div>
<div class="body-grid"><div>
<div class="sec-tab">一、单据信息</div><table class="kv2"><tr><td class="k">结算月份</td><td class="v">{_e(data.get('month'))}</td><td class="k">单据编号</td><td class="v">{_e(data.get('id'))}</td></tr><tr><td class="k">服务期间</td><td class="v">{_e(data['service_period'])}</td><td class="k">供能季</td><td class="v">{_e(task.get('season'))}</td></tr></table>
<div class="sec-tab" style="margin-top:14px;">二、考核依据</div><table class="kv2"><tr><td class="k">关联考核任务</td><td class="v">#{_e(task.get('id'))} · {_e(task.get('month'))}</td><td class="k">达标次数</td><td class="v r">{qualified} / {total}</td></tr><tr><td class="k">达标率</td><td class="v r">{_e(pass_rate)}</td><td class="k">考核结论</td><td class="v">{_e(data['conclusion'])}</td></tr></table>
<div class="sec-tab" style="margin-top:14px;">三、服务费明细</div><table class="dt"><colgroup><col style="width:23%"><col style="width:32%"><col style="width:21%"><col style="width:24%"></colgroup><tr><td class="lbl-cell">服务费基准</td><td class="val-cell">{_e(base)}</td><td class="lbl-cell">扣费率</td><td class="num">{_e(deduct_rate)}</td></tr><tr><td class="lbl-cell">考核扣减金额</td><td class="val-cell">{_e(deduct)}</td><td class="lbl-cell">其他扣减金额</td><td class="num">{_e(other)}</td></tr><tr><td class="lbl-cell">其他扣减说明</td><td class="val-cell" colspan="3">{_e(data.get('other_deduct_note') or '无')}</td></tr><tr class="total"><td class="lbl-cell">应付金额合计</td><td class="val-cell" colspan="2">人民币{_e(payable_cn)}</td><td class="num">{_e(payable)}</td></tr></table>
<div class="note"><b>备注：</b>1. 本单据依据《{_e(project_name)}》考核结果生成，服务费按合同约定基准计取。<br>2. 本期考核达标率 {_e(pass_rate)}，{_e(result_text)}。<br>3. 本单据由系统根据考核与结算数据自动生成，签署后生效。</div>
</div><div><div class="panel"><div class="panel-h">结算概要</div><div class="panel-b"><div class="pay-lbl">应付金额（人民币）</div><div class="pay-amt"><span class="cur">¥</span> {_dec(data.get('payable_amount')):,.2f} <span class="unit">元</span></div><div class="upper"><span class="t">大写</span>　人民币{_e(payable_cn)}</div><div class="analysis"><div class="item"><span class="no">1</span><span>{analysis_first}</span></div><div class="item"><span class="no">2</span><span>服务费基准 <b>{_e(base)}</b>，扣费率 <b>{_e(deduct_rate)}</b>。</span></div><div class="item"><span class="no">3</span><span>考核扣减 <b>{_e(deduct)}</b>，其他扣减 <b>{_e(other)}</b>。</span></div><div class="item"><span class="no">4</span><span>实付金额 <b>{_e(payable)}</b>{'，与基准一致' if same_as_base else '，按考核及扣减规则核算'}。</span></div></div></div></div></div></div>
<div class="sigs"><div>甲方（{PARTY_A}）经办人：<div class="line"></div></div><div>乙方（山东泰和热力）确认人：<div class="line"></div></div><div>日期：<div class="line"></div></div></div>
<div class="foot"><div class="qr" title="二维码占位"></div><div>{PARTY_A}（甲方） · {_e(service_unit)}（乙方）</div><div class="pg">第 1 页 / 共 1 页</div></div>
</main></body></html>"""


def render_assessment_html(raw: dict[str, Any]) -> str:
    data = raw
    project_name = str(data.get("project_name") or "")
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    dates = list(data.get("measure_dates") or [])
    while len(dates) < 3:
        dates.append("—")
    rows = []
    for cell in data.get("cells") or []:
        values = list(cell.get("values") or [])
        while len(values) < 3:
            values.append({"value": "—", "status": "未测温"})
        cells_html = "".join(
            f'<td class="v">{_e(item.get("value"))}｜<span class="ok">{_e(item.get("status"))}</span></td>'
            for item in values[:3]
        )
        rows.append(
            f'<tr><td class="pt">{_e(cell.get("point_no"))}</td><td class="loc">{_e(cell.get("location"))}</td>'
            f'{cells_html}<td class="cnt">{int(cell.get("qualified_in_row") or 0)}/3</td></tr>'
        )
    deductions = list(data.get("deductions") or [])
    if deductions:
        deduct_html = "<br>".join(
            f'{_e(item.get("item_no"))}. {_e(item.get("subject"))}：{_money(item.get("amount"))}；{_e(item.get("note"))}'
            for item in deductions
        )
    else:
        deduct_html = f"无。本期 {int(data.get('valid_count') or 0)} 次测温全部达标，无异常记录，无其他扣减事项。"
    all_qualified = int(data.get("qualified_count") or 0) == int(data.get("valid_count") or 0)
    conclusion = "全部判定为达标" if all_qualified else "判定结果详见上表"
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>考核表</title><style>{_ASSESSMENT_CSS}</style></head><body><main class="sheet">
{_masthead('考核表', project_name, '考核依据附件', True)}
<div class="info-grid"><div class="field"><span class="lbl">考核月份</span><span class="val">{_e(data.get('month'))}</span></div><div class="field"><span class="lbl">关联任务</span><span class="val">#{_e(data.get('task_id'))} · {_e(data.get('season'))}</span></div><div class="field"><span class="lbl">考核单位（甲方）</span><span class="val">{PARTY_A}</span></div><div class="field"><span class="lbl">服务单位（乙方）</span><span class="val sm">{_e(service_unit)}</span></div><div class="field" style="grid-column:span 4;"><span class="lbl">项目名称</span><span class="val sm">{_e(project_name)}</span></div></div>
<div class="kpis"><div class="kpi"><div class="k-lbl">考核达标率</div><div class="k-val">{_e(_percent(data.get('pass_rate')))}</div></div><div class="kpi"><div class="k-lbl">达标次数</div><div class="k-val">{int(data.get('qualified_count') or 0)} <em>/ {int(data.get('expected_count') or 0)} 次</em></div></div><div class="kpi"><div class="k-lbl">异常 / 非营业时段</div><div class="k-val">{int(data.get('abnormal_count') or 0)} <em>/ {int(data.get('out_of_hours_count') or 0)} 次</em></div></div></div>
<div style="margin-top:14px;"><span class="sec-tab">一、48 次测温结果</span><span class="sec-meta">单位：测点 / 位置 / 达标判定</span></div>
<table class="dt"><colgroup><col style="width:9%"><col style="width:28%"><col><col><col><col style="width:11%"></colgroup><thead><tr><th>测点</th><th>位置</th><th>{_e(dates[0])}</th><th>{_e(dates[1])}</th><th>{_e(dates[2])}</th><th>达标</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<div style="margin-top:14px;"><span class="sec-tab">二、考核统计与其他扣减</span></div><div class="stat-strip"><div class="cell"><div class="n">{int(data.get('expected_count') or 0)}</div><div class="l">应测次数</div></div><div class="cell"><div class="n">{int(data.get('valid_count') or 0)}</div><div class="l">有效次数</div></div><div class="cell"><div class="n">{int(data.get('qualified_count') or 0)}</div><div class="l">达标次数</div></div><div class="cell"><div class="n">{int(data.get('abnormal_count') or 0)}</div><div class="l">异常次数</div></div><div class="cell"><div class="n">{int(data.get('out_of_hours_count') or 0)}</div><div class="l">非营业时段</div></div><div class="cell"><div class="n">{_e(_percent(data.get('pass_rate')))}</div><div class="l">达标率</div></div></div>
<div class="deduct"><div class="h">其他扣减</div><div class="c">{deduct_html}</div></div><div class="note"><b>说明：</b>1. 本表共 {len(data.get('cells') or [])} 个测点，每测点测温 3 次，合计 {int(data.get('expected_count') or 0)} 次；{_e(conclusion)}。<br>2. 数据由考核系统按测点与测温日期自动归集，作为服务费结算的考核依据附件。</div>
<div class="foot"><div>{PARTY_A}（甲方） · {_e(service_unit)}（乙方）</div><div class="pg">第 1 页 / 共 1 页</div></div>
</main></body></html>"""


def _num(value: Any, places: int = 2) -> str:
    return f"{_dec(value):,.{places}f}"


def _multiplier_text(value: Any) -> str:
    number = _dec(value)
    return str(int(number)) if number == number.to_integral_value() else format(number.normalize(), "f")


def render_power_html(raw: dict[str, Any]) -> str:
    data = raw
    task = data.get("task") or {}
    project_name = str(data.get("project_name") or DEFAULT_PROJECT_NAME)
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    service_period = f"{task.get('service_start') or '—'} 至 {task.get('service_end') or '—'}"
    payable = _money(data.get("payable_amount"))
    usage = f"{_num(data.get('power_usage'))} kWh"
    party_b_price = f"{_num(data.get('party_b_price'), 6)} 元/kWh"
    payable_cn = str(data.get("payable_chinese") or "")
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>转供电费结算单</title><style>{_POWER_CSS}</style></head><body><main class="sheet">
{_masthead('转供电费结算单', project_name, '结 算 单 据', True)}
<div class="info-grid"><div class="field"><span class="lbl">结算月份</span><span class="val">{_e(data.get('month'))}</span></div><div class="field"><span class="lbl">单据编号</span><span class="val">#{_e(data.get('id'))}</span></div><div class="field"><span class="lbl">服务期间</span><span class="val sm">{_e(service_period)}</span></div><div class="field"><span class="lbl">供能季</span><span class="val">{_e(task.get('season') or '—')}</span></div><div class="field"><span class="lbl">考核单位（甲方）</span><span class="val">{PARTY_A}</span></div><div class="field"><span class="lbl">服务单位（乙方）</span><span class="val sm">{_e(service_unit)}</span></div><div class="field" style="grid-column:span 2;"><span class="lbl">项目名称</span><span class="val sm">{_e(project_name)}</span></div></div>
<div class="kpis"><div class="kpi"><div class="k-lbl">应付金额（人民币）</div><div class="k-val big">{_e(payable)}</div></div><div class="kpi"><div class="k-lbl">用电量</div><div class="k-val">{_e(usage)}</div></div><div class="kpi"><div class="k-lbl">乙方电价（含损耗）</div><div class="k-val">{_e(party_b_price)}</div></div></div>
<div style="margin-top:14px;"><span class="sec-tab">一、单据信息</span><span class="sec-meta">单位：结算月份 / 期间 / 供能季</span></div>
<table class="dt"><colgroup><col style="width:16%"><col style="width:34%"><col style="width:16%"><col style="width:34%"></colgroup><tbody><tr><td class="pt">结算月份</td><td class="v">{_e(data.get('month'))}</td><td class="pt">单据编号</td><td class="v">#{_e(data.get('id'))}</td></tr><tr><td class="pt">服务期间</td><td class="v">{_e(service_period)}</td><td class="pt">供能季</td><td class="v">{_e(task.get('season') or '—')}</td></tr></tbody></table>
<div style="margin-top:14px;"><span class="sec-tab">二、转供电费明细</span><span class="sec-meta">单位：元 / kWh / 表码</span></div>
<table class="dt"><colgroup><col style="width:18%"><col style="width:32%"><col style="width:20%"><col style="width:30%"></colgroup><tbody><tr><td class="pt">甲方电价</td><td class="v">{_e(_num(data.get('party_a_price'), 4))} 元/kWh</td><td class="pt">乙方电价（含损耗）</td><td class="v">{_e(party_b_price)}</td></tr><tr><td class="pt">损耗率</td><td class="v">{_e(_percent(data.get('loss_rate')))}</td><td class="pt">账单号</td><td class="v">{_e(data.get('bill_no') or '—')}</td></tr><tr><td class="pt">起码</td><td class="v">{_e(_num(data.get('start_reading')))}</td><td class="pt">止码</td><td class="v">{_e(_num(data.get('end_reading')))}</td></tr><tr><td class="pt">倍率</td><td class="v">{_e(_multiplier_text(data.get('multiplier')))}</td><td class="pt">用电量</td><td class="cnt">{_e(usage)}</td></tr><tr><td class="total-label">应付金额合计</td><td class="total-value" colspan="2">人民币{_e(payable_cn)}</td><td class="total-value">{_e(payable)}</td></tr></tbody></table>
<div class="note"><b>说明：</b>1. 本单据依据电表读数与当期电价核算，转供电费按月清月结。<br>2. 乙方电价已包含损耗，用电量按（止码－起码）× 倍率计算。<br>3. 本单据由系统根据结算数据自动生成，经双方确认后生效。</div>
<div class="sigs"><div>甲方（{PARTY_A}）经办人：<div class="line"></div></div><div>乙方（山东泰和热力）确认人：<div class="line"></div></div><div>日期：<div class="line"></div></div></div>
<div class="foot"><div>{PARTY_A}（甲方） · {_e(service_unit)}（乙方）</div><div class="pg">第 1 页 / 共 1 页</div></div>
</main></body></html>"""


def _find_edge() -> Path:
    candidates = [
        os.environ.get("EDGE_PATH"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return Path(item)
    raise DocumentExportError("未找到 Microsoft Edge，无法生成单页 PDF")


def build_pdf(html: str) -> bytes:
    edge = _find_edge()
    # 本机 Edge 无头打印在 Windows 系统临时目录会挂起，改用项目内固定临时目录。
    work_root = Path(__file__).resolve().parents[2] / ".tmp_document_export"
    work_root.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix="doc_", dir=work_root))
    html_path = root / "document.html"
    pdf_path = root / "document.pdf"
    profile = root / "profile"
    html_path.write_text(html, encoding="utf-8")
    command = [
        str(edge), "--headless=new", "--disable-gpu", "--disable-extensions",
        "--no-sandbox", "--disable-dev-shm-usage", "--no-first-run",
        "--no-default-browser-check", "--no-pdf-header-footer",
        "--disable-background-networking", "--disable-component-update",
        "--disable-sync", "--disable-default-apps", "--no-pings",
        f"--user-data-dir={profile}", f"--print-to-pdf={pdf_path}", html_path.as_uri(),
    ]
    process = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    content: bytes | None = None
    # 部分环境下 Edge 无头打印启动较慢（实测 20~130s 波动），留出充足余量避免误判超时。
    deadline = time.monotonic() + 240
    try:
            while time.monotonic() < deadline:
                if pdf_path.is_file() and pdf_path.stat().st_size > 0:
                    try:
                        candidate = pdf_path.read_bytes()
                        if len(PdfReader(BytesIO(candidate)).pages) == 1:
                            content = candidate
                            break
                    except Exception:
                        # Edge 写完 PDF 的瞬间可能仍持有文件锁，或文件尚未写完整。
                        pass
            # Edge 主进程可能先于渲染子进程退出，只以可解析的单页 PDF 为成功条件。
            time.sleep(0.2)
    finally:
        if process.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    timeout=15,
                )
            except subprocess.TimeoutExpired:
                # Windows 进程树清理本身也可能挂起，必须限制等待时间。
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                # 进程清理失败不覆盖已成功生成的 PDF。
                pass
        html_path.unlink(missing_ok=True)
        pdf_path.unlink(missing_ok=True)
    if content is None:
        raise DocumentExportError("PDF 生成失败或超时")
    reader = PdfReader(BytesIO(content))
    if len(reader.pages) != 1:
        raise DocumentExportError(f"PDF 页数校验失败：当前 {len(reader.pages)} 页，要求单页")
    page = reader.pages[0]
    width = float(page.mediabox.width)
    height = float(page.mediabox.height)
    if abs(width - 595.28) > 2 or abs(height - 841.89) > 2:
        raise DocumentExportError("PDF 页面尺寸校验失败：要求 A4")
    return content


def _set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")


def _set_cell_border(cell, color: str = LINE, size: str = "4") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        tag = qn(f"w:{edge}")
        node = borders.find(tag)
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:color"), color)


def _set_cell_margins(cell, top: int = 60, start: int = 90, bottom: int = 60, end: int = 90) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def _set_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def _prevent_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def _set_run_font(run, size: float, color: str = INK, bold: bool = False) -> None:
    run.font.name = FONT_EN
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT_CN)


def _write_cell(cell, text: str, *, size: float = 9, color: str = INK, bold: bool = False,
                align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT, fill: str | None = None) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run(str(text))
    _set_run_font(run, size, color, bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    _set_cell_margins(cell)
    if fill:
        _set_cell_shading(cell, fill)
    _set_cell_border(cell)


def _write_label_value(cell, label: str, value: str, *, value_size: float = 9.5) -> None:
    cell.text = ""
    p1 = cell.paragraphs[0]
    p1.paragraph_format.space_after = Pt(1)
    r1 = p1.add_run(label)
    _set_run_font(r1, 7.5, BRAND, True)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(0)
    r2 = p2.add_run(value)
    _set_run_font(r2, value_size, INK, True)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    _set_cell_margins(cell, 50, 90, 50, 90)
    _set_cell_border(cell)


def _new_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.4)
    section.bottom_margin = Cm(1.6)
    section.left_margin = Cm(1.3)
    section.right_margin = Cm(1.3)
    section.header_distance = Cm(0.6)
    section.footer_distance = Cm(0.7)
    normal = doc.styles["Normal"]
    normal.font.name = FONT_EN
    normal.font.size = Pt(9)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0
    return doc


def _set_table_widths(table, widths_cm: list[float]) -> None:
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for row in table.rows:
        for idx, width in enumerate(widths_cm):
            if idx < len(row.cells):
                row.cells[idx].width = Cm(width)
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")


def _spacer(doc: Document, points: float = 3) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run("")
    _set_run_font(run, points)


def _section_title(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), BRAND_LIGHT)
    p_pr.append(shd)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "20")
    left.set(qn("w:color"), BRAND)
    left.set(qn("w:space"), "4")
    borders.append(left)
    p_pr.append(borders)
    run = p.add_run(f"▌ {text}")
    _set_run_font(run, 10, BRAND_DARK, True)


def _header_table(doc: Document, title: str, project_name: str, badge: str, outline: bool = False) -> None:
    table = doc.add_table(rows=1, cols=3)
    _set_table_widths(table, [5.4, 8.6, 4.4])
    left, center, right = table.rows[0].cells
    _write_cell(left, f"▣  {PARTY_A}", size=13, color=BRAND_DARK, bold=True, fill=WHITE)
    _write_cell(center, "", fill=WHITE)
    p = center.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(_header_project(project_name))
    _set_run_font(r, 9.5, BRAND_DARK, True)
    p2 = center.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = p2.add_run(title)
    _set_run_font(r2, 18, BRAND_DARK, True)
    _write_cell(right, badge, size=8, color=BRAND_DARK if outline else WHITE, bold=True,
                align=WD_ALIGN_PARAGRAPH.CENTER, fill=WHITE if outline else BRAND)
    for cell in table.rows[0].cells:
        _set_cell_margins(cell, 30, 60, 30, 60)
    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(1)
    rule.paragraph_format.space_after = Pt(2)
    p_pr = rule._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    for edge, size, color in (("top", "18", BRAND), ("bottom", "6", BRAND)):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), size)
        node.set(qn("w:color"), color)
        node.set(qn("w:space"), "1")
        borders.append(node)
    p_pr.append(borders)


def _info_table(doc: Document, fields: list[tuple[str, str]], project_name: str, service_unit: str = DEFAULT_SERVICE_UNIT) -> None:
    table = doc.add_table(rows=2, cols=4)
    _set_table_widths(table, [4.6, 4.6, 4.6, 4.6])
    for idx, (label, value) in enumerate(fields[:4]):
        _write_label_value(table.cell(0, idx), label, value, value_size=8.5 if len(value) > 18 else 9.5)
    _write_label_value(table.cell(1, 0), "考核单位（甲方）", PARTY_A)
    _write_label_value(table.cell(1, 1), "服务单位（乙方）", service_unit, value_size=8)
    merged = table.cell(1, 2).merge(table.cell(1, 3))
    _write_label_value(merged, "项目名称", project_name, value_size=8.5)


def _kpi_table(doc: Document, items: list[tuple[str, str]]) -> None:
    table = doc.add_table(rows=2, cols=3)
    _set_table_widths(table, [6.13, 6.13, 6.14])
    for idx, (label, value) in enumerate(items):
        _write_cell(table.cell(0, idx), label, size=8, color=BRAND_DARK, bold=True, fill=BRAND_LIGHT)
        _write_cell(table.cell(1, idx), value, size=16 if len(value) < 14 else 13,
                    color=BRAND_DARK, bold=True, fill=BRAND_LIGHTER)


def _footer(doc: Document, service_unit: str) -> None:
    footer = doc.sections[0].footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    top = OxmlElement("w:top")
    top.set(qn("w:val"), "single")
    top.set(qn("w:sz"), "4")
    top.set(qn("w:color"), LINE_SOFT)
    top.set(qn("w:space"), "4")
    borders.append(top)
    p_pr.append(borders)
    run = p.add_run(f"{PARTY_A}（甲方） · {service_unit}（乙方）　　第 ")
    _set_run_font(run, 7.5, MUTED)
    _add_field(p, "PAGE")
    run = p.add_run(" 页 / 共 ")
    _set_run_font(run, 7.5, MUTED)
    _add_field(p, "NUMPAGES")
    run = p.add_run(" 页")
    _set_run_font(run, 7.5, MUTED)


def _add_field(paragraph, field: str) -> None:
    run = paragraph.add_run()
    _set_run_font(run, 7.5, BRAND_DARK, True)
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field} "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr)
    run._r.append(fld_char2)


def _kv_table(doc: Document, rows: list[list[str]], numeric_cols: set[int] | None = None) -> None:
    table = doc.add_table(rows=len(rows), cols=4)
    _set_table_widths(table, [3.4, 5.8, 3.4, 5.8])
    numeric_cols = numeric_cols or set()
    for r_idx, values in enumerate(rows):
        for c_idx, value in enumerate(values):
            is_label = c_idx in (0, 2)
            _write_cell(
                table.cell(r_idx, c_idx), value,
                size=8.2, color=MUTED if is_label else (BRAND_DARK if c_idx in numeric_cols else INK),
                bold=not is_label, fill=BRAND_LIGHTER if is_label else WHITE,
                align=WD_ALIGN_PARAGRAPH.RIGHT if c_idx in numeric_cols else WD_ALIGN_PARAGRAPH.LEFT,
            )


def build_service_docx(raw: dict[str, Any]) -> bytes:
    data = _service_context(raw)
    task = data["task"]
    project_name = str(data.get("project_name") or "")
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    doc = _new_document()
    _header_table(doc, "服务费结算单", project_name, "结 算 单 据")
    _spacer(doc, 2)
    _info_table(doc, [
        ("结算月份", str(data.get("month") or "")),
        ("单据编号", f"#{data.get('id')}"),
        ("服务期间", data["service_period"]),
        ("供能季", str(task.get("season") or "")),
    ], project_name, service_unit)
    _spacer(doc, 2)
    _kpi_table(doc, [
        ("应付金额（人民币）", _money(data.get("payable_amount"))),
        ("考核达标率", _percent(data.get("pass_rate"))),
        ("考核扣费率", _percent(data.get("deduct_rate"))),
    ])

    _section_title(doc, "一、单据信息")
    _kv_table(doc, [
        ["结算月份", str(data.get("month") or ""), "单据编号", str(data.get("id") or "")],
        ["服务期间", data["service_period"], "供能季", str(task.get("season") or "")],
    ])
    _section_title(doc, "二、考核依据")
    _kv_table(doc, [[
        "关联考核任务", f"#{task.get('id')} · {task.get('month')}",
        "达标次数", f"{int(task.get('qualified_count') or 0)} / {int(task.get('total_count') or 0)}",
    ], [
        "达标率", _percent(data.get("pass_rate")), "考核结论", data["conclusion"],
    ]], numeric_cols={1, 3})
    _section_title(doc, "三、服务费明细")
    table = doc.add_table(rows=4, cols=4)
    _set_table_widths(table, [3.4, 6.2, 3.4, 5.4])
    values = [
        ["服务费基准", _money(data.get("base_amount")), "扣费率", _percent(data.get("deduct_rate"))],
        ["考核扣减金额", _money(data.get("deduct_amount")), "其他扣减金额", _money(data.get("other_deduct_amount"))],
        ["其他扣减说明", str(data.get("other_deduct_note") or "无"), "", ""],
        ["应付金额合计", f"人民币{data.get('payable_chinese') or ''}", "", _money(data.get("payable_amount"))],
    ]
    for r_idx, row_values in enumerate(values):
        for c_idx, value in enumerate(row_values):
            is_label = c_idx in (0, 2) and value != ""
            _write_cell(table.cell(r_idx, c_idx), value, size=8.2 if r_idx < 3 else 7.8,
                        color=MUTED if is_label else (BRAND_DARK if c_idx == 3 else INK),
                        bold=not is_label, fill=BRAND_LIGHTER if is_label or r_idx == 3 else WHITE,
                        align=WD_ALIGN_PARAGRAPH.RIGHT if c_idx == 3 else WD_ALIGN_PARAGRAPH.LEFT)
    table.cell(2, 1).merge(table.cell(2, 3))
    table.cell(3, 1).merge(table.cell(3, 2))

    _section_title(doc, "结算概要")
    summary = doc.add_table(rows=1, cols=2)
    _set_table_widths(summary, [11.8, 6.6])
    left, right = summary.rows[0].cells
    _write_cell(left, "", fill=BRAND_LIGHTER)
    p = left.paragraphs[0]
    r = p.add_run(f"大写：人民币{data.get('payable_chinese') or ''}")
    _set_run_font(r, 8.5, BRAND_DARK, True)
    p2 = left.add_paragraph()
    p2.paragraph_format.space_before = Pt(3)
    qualified = int(task.get("qualified_count") or 0)
    total = int(task.get("total_count") or 0)
    first = f"本期考核{qualified}次测温全部达标" if data["all_qualified"] else f"本期考核达标{qualified}/{total}次"
    text = (
        f"{first}，达标率{_percent(data.get('pass_rate'))}；"
        f"服务费基准{_money(data.get('base_amount'))}，扣费率{_percent(data.get('deduct_rate'))}；"
        f"考核扣减{_money(data.get('deduct_amount'))}，其他扣减{_money(data.get('other_deduct_amount'))}。"
    )
    r2 = p2.add_run(text)
    _set_run_font(r2, 7.8, INK)
    _write_cell(right, "", fill=BRAND_LIGHT)
    p = right.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run("应付金额")
    _set_run_font(r, 8, MUTED, True)
    p2 = right.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r2 = p2.add_run(_money(data.get("payable_amount")))
    _set_run_font(r2, 14, BRAND_DARK, True)

    _section_title(doc, "签署")
    sig = doc.add_table(rows=1, cols=3)
    _set_table_widths(sig, [6.13, 6.13, 6.14])
    for cell, text in zip(sig.rows[0].cells, [
        f"甲方（{PARTY_A}）经办人：", "乙方（山东泰和热力）确认人：", "日期：",
    ]):
        _write_cell(cell, text, size=8, color=MUTED, fill=WHITE)
        cell.paragraphs[0].paragraph_format.space_after = Pt(22)
        tc_pr = cell._tc.get_or_add_tcPr()
        borders = tc_pr.first_child_found_in("w:tcBorders")
        bottom = borders.find(qn("w:bottom")) if borders is not None else None
        if bottom is not None:
            bottom.set(qn("w:color"), "9FB4B4")
            bottom.set(qn("w:sz"), "6")
    _footer(doc, service_unit)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def build_power_docx(raw: dict[str, Any]) -> bytes:
    data = raw
    task = data.get("task") or {}
    project_name = str(data.get("project_name") or DEFAULT_PROJECT_NAME)
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    service_period = f"{task.get('service_start') or '—'} 至 {task.get('service_end') or '—'}"
    payable = _money(data.get("payable_amount"))
    usage = f"{_num(data.get('power_usage'))} kWh"
    party_b_price = f"{_num(data.get('party_b_price'), 6)} 元/kWh"
    payable_cn = str(data.get("payable_chinese") or "")
    doc = _new_document()
    _header_table(doc, "转供电费结算单", project_name, "结 算 单 据", outline=True)
    _spacer(doc, 2)
    _info_table(doc, [
        ("结算月份", str(data.get("month") or "")),
        ("单据编号", f"#{data.get('id')}"),
        ("服务期间", service_period),
        ("供能季", str(task.get("season") or "—")),
    ], project_name, service_unit)
    _spacer(doc, 2)
    _kpi_table(doc, [
        ("应付金额（人民币）", payable),
        ("用电量", usage),
        ("乙方电价（含损耗）", party_b_price),
    ])

    _section_title(doc, "一、单据信息")
    _kv_table(doc, [
        ["结算月份", str(data.get("month") or ""), "单据编号", str(data.get("id") or "")],
        ["服务期间", service_period, "供能季", str(task.get("season") or "—")],
    ])

    _section_title(doc, "二、转供电费明细")
    table = doc.add_table(rows=5, cols=4)
    _set_table_widths(table, [3.2, 5.4, 3.8, 6.0])
    values = [
        ["甲方电价", f"{_num(data.get('party_a_price'), 4)} 元/kWh", "乙方电价（含损耗）", party_b_price],
        ["损耗率", _percent(data.get("loss_rate")), "账单号", str(data.get("bill_no") or "—")],
        ["起码", _num(data.get("start_reading")), "止码", _num(data.get("end_reading"))],
        ["倍率", _multiplier_text(data.get("multiplier")), "用电量", usage],
        ["应付金额合计", f"人民币{payable_cn}", "", payable],
    ]
    for r_idx, row_values in enumerate(values):
        for c_idx, value in enumerate(row_values):
            is_label = c_idx in (0, 2) and value != ""
            is_total = r_idx == 4
            _write_cell(
                table.cell(r_idx, c_idx), value,
                size=7.8 if r_idx < 4 else 7.5,
                color=MUTED if is_label else (BRAND_DARK if c_idx == 3 or is_total else INK),
                bold=not is_label,
                fill=BRAND_LIGHTER if is_label or is_total else WHITE,
                align=WD_ALIGN_PARAGRAPH.RIGHT if c_idx == 3 else WD_ALIGN_PARAGRAPH.LEFT,
            )
            _set_cell_margins(table.cell(r_idx, c_idx), 35, 55, 35, 55)
        _prevent_split(table.rows[r_idx])
    table.cell(4, 1).merge(table.cell(4, 2))

    _section_title(doc, "三、结算说明")
    note = doc.add_table(rows=1, cols=1)
    _set_table_widths(note, [18.4])
    _write_cell(
        note.cell(0, 0),
        "1. 本单据依据电表读数与当期电价核算，转供电费按月清月结。\n"
        "2. 乙方电价已包含损耗，用电量按（止码－起码）× 倍率计算。\n"
        "3. 本单据由系统根据结算数据自动生成，经双方确认后生效。",
        size=7.8, color=MUTED, fill=WHITE,
    )

    _section_title(doc, "签署")
    sig = doc.add_table(rows=1, cols=3)
    _set_table_widths(sig, [6.13, 6.13, 6.14])
    for cell, text in zip(sig.rows[0].cells, [
        f"甲方（{PARTY_A}）经办人：", "乙方（山东泰和热力）确认人：", "日期：",
    ]):
        _write_cell(cell, text, size=8, color=MUTED, fill=WHITE)
        cell.paragraphs[0].paragraph_format.space_after = Pt(22)
        tc_pr = cell._tc.get_or_add_tcPr()
        borders = tc_pr.first_child_found_in("w:tcBorders")
        bottom = borders.find(qn("w:bottom")) if borders is not None else None
        if bottom is not None:
            bottom.set(qn("w:color"), "9FB4B4")
            bottom.set(qn("w:sz"), "6")
    _footer(doc, service_unit)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def build_assessment_docx(raw: dict[str, Any]) -> bytes:
    data = raw
    project_name = str(data.get("project_name") or "")
    service_unit = str(data.get("service_unit") or DEFAULT_SERVICE_UNIT)
    dates = list(data.get("measure_dates") or [])
    while len(dates) < 3:
        dates.append("—")
    doc = _new_document()
    _header_table(doc, "考核表", project_name, "考核依据附件", outline=True)
    _spacer(doc, 2)
    _info_table(doc, [
        ("考核月份", str(data.get("month") or "")),
        ("关联任务", f"#{data.get('task_id')} · {data.get('season')}"),
        ("考核单位（甲方）", PARTY_A),
        ("服务单位（乙方）", service_unit),
    ], project_name, service_unit)
    _spacer(doc, 2)
    _kpi_table(doc, [
        ("考核达标率", _percent(data.get("pass_rate"))),
        ("达标次数", f"{int(data.get('qualified_count') or 0)} / {int(data.get('expected_count') or 0)} 次"),
        ("异常 / 非营业时段", f"{int(data.get('abnormal_count') or 0)} / {int(data.get('out_of_hours_count') or 0)} 次"),
    ])
    _section_title(doc, "一、48 次测温结果")
    cells = list(data.get("cells") or [])
    table = doc.add_table(rows=len(cells) + 1, cols=6)
    _set_table_widths(table, [1.5, 5.5, 3.0, 3.0, 3.0, 2.4])
    headers = ["测点", "位置", str(dates[0]), str(dates[1]), str(dates[2]), "达标"]
    for idx, text in enumerate(headers):
        _write_cell(table.cell(0, idx), text, size=7.5, color=BRAND_DARK, bold=True,
                    fill=BRAND_LIGHT, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_margins(table.cell(0, idx), 35, 45, 35, 45)
    _set_repeat_header(table.rows[0])
    for r_idx, cell_data in enumerate(cells, start=1):
        values = list(cell_data.get("values") or [])
        while len(values) < 3:
            values.append({"value": "—", "status": "未测温"})
        row_values = [
            str(cell_data.get("point_no") or ""), str(cell_data.get("location") or ""),
            *[f"{item.get('value')}｜{item.get('status')}" for item in values[:3]],
            f"{int(cell_data.get('qualified_in_row') or 0)}/3",
        ]
        for c_idx, text in enumerate(row_values):
            fill = "FAFDFC" if r_idx % 2 == 0 else WHITE
            color = BRAND_DARK if c_idx in (0, 5) else INK
            _write_cell(table.cell(r_idx, c_idx), text, size=7.2, color=color,
                        bold=c_idx in (0, 5), fill=fill,
                        align=WD_ALIGN_PARAGRAPH.LEFT if c_idx == 1 else WD_ALIGN_PARAGRAPH.CENTER)
            _set_cell_margins(table.cell(r_idx, c_idx), 22, 40, 22, 40)
        _prevent_split(table.rows[r_idx])

    _section_title(doc, "二、考核统计与其他扣减")
    stats = doc.add_table(rows=2, cols=6)
    _set_table_widths(stats, [3.06, 3.06, 3.06, 3.06, 3.06, 3.1])
    stat_values = [
        int(data.get("expected_count") or 0), int(data.get("valid_count") or 0),
        int(data.get("qualified_count") or 0), int(data.get("abnormal_count") or 0),
        int(data.get("out_of_hours_count") or 0), _percent(data.get("pass_rate")),
    ]
    stat_labels = ["应测次数", "有效次数", "达标次数", "异常次数", "非营业时段", "达标率"]
    for idx, (value, label) in enumerate(zip(stat_values, stat_labels)):
        _write_cell(stats.cell(0, idx), str(value), size=11, color=BRAND_DARK, bold=True,
                    fill=BRAND_LIGHT if idx == 5 else BRAND_LIGHTER, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write_cell(stats.cell(1, idx), label, size=7, color=MUTED,
                    fill=BRAND_LIGHT if idx == 5 else BRAND_LIGHTER, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_margins(stats.cell(0, idx), 25, 35, 15, 35)
        _set_cell_margins(stats.cell(1, idx), 10, 35, 25, 35)

    _section_title(doc, "其他扣减")
    deductions = list(data.get("deductions") or [])
    if deductions:
        deduction_text = "\n".join(
            f"{item.get('item_no')}. {item.get('subject')}：{_money(item.get('amount'))}；{item.get('note')}"
            for item in deductions
        )
    else:
        deduction_text = f"无。本期{int(data.get('valid_count') or 0)}次测温全部达标，无异常记录，无其他扣减事项。"
    box = doc.add_table(rows=1, cols=1)
    _set_table_widths(box, [18.4])
    _write_cell(box.cell(0, 0), deduction_text, size=8, color=INK, fill=WHITE)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(0)
    all_qualified = int(data.get("qualified_count") or 0) == int(data.get("valid_count") or 0)
    conclusion = "全部判定为达标" if all_qualified else "判定结果详见上表"
    text = (
        f"说明：1. 本表共{len(cells)}个测点，每测点测温3次，合计{int(data.get('expected_count') or 0)}次；{conclusion}。"
        "2. 数据由考核系统按测点与测温日期自动归集，作为服务费结算的考核依据附件。"
    )
    run = p.add_run(text)
    _set_run_font(run, 7.2, MUTED)
    _footer(doc, service_unit)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
