# MMMSL 仓库基线审计

> 证据时间范围：本报告记录本次 PR 提交前的离线开发与审计。文中的“未修改远程仓库”等表述描述该阶段；本 PR 按用户后续授权提交模型与模拟验证文件。

审计日期：2026-12-04（Asia/Riyadh）。方法：GitHub 连接器只读获取、代码静态核查、隔离的函数复现；未连接数据库，未启动上游应用，未写入远程仓库。

## 1. 固定基线与快照

- 仓库：`pcwto2025/subway-wear-prediction`
- 分支：`main`
- 提交：`be68ae3a714ed1bbca8197b91f115e6f9303c1fe`
- 提交时间：2025-12-11T21:00:06Z
- 审计期间只读核查72个源文件，全部逐字节匹配 GitHub Git blob SHA；完整临时工作副本不随交付重复打包。
- 交付证据：`docs/SOURCE_REFERENCES.md`，只保留本次审计必要源文件及对应原始Git blob SHA、SHA-256和永久链接。初始化SQL、Docker文件仅提供不含凭据种子的逐字节原始片段；完整原文可通过固定提交链接查看。
- 已获取全部 `backend/app`、`frontend/src` 应用源码，两个数据库脚本、核心依赖和部署文档。未获取 CI 工作流、前端 lockfile、示例环境文件等不影响此次模型审计的文件。
- 树中未出现仓库级 `AGENTS.md`。

