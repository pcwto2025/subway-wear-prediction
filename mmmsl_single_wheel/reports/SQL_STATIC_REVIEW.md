# MMMSL SQL 独立静态复核

> 证据时间范围：本报告记录本次 PR 提交前的离线开发与审计。文中的“未修改远程仓库”等表述描述该阶段；本 PR 按用户后续授权提交模型与模拟验证文件。

复核日期：2026-12-04。上游代码基线：`pcwto2025/subway-wear-prediction`，提交 `be68ae3a714ed1bbca8197b91f115e6f9303c1fe`。

## 结论与验证范围

本次仅读取本地交付文件、核对模型契约并检查 SQL 文本。**没有启动或连接 PostgreSQL，没有运行迁移、回滚或数据库回归测试，也没有使用 PostgreSQL 解析器验证语法。** 未连接生产数据库，未修改远程仓库。下文的“已修复”表示修订后的文件通过本次静态复核，不表示数据库执行通过。

在本次检查的范围内，已报告的阻断问题均已在交付文件中修订，未发现仍需阻断封包的已知静态问题。PostgreSQL 15 的实际建表、触发器、排他约束、并发和回滚执行结果仍待具备 Docker / PostgreSQL 条件的独立沙箱验证。该结论只涉及软件模型及模拟夹具，不构成车辆运用、镟修或更换结论。

复核文件包括 `database/migrations/003_mmmsl_single_wheel.up.sql`、对应 `down.sql`、`database/tests/000_bootstrap_legacy.sql`、`database/tests/010_regression.sql`、`scripts/run_postgres_sandbox.py` 及其包装脚本、`compose.sandbox.yml`、`fixtures/import_simulated.sql`、`fixtures/simulation_manifest.json`，并与 `mmmsl_wear/validation.py`、导入器字段定义及模型状态判定核对。

## 已关闭的主要问题

| 问题 | 修订后的实现与复核结果 |
| --- | --- |
| 同轴左右轮可引用不同轮对 | `segments` 新增 GiST 排他约束：同一编组、车辆、轴号且时间范围重叠时，禁止 `wheelset_id <>`。同时保留轮位、实体轮和轮对侧位占用约束。SQL 回归包含左右轮配对不一致的反例。 |
| 同次检查可重复计入同一实体轮 | `measurements` 增加 `UNIQUE (inspection_id, wheel_id)`，与 Python 导入校验口径一致；已编写同轮跨位置仍不得重复计数的反例。 |
| 当前视图可泄漏未来测量 | `v_current_measurements` 对每个当前有效 segment 使用 LATERAL 查询，并先限定 `measured_at <= CURRENT_TIMESTAMP` 再取最新记录。SQL 回归使用动态未来时间；全时历史仍保留原始未来记录。 |
| 已使用的编组和里程周期无法正常关闭 | `protect_used_context` 允许已使用且尚未关闭的父区间仅关闭一次；不得改写其余上下文，引用 segment 必须已关闭且包含于新边界，检查窗口不得越界。已关闭区间不能重新打开。 |
| 开放生命周期可接纳 PRE_REPROFILE | 测量触发器明确拒绝开放 segment 中的 PRE_REPROFILE，并保留“其后不得再有旧 segment 测量”的约束。镟修后必须另建 segment 并重新建立 BASELINE。 |
| 父区间终点的零长度检查在 Python / SQL 中不一致 | Python 对检查窗口采用包含结束时点的父区间校验，与 SQL 一致。普通测量仍不能落在旧 segment 的排他结束时点；只有对应旧段的 PRE_REPROFILE 允许该终点。 |
| 控制参数顺序不够严格 | SQL CHECK 要求 `flange_min_mm < s1_control_mm < s2_right_mean_mm`；未核实参数仍须保持 `simulation_only`，不得解释为工程批准。 |
| 沙箱默认夹具路径错误 | 默认路径已统一为交付的 `fixtures/import_simulated.sql`。 |
| 清理失败仍可能以成功码结束 | 执行器在清理失败时将状态置为 FAILED；成功退出及 PASS 文案仅在清理完成后发生。 |
| 幂等导入未在沙箱流程中重放 | 执行器已安排相同 fixture 连续导入两次，并检查测量数仍为 192。该流程尚未执行。 |

## 轮对一致性及隔离数据屏障

同轴左右轮的实体一致性由数据库约束直接表达：对于相同 `formation_id`、`car_id`、`axle_no`，只要生命周期区间重叠，不能存在不同 `wheelset_id`。这避免两侧测量分别看似有效、合并时却来自不同实体轮对。约束使用 `btree_gist` 提供的等值及不等比较，符合 PostgreSQL 15 文档列出的 GiST 排他约束用法；此处仍需实际数据库运行确认。

