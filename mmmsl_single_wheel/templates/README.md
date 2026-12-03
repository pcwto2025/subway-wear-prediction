# Excel 导入模板

`MMMSL_Single_Wheel_Import_Template.xlsx` 使用 23 个固定字段。只读取 `Import` 表，第 1 行是 machine headers，第 2 行起是一行一只轮的一次测量。主表预留 500 行，初始没有记录。前 21 项必填，`inspector` 与 `notes` 可空。

## 工作表

| 工作表 | 用途 |
| --- | --- |
| Import | 空白导入区；四类枚举带下拉，数值及时间保留为原始文本 |
| Simulation | 固定 SIM fixture 的全列汇总、控制边界和每只轮的区间公式 |
| Parameters | 770、23、24、28 mm 的来源与适用条件，均标为待核实 |
| SIM_Example | 原样保留 `fixtures/simulated_measurements.csv` 的 192 条全模拟记录 |
| Fields | 字段含义、类型与填写规则 |
| START.HERE | 填写、校验和模拟核验步骤 |

`Import` 与 `SIM_Example` 的轮径、轮缘厚度、累计里程和时间均保留原始文本，例如 `798.8000` 和 `2026-11-01T09:00:00+03:00`。不要把缺失测量替换为 0，不要用车辆当前累计里程补历史测量，不要在导入区使用 Excel 公式。枚举下拉与条件格式是录入辅助，完整接纳条件由包内离线导入器执行。

## 模拟结果及边界

固定模拟编组为 12 辆、每辆 4 轴、左右共 96 只轮，两期各 96 条记录。里程从 200000 km 到 210000 km，轮径从 800.0000 mm 到 798.8000 mm，轮缘厚度从 30.5000 mm 到 29.5000 mm。区间轮径磨耗率为 1.2 mm/10000 km，轮缘磨耗率为 1.0 mm/10000 km；第二期最小轮径为 798.8 mm，最小轮缘厚度为 29.5 mm，48 只右轮的平均厚度为 29.5 mm。

工作簿实际测试了 770/23/24/28 mm 附近的比较边界、零里程差、倒退里程、轮径回升、厚度回升、跨 segment、无磨耗、缺失输入以及隔离一条数据后的整列覆盖。最小轮径恰等于 770 mm 或最小轮缘厚度恰等于 23 mm 时，汇总 S1 / S2 和单轮边界统一为 `BLOCKED_AT_LIMIT_REVIEW`；低于硬限值时为 `HARD_LIMIT_FAIL`。`TARGET_MET` 只表示工作簿列明的算术条件满足。9 mm、27 mm 未作为固定切削量，约 16000 km 未作为批准的 S2 周期。工作簿不推导运用放行、镟修切深或更换日期。

## 已执行验证

使用 `@oai/artifact-tool` 创建、重算、导出并重新导入工作簿。共执行 51 个结果断言，包括改变里程、S2 阈值、质量状态和恰好触及硬限值的测量后观察结果更新并恢复原值。缺少上期里程会阻断该轮区间磨耗率，当前完整快照仍可单独核验 S1 / S2 算术条件。六张工作表均已渲染检查，最新边界状态的预览已复核。保存后的字体、标题、行高、枚举验证、公式规则、XML 顺序及错误缓存检查已通过。完整记录见 `excel_validation.json`、`template_structure_validation.json`及 `saved_style_validation.json`。

没有在 Microsoft Excel 桌面程序中打开或执行。Excel 公式使用浮点数，仅作可见逻辑核验；严格十进制边界由 Python `Decimal` 和 PostgreSQL `NUMERIC` 判断。`Simulation` 绑定固定样例的行位置与规模，改变源表顺序或规模后需重建。实际导入只读取 `Import`，不读取模拟公式页。

## 只读检查

在包根目录运行：

```powershell
py -3 templates\validate_template.py
```

此命令仅用 Python 标准库读取 XLSX，核查主表为空、192 行样例与 CSV 原文一致、枚举验证及公式缓存，不会连接任何数据库。

## 重建模板

`build_template.mjs` 是生成器，依赖已提供的 `@oai/artifact-tool` 运行时，不属于 Python 导入器的必要依赖。生成器读取同包的 `fixtures/simulated_measurements.csv`、`fixtures/simulation_manifest.json` 和 `config/control_profile.json`。使用主运行时 Node，并在临时工作目录将 `node_modules` 指向 `$CODEX_PRIMARY_RUNTIME_NODE_MODULES`。可用 `MMMSL_PACKAGE_DIR` 指定包根目录，`MMMSL_EXCEL_OUTPUT_DIR` 指定输出目录。生成器不会修改原始 fixture，也不会连接数据库或远程仓库。

预览 PNG 保留于先前的离线下载包，不加入本代码 PR；使用生成器可重新导出。验证记录中的来源路径已在 PR 中标准化为包内相对路径，原测量内容和验证结果不变。
