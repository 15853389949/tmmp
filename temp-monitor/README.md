# 温度监测管理平台

淄博商厦总店冷热联供项目。本地 Web 应用：Vue 3 前端 + Python FastAPI 后端 + SQLite。

**本项目仅本地运行，不含移动端。考核用测温数据来自人工录入或 Excel/CSV 批量导入；签字件以扫描件形式存于本地目录。网上测温平台导出的数据仅作参考/佐证，不参与达标率、考核与结算。**

程序启动后浏览器打开登录页，用本地账号登录后即可办理业务：测点档案、测温录入、月度考核、结算管理、平台监测、历史报表、附件管理。

业务规则依据《温度监测管理平台开发文档》，所有规则实现在 `app/core/`，与 Web 框架解耦，可独立测试；规则标注【规则】不可变更，技术实现标注【设计】可调整。

## 一键启动（Windows）

双击项目目录下的 `start.bat` 即可启动服务，并自动打开登录页 `http://127.0.0.1:8000/`。

- 脚本自动探测已安装依赖的 Python：项目 `.venv` → WorkBuddy 内置 Python → PATH 中的 `python`，优先使用项目独立虚拟环境；
- 后台等待服务真正就绪后才打开浏览器（避免抢跑导致"该页无法访问"），并使用**系统默认浏览器**的独立新窗口打开干净地址；
- 默认浏览器由 Windows 关联设置自动识别（本机为 Slimjet）。如需强制指定，可设置环境变量 `TM_BROWSER=<浏览器 exe 完整路径>`；
- 首次启动自动建表并写入 3 个本地账号；按 `Ctrl+C` 停止服务；
- `start.bat --check`：仅做环境自检，不启动服务（排查"找不到模块"时先跑它）；
- `start.bat --no-browser`：启动服务但不自动打开浏览器。

> HTML 入口强制 `no-store`、构建保留旧哈希资源：杜绝"浏览器缓存旧 HTML 引用已删除 JS"导致的首次白屏。若仍遇到旧页面残留，按 `Ctrl+F5` 强制刷新一次即可。

> 项目已建立独立虚拟环境 `.venv/`；前端产物已构建到 `web/dist/` 并随代码提交，由 FastAPI 直接托管，无需 Node 环境、无需单独启动前端服务。仅 `.venv/` 与 `web/node_modules/` 被忽略提交。

## 前端（Vue 3）

前端源码在 `web/`，采用 Vite + Vue 3 + TypeScript + Vue Router + Pinia + Axios。开发时可用热更新：

```bash
cd E:/TMMP/temp-monitor/web
npm install                      # 已装可跳过
npm run dev                      # http://localhost:5173，/api 代理到 8000
npm run build                    # 构建到 web/dist/，由后端托管
```

登录后侧边栏即为业务办理入口。JWT 保存在浏览器 localStorage，请求由 Axios 拦截器自动注入 `Bearer` 头，401 时自动跳回登录页。

> **月度考核**：管理员可对已生成的任务执行编辑、保存、删除；已锁定或已生成结算单的任务不可删除，删除时关联测温记录保留但解除任务绑定。
> **测温录入**：列表每行提供"修改/删除"，修改会重新判定达标；删除为逻辑删除（保留审计轨迹）。

> **演示账号**默认不在登录页展示。仅本地演示需要时，在 `web/` 下复制 `.env.example` 为 `.env`，将 `VITE_SHOW_DEMO_ACCOUNTS=true`，再执行 `npm run build` 才会生效。正式交付给甲方时保持默认（隐藏），避免泄露默认密码。初始账号由服务端种子脚本创建（见下方表格），首次部署后建议改密。

## 快速开始（虚拟环境）

项目已自带 `.venv/`，日常命令直接用其中的 Python：

