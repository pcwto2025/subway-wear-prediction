# MMMSL 单轮磨耗数据模型与隔离验证包 v1.0

交付日期：2026-12-04（Asia/Riyadh）。基线仓库：`pcwto2025/subway-wear-prediction`，固定提交 `be68ae3a714ed1bbca8197b91f115e6f9303c1fe`。

**本包已实现单轮数据模型、增量迁移、Excel/CSV 文件导入校验、磨耗率与策略算术验证。所有示例都是模拟数据。前期离线验证没有连接生产数据库、写入远程仓库或启动旧应用。本次 PR 将已验证内容作为独立模块提交审查。**

PostgreSQL 迁移文件已做静态审查，并附隔离执行器与回归 SQL；交付环境没有 PostgreSQL/Docker，因此未实际执行数据库迁移。不能把 Python/Excel 通过等同于 PostgreSQL 通过。完整结果见 `reports/verification_summary.json`、`docs/IMPLEMENTATION_REPORT.md`。

## 1. 先运行离线验证

需要 Python 3.10 或以上；使用标准库，无需 pip 安装。进入仓库的 `mmmsl_single_wheel/` 目录运行。例如仓库位于 `G:\subway-wear-prediction`，模块目录为 `G:\subway-wear-prediction\mmmsl_single_wheel`。目录只是示例。

```powershell
Set-Location 'G:\subway-wear-prediction\mmmsl_single_wheel'
py -3 .\scripts\verify_sha256.py
py -3 .\scripts\run_simulation.py
```

也可运行 `scripts/run_demo.ps1`。Linux/macOS 使用 `python3 scripts/run_simulation.py`。模拟脚本只读取本包的 CSV、JSON、XLSX，并在 `reports/` 及 `fixtures/import_simulated.sql` 写出可重现结果。它不调用数据库或网络。

校验文件：

```powershell
py -3 -m mmmsl_wear.cli validate --input .\fixtures\simulated_measurements.csv --manifest .\fixtures\simulation_manifest.json --kind SIMULATED
py -3 -m mmmsl_wear.cli validate --input .\templates\MMMSL_Single_Wheel_Import_Template.xlsx --sheet SIM_Example --manifest .\fixtures\simulation_manifest.json --kind SIMULATED
```

计算选定测量批次；16,000 km 是此次显式输入的模拟观察里程，**不是 S2 保养周期**：

```powershell
py -3 -m mmmsl_wear.cli analyze --input .\fixtures\simulated_measurements.csv --manifest .\fixtures\simulation_manifest.json --kind SIMULATED --inspection SIM-I002 --horizon-km 16000 --output .\reports\my_simulation.json
```

不传 `--horizon-km` 就不生成向前外推。命令行没有 DSN、数据库 URL 或生产连接参数。

## 2. Excel 模板如何使用

文件：`templates/MMMSL_Single_Wheel_Import_Template.xlsx`。

| 工作表 | 用途 |
| --- | --- |
| `Import` | 真正的导入表；第1行固定23个机器字段，第2行开始。初始没有记录，预设500行格式；解析器支持最多100,000行。 |
| `SIM_Example` | 192条完整模拟记录；默认不会自动导入这个表，必须显式指定。 |
| `Simulation` | 固定96只模拟单轮的公式说明和边界展示；不作为任意实测数据分析入口。 |
| `Parameters` | 770/23/24/28 的比较含义、来源状态与待核实条件。 |
| `Fields` | 23个导入字段中文解释。 |
| `START.HERE` | 导入步骤、前提及未验证项。 |

导入行的基本身份为：**编组版本 → 列车 → 实体车厢 → 轴位 → 固定参考方向的 L/R → 轮对实物 → 单轮实物 → 磨耗区段 → 测量时点**。车号、轮号和轴位必须来自审核过的台账，不使用旧前端自动生成的车号替代现场身份。

`measured_at` 必须是带时区的 ISO 8601 文本，如 `2026-11-01T09:00:00+03:00`。`cumulative_mileage_km` 是当时累计里程，不能取车辆当前总里程回填。`diameter_mm` 与 `flange_thickness_mm` 独立填写。L/R 按固定车体参考方向定义，不能随行驶方向交换。