[固定提交](https://github.com/pcwto2025/subway-wear-prediction/commit/be68ae3a714ed1bbca8197b91f115e6f9303c1fe)

## 2. 数据库与当前结构

Docker 使用 PostgreSQL 15（`postgres:15-alpine`）；README 的最低要求是 PostgreSQL 14+。本轮新增迁移应以 PostgreSQL 15 为验证目标。

| 已有对象 | 实际结构 | 对单轮预测的影响 |
| --- | --- | --- |
| `vehicles`（init.sql） | UUID 主键；`vehicle_number`、`line`、当前 `total_mileage NUMERIC(12,2)` | 当前总里程不能充当历史测量时里程 |
| `components` | UUID；`vehicle_id`；`component_type` 枚举 | 示例中 `wheel` 是轮对 Front/Rear Wheelset，不是可确认的左/右单轮 |
| `wear_records` | UUID；组件 UUID；时间；`wear_value NUMERIC(10,4) NOT NULL`；环境字段 | 缺独立轮径、轮缘厚度、测量累计里程、左右轮与轮实物身份 |
| `predictions`（init.sql） | 组件 UUID；剩余天数；JSON 输入与结果 | 不是后端 ORM 使用的 `wear_predictions` |
| `wheelset_statistics`（ORM） | `vehicle_id`、`wheelset_position`、`current_diameter`、`flange_thickness`、`mileage_at_measurement`、检查日期、镟修日期等 | 已有部分几何与里程字段；但没有标准化单轮身份、左右轮、生命周期与不可覆盖测量历史 |
| `wear_trend_data`（ORM） | 车辆 UUID、部件类型、日期、通用 wear_value、mileage | 未区分位置或单轮；不可直接用来推导指定单轮磨耗率 |
| `wear_predictions`（ORM） | 车辆 UUID、字符串位置、Float 磨耗与磨耗率、剩余寿命、随机置信度来源 | 现有预测结果不能作为本轮工程依据 |

因此，“当前初始化表缺字段”属实；“整个仓库完全没有轮径/轮缘/测量里程字段”不属实。必须同时记录这一区别。

来源：[初始化表](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/database/init.sql#L34-L81)、[轮对 ORM](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/models/prediction.py#L61-L81)、[Docker](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/docker-compose.yml#L3-L17)。

## 3. 关键缺陷与影响

### P0：现有预测公式不能用于 MMMSL 工程判断

1. **合法 UUID 输入路径报错。** `vehicle` 只在 UUID 解析失败后的车辆代码分支赋值；第132行始终读取该变量。以合法 UUID 调用会在磨耗计算前触发 `UnboundLocalError`。
2. **使用固定 840 mm 最小轮径。** 与本任务采用的项目控制值 770 mm 不同，且源码没有适用车型、文件版本与批准依据。
3. **磨耗率单位不一致。** 模型和 schema 注释为 mm/10,000 km，但剩余里程用 `remaining_wear / wear_rate * 1000`；若沿用注释单位，应乘10,000。预测维度又直接混用 horizon days 与里程磨耗率，未提供 km/day 转换。
4. **磨耗率不是历史拟合。** 历史 `trend_data` 查询后未使用；算法使用固定基值0.05、0.15、0.25及当前里程系数。
5. **随机置信度。** `0.85 + uniform(-0.05, 0.1)` 没有统计估计依据，不能展示为已验证预测置信度。
6. **整车只选最新一条轮对统计。** 未逐轮计算、未使用最小单轮，无法捕获单轮提前超限。
7. **超限被转成至少1天寿命。** `max(1, remaining_life_days)` 掩盖已达/超过限值状态；默认3.5也可能被按轮径解释。
8. **新附带字段被 schema 丢弃。** 服务构造 `WearPredictionCreate` 时传入镟修日期、当前里程和下次镟修里程，但该 schema 未声明这些字段；默认 Pydantic 行为下这些额外值不会进入持久化参数。

来源：[预测服务](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/services/prediction_service.py#L102-L215)、[预测 schema](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/schemas/prediction.py#L10-L25)。

### P1：初始化与 ORM 存在结构漂移

- SQL 列名为 `vehicle_number / line / commission_date`，ORM 为 `vehicle_code / line_number / commissioning_date`，且 ORM 另有 current_wear_values 等列。
- 初始化脚本未创建后端预测 ORM 表。
- `Base.metadata.create_all` 不是对已有表的列结构迁移，不能修复同名车辆表列差异；主应用 lifespan 也没有调用这个初始化函数。
- 已有 `002_overhaul_management.sql` 的视图和函数引用 `vehicles.vehicle_type`，但初始化车辆表与当前 Vehicle ORM 均没有该列。不能宣称所有旧迁移串行执行已经可用。
- 独立新增模型可以只通过经审核的 UUID 映射引用旧 `vehicles.id`，避免自动重命名旧列或改造未被本轮覆盖的前端。

来源：[车辆 ORM](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/models/vehicle.py#L11-L27)、[数据库管理](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/core/database.py#L66-L75)、[002 迁移](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/database/migrations/002_overhaul_management.sql#L293-L320)、[应用 lifespan](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/main.py#L24-L35)。

### P1：轮对统计是可覆盖快照，不是测量历史

- 创建服务按车辆+轮对位置检查重复，已有位置不能新增另一日期测量；更新服务直接覆盖字段。
- 这种重复约束只有服务层检查，数据库未设置相应 unique 约束，存在并发重复风险。
- Float 几何字段没有非负/有限值、有效量纲、测量质量、审计来源和检验设备等约束。
- 不应从旧 `wheelset_statistics` 合成左右轮两条记录；旧记录究竟是左轮、右轮、平均值或最小值没有证据。
- 历史通用 `wear_value` 样本由随机35–45生成，不能转换为实际轮径、轮缘厚度或现场观测。

来源：[轮对统计服务](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/services/wheelset_statistics_service.py#L64-L104)、[旧示例数据](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/database/init.sql#L247-L261)。

### P2：前端编组与导入能力需单独对接

- TypeScript 车辆结构用 trainNumber、formation、carriages，与现有 Vehicle ORM/API并不一一对应。
- 自动编组注释和排列为 `MC1+M+MP+T+T+MP+MP+T+T+MP+M+MC2`，不能作为本任务 MMMSL 编组事实。
- 车厢编号生成器输出 SL+列车号+位置号；不得以此自动替代用户已确认的实体车号。
- 代码扫描未发现实际 Excel/CSV 上传导入路由或解析器；仅配置允许的扩展名和界面翻译。
- `Prediction.vue` 为48字节占位组件。不能把此次数据库/离线验证交付表述为已经上线网页预测功能。
- 扫描已取全部后端/前端应用源代码未发现 S1/S2 或 770 mm 规则实现。

来源：[前端车辆结构](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/frontend/src/types/vehicle.ts)、[上传配置](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/config.py#L50-L53)、[预测页面](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/frontend/src/views/Prediction.vue)。

## 4. 需保留和需新建的接口边界

目前主应用注册了：

| 接口 | 当前用途 | 本轮建议 |
| --- | --- | --- |
| POST `/api/v1/predictions/single` | 按车辆触发旧预测 | 保留旧接口名，禁止默默将新模型结果塞回不兼容字段；后续显式版本迁移 |
| POST `/api/v1/predictions/batch` | 逐车调用；失败被跳过 | 新实现应逐项给出失败原因，防止批量结果缺轮不明 |
| GET `/api/v1/predictions/trends` | 车辆+组件类型趋势 | 新模型应允许 train/car/axle/side/physical wheel/segment 筛选 |
| GET/POST/PUT/DELETE `/api/v1/wheelset-statistics` | 轮对快照 CRUD | 不将其当新测量事实表；可后续用审核映射生成只读兼容视图 |

新增 migration 应具有独立名称/namespace，保护旧表数据。新事实至少包含可追溯 wheel identity、安装/位置、测量时间、历史累计里程、独立轮径和轮缘厚度、同轮同段参考、模拟/实际标志、来源与质量状态。镟修、换轮、移车和里程表变化必须切段。缺少必填依据的旧数据应保持“待映射/不可预测”，不能补零、用当前里程回填历史，或把通用wear_value自动赋予mm量纲。

来源：[主应用路由](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/main.py#L98-L127)、[预测路由](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/api/v1/predictions.py)、[统计路由](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/api/v1/wheelset_statistics.py)。

## 5. 实际完成的验证与未验证项

已完成：

1. 72份源码 Git blob SHA 和 SHA-256 核验。
2. 全部应用源码关键词与字段扫描；未发现现成S1/S2实现或Excel导入处理。
3. 从 AST 提取上游 `calculate_prediction` 函数，使用纯内存假 session/查询对象执行合法 UUID 路径，实际得到：
   `UnboundLocalError: cannot access local variable 'vehicle' where it is not associated with a value`。
   复现未导入原数据库模块，没有连接数据库。

本审计未验证：

- 未运行完整原应用、Docker服务或任何真实数据库。
- 未确认用户现有部署实际 schema 是否已被人工补齐。
- 未检查现场测量真实性、量具校准、正式限度文件、镟修轮廓图、维修批准和整列编组实物清单。
- 此文件仅描述基线代码状态；新增模型、Excel及测试的执行结果以主交付的验证报告为准。