```bash
cd E:/TMMP/temp-monitor
PY=.venv/Scripts/python.exe    # Windows；脚本探测用的也是这个解释器

# 运行测试（77 个：规则引擎/服务层/导入解析/平台监测/端到端闭环）
$PY -m pytest -q

# 启动服务
$PY -m uvicorn app.main:app --reload --port 8000

# 接口文档（Swagger UI）
# http://localhost:8000/docs
```

如需重建虚拟环境：

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip
.venv/Scripts/python.exe -m pip install "fastapi>=0.110" "uvicorn[standard]>=0.27" \
  "pydantic>=2.6" "pydantic-settings>=2.2" "SQLAlchemy>=2.0" "PyMySQL>=1.1" \
  "python-jose[cryptography]>=3.3" "passlib[bcrypt]>=1.7" "python-multipart>=0.0.9" \
  openpyxl "xlrd>=2.0" "pytest>=8.0" "httpx>=0.27" "alembic>=1.13" -i https://pypi.org/simple
```

首次启动会自动建表并写入 2 个本地账号（密码见 `.env.example`，可在 `.env` 覆盖）。
两个账号同属甲方（同一主体），按职责分工使用；乙方不接触本系统：

| 账号 | 角色 | 分工说明 |
|------|------|----------|
| admin | 管理员 | 偏系统配置：测点档案、系统配置、账号、审计日志；同时具备全部业务权限 |
| party_a | 甲方（用能方） | 偏业务办理：测温录入/导入、考核汇总与锁定、结算生成/确认/锁定、查询与报表 |

登录：`POST /api/v1/auth/login`，拿到 token 后在 Swagger 页面点「Authorize」填入 `Bearer <token>` 即可。

## 测温数据录入流程

1. 生成月度考核任务：`POST /assessments/tasks`（固定 3 次测温、48 条明细）；
2. 下载模板：`GET /readings/template`（Excel，含中英文表头示例）；
3. 填写后导入：`POST /readings/import?assess_id=<id>`，上传 `.xlsx` 或 `.csv`，自动识别表头；
4. 汇总核算：`POST /assessments/tasks/{id}/summarize`；
5. 生成结算单 → 签字扫描件归档 → 锁定。

导入表头（中文/英文均可）：`测点编号/point_no`、`测温时间/measure_time`、`测温次序/measure_seq`、`温度/temp_value`、`符合性/compliance`。空间测点填温度，供回水测点填「符合/异常」。

## 平台监测数据（仅供参考/佐证）

网上测温平台导出的室温数据可导入本地作人工测温的参考，与考核结算**物理隔离**。

1. 在「平台监测」页上传平台导出的 `.xls/.xlsx/.csv` 原文件（无需改表头），可下载导入说明；
2. 系统按"房间名称 + 楼层东/西方位"自动映射到 T01–T14（如 `1-1-2层东HOPESHOW` → T05），映射可在页面维护，人工映射优先于自动映射；
3. 无法识别的房间进入「待映射」列表，人工指定测点后自动建立映射；G01/G02 待平台补充数据后可按房间名精确映射；
4. 重复文件默认拦截，按"测点+采集时间"去重（跳过/覆盖可选）；
5. 测温录入与月度考核明细中会显示浅色的「平台参考温度」列（按测点+相近时间匹配），仅展示不参与判定。

数据落在独立表 `biz_monitor_batch / biz_monitor_reading / biz_monitor_mapping`，不写入人工测温表、考核明细与结算表。解析 `.xls` 依赖 `xlrd`（已纳入依赖清单）。详细设计见 `../docs/平台监测数据联动开发设计文档.docx`。

## 目录结构

```
app/
  core/          规则引擎（rules/calculator/money/security）—— 纯标准库+JWT
  models/        15 张 ORM 表（含 3 张平台监测表，与考核结算隔离）
  schemas/       Pydantic 请求/响应模型
  api/v1/        API 路由（auth/points/calculation/assessments/readings/
                settlements/reports/attachments/monitoring）
  services/      业务服务层（assessment/settlement/importer/
                monitor_importer/monitor_mapping/monitor_service/
                attachment/audit/bootstrap）
  api/deps.py    本地鉴权与角色校验
  middleware.py  HTTP 审计中间件（写操作留痕）
  config.py/database.py/main.py