`v_interval_rates` 的 LAG 输入包含全部测量，按 `segment_id` 分区并按 `measured_at, record_id` 排序，没有在 LAG 之前过滤 `QUARANTINED`。随后依次检查当前和前一条的质量状态、上下文、时点、里程增量、生命周期阶段及负磨耗。隔离点因此构成屏障：其后一条有效测量的前点仍是被隔离的记录，该区间不能计算磨耗率；不能跳过隔离点连接更早的有效点。最新记录视图也保留隔离记录，防止退回旧的合格测量后把当前状态误判为完整。

## 字段和夹具一致性

使用只读 Python 文本检查，将 SQL 建表列顺序与导出器字段定义核对；以下九张业务表一致。`measurements` 的 23 列与 CSV / Excel machine headers 一致。模拟 fixture 共包含 450 条 INSERT 语句，其中测量记录 192 条。

| 表 | 列数 | 模拟夹具记录数 |
| --- | ---: | ---: |
| formations | 8 | 1 |
| cars | 5 | 12 |
| wheelsets | 3 | 48 |
| wheels | 3 | 96 |
| odometer_epochs | 6 | 1 |
| segments | 17 | 96 |
| batches | 4 | 2 |
| inspections | 8 | 2 |
| measurements | 23 | 192 |

数值列使用未固定小数位的 NUMERIC，并有有限值及正值 / 非负值约束。轮径或厚度低于控制限值的测量仍可作为真实观测保存，由判定层报告硬限值问题；不通过数据库约束删除这类关键证据。里程是每次测量时的累计里程，不能从车辆当前里程回填。SQL 不把通用 `wear_value` 自动解释为轮径或轮缘厚度。

测量记录的复合外键绑定实体轮、轮对、编组、车辆、轴号、左右侧、里程周期、轮廓及数据种类。UPDATE、DELETE 和 TRUNCATE 的测量修改均被阻止，避免已有计算被静默重解释。全部模拟身份及测量均使用 SIM 前缀，不冒充实际列车。

## 迁移、重放与回滚语义

上行迁移采用事务，并在新建对象前要求数据库名为 `mmmsl_test`、会话设置 `mmmsl.sandbox=on`、PostgreSQL 版本不低于 15。若 `mmmsl` 已存在，重复迁移会在变更前明确拒绝；这是安全的重复执行拒绝，并非成功返回的空操作。新增对象位于独立 `mmmsl` schema，未重写旧 `public.wear_records`。

模拟数据导入采用主键冲突跳过插入后逐字段比对：相同标识和完全相同的负载可重放；同标识但负载不一致会报错并使事务失败。因此，不能把任意主键冲突都解释为成功。导出器对文本引号转义，声明标准字符串语义，并显式处理时间类型。

下行迁移仅允许无业务数据的模型回滚。在逐表检查前锁定十张业务表，防止检查之后插入数据；发现任何业务记录即拒绝。依赖顺序从视图、测量和关系表到函数和 schema，未使用 CASCADE，也未删除可能被共享的 `btree_gist` 扩展。实际带数据的模拟运行不能直接用该脚本清空；交付沙箱流程销毁其独立临时容器和 tmpfs 数据。

## 沙箱执行及剩余验证边界

执行器使用独立 Docker Compose 项目，仅接受本地 Docker endpoint；容器不发布网络端口、不挂载宿主业务目录，数据库数据位于 tmpfs，采用内部网络和容器内 Unix socket。执行器不会读取生产连接串，也不接受指向任意现存数据库的 DSN。回归文件已包含基础计算、零 / 倒退里程、负磨耗、隔离点屏障、未来记录、生命周期边界、实体身份、编组完整性和控制参数反例，但本次均未执行。

`000_bootstrap_legacy.sql` 是最小化的模拟旧表契约，用于核查新增迁移不破坏这些模拟旧表；它没有重建所有实际部署对象、权限、扩展或历史数据。因此，不能将沙箱脚本存在或静态复核通过称为生产环境兼容性证明。DDL 执行、触发器运行时行为、排他约束并发行为、事务错误路径和回滚能力仍须由独立沙箱记录实际结果。

## PostgreSQL 15 语法核对来源

- [btree_gist：可用类型、不等比较及排他约束示例](https://www.postgresql.org/docs/15/btree-gist.html)
- [CREATE TABLE：复合外键、CHECK 与 EXCLUDE 语法](https://www.postgresql.org/docs/15/sql-createtable.html)
- [CREATE INDEX：GiST 与操作符类](https://www.postgresql.org/docs/15/sql-createindex.html)

以上来源用于人工语义和语法核对，不替代 PostgreSQL 实际解析及执行。