模板把导入数值保存为文本，避免输入精度被 Excel 改写；不要改成公式。解析器拒绝公式和只有缓存值的计算单元格，避免导入过期结果。Excel `VALUE` 公式使用浮点数，仅展示逻辑。最终长小数阈值判定由 Python `Decimal` 与 PostgreSQL `NUMERIC` 承担。

任何记录都必须能在台账 JSON 中找到对应的 formation、car、wheelset、wheel、segment、odometer epoch、inspection 和 batch。本包不从一行数据自动编造这些资产与事件。

## 3. 新增数据库模型

迁移写入独立 schema `mmmsl`，保留 `public` 旧表。不是向通用 `wear_value` 塞入另一种含义。

| 新表 | 职责 |
| --- | --- |
| `formations`、`cars` | 编组有效期、列车与实体车厢位置、轴数、侧别参考方向和整列覆盖基准。 |
| `wheelsets`、`wheels` | 轮对与单轮的实物身份，不与位置号混淆。 |
| `odometer_epochs` | 累计里程基准的有效区段，隔离里程计重置。 |
| `segments` | 单轮安装位置及同廓形磨耗区段；镟修、换轮、转装、廓形改变、里程基准变化时新建。 |
| `batches`、`inspections` | 来源文件批次与一组同台账、同里程基准的测量快照。 |
| `measurements` | 不可覆盖的单轮事实记录；原始数值、历史里程、来源、质量和模拟/实测标志。 |
| `control_profiles` | 控制参数及批准状态；未植入任何默认9/27 mm切削量或16,000 km周期。 |
| `migration_history` | 迁移版本与固定仓库基线。 |

主要约束：时间必须有时区；数值有限；里程不小于零；几何值大于零；同一实物轮或轮位的有效区段不重叠；同轴左右轮不能引用不同轮对；测量上下文必须匹配区段与检验批次；同段同一时刻和同次检验同一轮位不重复。小于770/23的有效实测数值**仍允许保存**，不能用数据库 CHECK 把危险实测拒之门外。

`NUMERIC` 不限制小数位，避免插入时把769.9999舍入成770。Python 输入保留最多40个数字/20位小数，算术隔离使用80位上下文；不依赖调用方的浮点或 Decimal 精度设置。

`v_interval_rates` 对同段全部记录先计算 LAG，再检查质量；不跳过隔离记录去连接前后两个好点。`v_current_measurements` 保留最新隔离点，新区段尚无测量时显示空值，不回落旧段的好值。

## 4. 参数与计算边界

```text
轮径磨耗率 = (前次轮径 − 本次轮径) / (本次累计里程 − 前次累计里程) × 10000
轮缘磨耗率 = (前次厚度 − 本次厚度) / (本次累计里程 − 前次累计里程) × 10000
```

单位均为 **mm/10,000 km**。轮径率描述直径减量，不是径向切削量；若需要径向含义，必须另行明确定义，不能把两者直接比较。

只比较同一实物轮、同一安装位置、同一磨耗区段、同廓形、同里程基准和同数据类别的连续有效点。零/负里程差、时间不递增、尺寸回升、隔离点和事件跨段均不生成可用磨耗率。零磨耗率可以显示0，但不能推出无限寿命。

| 参数 | 目前实现的含义 | 仍需现场文件确认 |
| --- | --- | --- |
| 770 mm | `<770` 低于给定轮径限值；`=770` 为边界、余量0。 | 适用车型、车轮类型、测量方法、公差与受控版本。 |
| 23 mm | `<23` 低于给定轮缘限值；`=23` 为边界、余量0。 | 限值与报废/镟修/停运处置的受控依据。 |
| S1 24 mm | 单轮厚度控制目标；`=24` 标记到达控制线，`<24` 低于控制目标。 | 预警、镟修触发和验收所对应的阶段。 |
| S2 右轮平均 >28 mm | 基于同一完整编组快照的右侧单轮算术平均，严格大于；全部单轮底线同时适用。 | 28 是镟前触发、镟后验收还是运行维持条件；适用范围与批准方案。 |
| 9/27 mm | 没有默认策略切削量；只接受显式的模拟直径减量。 | 径向/直径定义、刀量、廓形恢复模型与镟后实测。 |
| 16,000 km | 仅显式模拟观察里程，无固定周期。 | 经实测校准的适用周期及前提。 |
| 70 mm | 未启用。 | 差值比较的对象、编组/转向架/轮对层级、测量基准及适用文件。 |