web/             Vue 3 前端源码（Vite/TS/Router/Pinia）
  src/views/     登录页 + 7 个业务页面（含平台监测）
  src/api/       Axios 封装（JWT 注入/401 拦截）+ 端点定义
  src/stores/    鉴权状态
  dist/          构建产物（由 FastAPI 托管，npm run build 生成）
tests/           单元测试 + 端到端闭环测试 + 应用路由测试
alembic/         数据库迁移配置
storage/         本地附件目录（签字件/发票/账单，运行时自动生成）
```

## 配置

复制 `.env.example` 为 `.env`。关键配置：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| DATABASE_URL | sqlite:///./temp_monitor.db | 仅本地运行，SQLite 足够 |
| STORAGE_DIR | ./storage | 本地附件根目录 |
| SECRET_KEY | change-me-in-production | JWT 签名密钥，建议修改 |

## API 一览（38 个端点）

| 分组 | 前缀 | 主要功能 |
|------|------|----------|
| 本地账号 | /auth | 登录、当前用户 |
| 测点档案 | /points | 测点列表、新增、编辑保存、删除（编号不可变，变更留痕） |
| 规则计算 | /calculation | 考核服务费试算、电费试算 |
| 月度考核 | /assessments | 任务生成、48 条明细、汇总、编辑保存、删除 |
| 测温录入 | /readings | 单条录入、批量录入、Excel/CSV 导入、模板下载、记录增删改 |
| 结算单 | /settlements | 服务费/电费生成、状态流转、锁定 |
| 平台监测 | /monitoring | 文件导入、批次/明细/待映射/映射查询、映射维护、比对参考 |
| 历史报表 | /reports | 考核/结算档案、测点变更、审计日志、CSV 导出 |
| 附件 | /attachments | 上传、下载、SHA256 哈希校验 |

## 关键业务规则（对应开发文档 BR 编号）

- 16 处测点：空间 T01–T14，机房供回水 G01/G02（2026-11-25 由 T15/T16 恢复原表编号）；
- 每月固定 3 次测温，总次数 48；
- 供热 8:00–21:30 / **18℃及以上**、供冷 8:00–22:00 / **28℃及以下**（单边界，2026-11-25 修正），仅营业时段内判定；
- 档位含下界不含上界：≥95% 不扣，90%–95% 扣 2%，85%–90% 扣 5%，80%–85% 扣 10%，<80% 扣 15% 并整改；
- 服务费基准 205,000.00 元；损耗率 6%；发票 9%；
- 所有金额用 `Decimal`，禁止 `float`；
- 本期不采用电子签章，线下签字后扫描件归档（BR-20）；
- 测点版本、测温记录、考核结论、结算单、审计日志只追加不物理删除。

## 开发状态

- [x] 项目骨架与配置
- [x] 核心规则引擎（达标判定/达标率/档位/服务费/电费/大写金额）
- [x] 12 张核心表 ORM 模型
- [x] 本地账号鉴权（admin/party_a 双账号，均为甲方）与 HTTP 审计中间件
- [x] 本地附件存储（SHA256 防替换）
- [x] Excel/CSV 批量导入与模板下载
- [x] 月度考核任务与结算单闭环
- [x] 历史档案与统计报表
- [x] 端到端集成测试（Excel 导入驱动的完整业务闭环）
- [x] Vue 3 前端：登录页 + 工作台 + 测点/测温/考核/结算/报表/附件 6 大业务页面
- [x] 前端由 FastAPI 托管，启动即登录页，登录后按角色办理业务
- [x] 平台监测数据联动：三张隔离表 + 文件导入(xls/xlsx/csv) + 房间测点映射 + 趋势图与参考列
- [x] 全量测试 77 个通过（规则/服务/导入/平台监测/端到端/路由）
