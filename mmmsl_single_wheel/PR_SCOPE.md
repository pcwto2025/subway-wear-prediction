# PR 范围与验证证据

本次提交经用户“提交 PR”授权，在 `mmmsl_single_wheel/` 提供独立单轮模型和模拟验证模块。根 README 仅增加入口。旧应用代码、生产连接配置、旧数据库初始化脚本和既有 Actions workflow 没有改动。

## 提交内容

- Python 标准库实现的 Decimal 计算、CSV/XLSX 导入、实体轮/轮位/生命周期与来源校验。
- PostgreSQL 15 独立 `mmmsl` schema 的 up/down 迁移、回归 SQL 和一次性本地 Docker 沙箱执行器。
- 含空白 Import 页的 Excel 模板、模板生成器、保存后的检查器和51项公式验证记录。
- 96只轮、两期192条完全模拟记录；所有测量为 `SIMULATED`，身份均为 `SIM-` 前缀。
- 63项Python测试、其中36项独立审计测试，以及必要的报告和 SHA-256 校验清单。

不提交 ZIP、预览 PNG、Python 缓存、重复上游源码或可再生成的大型输出。完整测量结果 JSON 和 SQL 导入夹具由 `scripts/run_simulation.py` 生成。

## 复现

```bash
cd mmmsl_single_wheel
python3 scripts/verify_sha256.py
python3 -m unittest discover -s tests -q
python3 scripts/run_simulation.py
```

`run_simulation.py` 不访问数据库或网络。已有验证回执中的 `remote_repository_modified:false` 描述验证进程本身；它不否认此次独立的 GitHub PR 提交。

## Draft 状态的原因

PostgreSQL实际执行仍为 `NOT_RUN`：开发环境没有 Docker/psql。数据库脚本只做静态审查，附有实际隔离回归入口。Microsoft Excel 桌面程序未验证。旧 API/前端未接入；旧 SQL/ORM 漂移没有被本 PR 全面修复。

770/23/24/28 mm 参数保持 `UNVERIFIED`、默认仅供模拟验证。9/27 mm不作为默认刀量，16,000 km不作为固定S2周期。软件测试不构成真实轮对寿命、镟修可行性、维修周期或运用放行结论。