默认控制文件均标记 `UNVERIFIED`、`simulation_only=true`。`OBSERVED` 数据可以做字段与台账校验，但默认文件不能用于它的策略或预测分析；分析入口会拒绝。即便另行提供经审核参数，软件输出也不构成运营放行。

## 5. 镟修、换轮与修正

镟修结束时保留原单轮实物 ID、关闭旧 `segment`，建立新段，首条记录为 `BASELINE`。旧段区间按 `[start_at,end_at)` 占位；仅旧段 `PRE_REPROFILE` 允许恰好位于结束时刻，新段同一时刻的 `BASELINE` 必须属于另一检验批次。镟修前后的轮径突降和轮缘恢复不属于运行磨耗。

换轮使用新的 `wheel_id`，不能继续沿用旧轮寿命；重新安装、换位、换廓形、里程计重置也必须切段。是否确有事件，由 `source_ref` 指向的受控记录确认，程序不从尺寸变化猜事件。

本版事实表拒绝 UPDATE/DELETE/TRUNCATE。录入前发现质量问题应标为 `QUARANTINED` 或保留在待核资料中。已落库记录的事后更正需要受审的 supersession/复核流程，本版未实现该工作流；不得靠删除历史记录来恢复预测。

## 6. 迁移执行与回滚

本轮脚本特意限定 `current_database()='mmmsl_test'` 且 `mmmsl.sandbox=on`。它是供审核和隔离验证的迁移包；不是对现有部署直接执行的生产变更命令。

如在装有本地 Docker 的测试电脑继续验证：

```powershell
py -3 .\scripts\run_postgres_sandbox.py
```

执行器创建随机项目名的全新 PostgreSQL 15 容器；数据位于 tmpfs；不映射端口，不挂载业务数据卷，网络为 internal，PostgreSQL 关闭 TCP 监听，仅容器内 Unix socket；不读取 `.env` 或 `DATABASE_URL`；拒绝远程 Docker context。需要本地已有镜像，或允许 Docker 取得公开 `postgres:15-alpine` 镜像。该公开镜像 tag 未固定digest，执行回执记录实际server版本；正式发布应固定镜像版本/digest并复核。

顺序为：创建最小模拟 legacy 表 → up → 空库 down → up → 重复迁移拒绝 → 未启用沙箱拒绝 → 导入同一模拟fixture → SQL回归 → 有业务数据的down拒绝 → 销毁本次容器和临时数据。不会运行原 `init.sql` 的数据库切换、示例用户、随机磨耗记录或GRANT，也不会执行存在结构漂移的旧002迁移。

重复 up 采用明确拒绝；事务回滚保证不做第二次变更。重复导入同一 record ID+同一内容允许去重，内容不同则整批拒绝。down 只允许空业务表，不使用 `CASCADE`，不卸载共享 `btree_gist` 扩展。

## 7. 与现有仓库如何衔接

`docs/REPOSITORY_AUDIT.md` 已列出旧SQL、ORM、预测服务和前端的实际差异。本 PR 将独立 `mmmsl_wear` 模块、数据库迁移、导入模板和测试放入仓库的 `mmmsl_single_wheel/` 目录供审查。前期报告中的远程写入字段描述的是对应离线验证运行，不是本次 PR 的提交状态。

本轮未重接旧 `/api/v1/predictions/*`、`wheelset-statistics` 路由或前端。不要把新轮径结果写回旧 `current_wear` 字段来伪装兼容。旧 `vehicles.id` 到新列车/编组的映射须逐项审核；旧轮对统计没有左右轮原始含义时保持未映射，不能复制为两只轮。旧 `wear_value` 不自动转换成任一几何量。

## 8. 审计与追溯

- `reports/python_tests.log`、`verification_summary.json`：实际离线测试记录。
- `reports/simulation_results.json`：96只轮逐轮结果、输入记录ID、公式单位和模拟标志。
- `reports/reprofile_scenarios.json`：明确直径减量的模拟切削边界案例。
- `templates/excel_validation.json`、`template_structure_validation.json`：公式、重算及保存后的检查记录；未验证桌面Excel执行。
- `docs/CONTROL_REVIEW.md`、`reports/INDEPENDENT_REVIEW.md`：工程控制与独立复核。
- `reports/SQL_STATIC_REVIEW.md`：数据库脚本静态复核；不是PG执行证据。
- `SHA256SUMS.txt`：交付时文件校验；重跑报告、修改模板后部分hash会合理改变。

`batches.file_sha256` 表示台账中声明的原始来源文件hash；`import_receipt.sha256` 才是本次实际读取文件的hash。模板中的样例与CSV逐字段一致，但XLSX和CSV文件字节不同；程序没有声称这两个文件hash相等，也没有自动验证声明来源hash与任意后续输入文件一致。

所有工程结论仍需现场测量、校准有效性、受控限值、镟修/廓形记录、实际编组与运用计划支持。本包验证软件数据和算术行为，未建立MMMSL实际磨耗预测精度或更换日期。

## PR 文件范围

源码、XLSX 模板、模拟 CSV/台账及精简验证证据随本 PR 提交。预览图片、ZIP、重复上游源码和可重建的大型输出不提交；上游证据使用 `docs/SOURCE_REFERENCES.md` 中的固定提交链接与 SHA。`python scripts/run_simulation.py` 会生成 `fixtures/import_simulated.sql` 与完整 `reports/simulation_results.json`；运行 PostgreSQL 沙箱前应先生成这些文件。完整变更范围见 `PR_SCOPE.md`。

## 按里程回测单轮预测

在本目录运行四期单轮合成算例，或将输入替换为符合模板的 CSV/XLSX 和对应的 manifest。

```bash
python -m mmmsl_wear backtest --kind SIMULATED --input fixtures/backtest_example.csv --manifest fixtures/backtest_manifest.json
```

每个车轮在同一安装、廓形与里程计区段内按测量时间排序。每次用连续两期估计尺寸损失率，以第三期实际增加的公里数为预测距离，再用第三期实测尺寸检验。逐期向前移动，直到该段结束。每个可评分窗口同时计算最近区间外推与沿用上期尺寸两种方法的绝对误差。两种方法使用相同窗口，分别汇总轮径和轮缘厚度的平均绝对误差（mm）。窗口等权，检查次数较多的轮位贡献更大。此验证以给定里程为条件，无法验证下次检查日期或日历寿命。

少于三期的区段单列。隔离、无有效训练速率和超配置距离的窗口保留原因。无可评分窗口时误差为空。四期算例的两次外推轮径误差分别为 0.1 和 0.2 mm；轮缘厚度误差分别为 0.1 和 0.1 mm。复核真实泛化效果时应按列车、左右轮、镟后阶段和预测距离检查样本覆盖与误差。

### 方法来源

城市轨道研究分别跟踪轮径、轮缘厚度以及镟修材料去除量。其结果支持按干预事件分段和按里程计量。本项目未移植研究线路的磨耗参数或维修限值。[Licciardello 等，城市铁路车轮磨耗率研究](https://www.witpress.com/Secure/elibrary/papers/UT17/UT17048FU1.pdf) · [广州地铁轮对镟修策略研究](https://www.sciencedirect.com/science/article/pii/S0377221714008546)

时序回测使用早期观测形成预测，并与后续观测比较。以沿用末次观测作为基线可检验线性外推的增益。[Hyndman 与 Athanasopoulos，Forecasting: Principles and Practice，第 5 章](https://otexts.com/fpp3/toolbox.html)
