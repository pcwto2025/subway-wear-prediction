# FastAPI Backend for Subway Wear Prediction System

## 快速开始

### 环境要求
- Python 3.9+
- PostgreSQL 14+ (生产环境)
- SQLite 3.24+ (开发环境)
- Node.js (用于iFlow CLI)

### 安装步骤

1. 创建虚拟环境
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或
venv\Scripts\activate  # Windows
```

2. 安装依赖
```bash
pip install -r requirements.txt
```

3. 配置环境变量
```bash
cp .env.example .env
# 编辑.env文件，设置数据库连接等配置
```

4. 初始化数据库
```bash
alembic upgrade head
```

5. 运行应用

**开发模式:**
```bash
# 使用SQLite作为开发数据库
DATABASE_URL=sqlite:///./subway_wear.db uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**生产模式:**
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 数据库配置

本项目支持多种数据库系统：

- **开发环境**: 使用SQLite数据库 (推荐)，配置如下：
  ```
  DATABASE_URL=sqlite+aiosqlite:///./subway_wear.db
  ```
  
- **生产环境**: 使用PostgreSQL数据库，配置如下：
  ```
  DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/subway_wear_db
  ```

## API文档

启动应用后访问:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## 项目结构

详见 [ARCHITECTURE.md](../ARCHITECTURE.md)

## 测试

```bash
pytest tests/ -v
```

## Docker部署

```bash
docker-compose up -d
```

## 开发规范

- 遵循PEP 8代码规范
- 使用Type Hints
- 编写单元测试
- 提交前运行linter和formatter

```bash
black app/
flake8 app/
mypy app/
```

## 依赖管理

项目依赖已升级至最新兼容版本，包括：
- FastAPI 0.118.0
- SQLAlchemy 2.0.36
- Pydantic 2.11.10
- Uvicorn 0.37.0
- aiosqlite 0.21.0 (用于SQLite支持)
- 其他相关依赖

## 故障排除

### 常见问题

1. **SQLite数据库错误**: 确保使用 `sqlite+aiosqlite` 作为数据库URL前缀
2. **依赖包错误**: 运行 `pip install -r requirements.txt` 重新安装依赖
3. **API响应错误**: 检查Pydantic模型类型注解是否正确
4. **异步数据库连接错误**: 确保使用了正确的异步驱动 (如asyncpg用于PostgreSQL, aiosqlite用于SQLite)

### 修复历史

- 修复了SQLite异步驱动兼容性问题
- 修复了API响应类型验证错误
- 更新了数据库引擎初始化逻辑以支持多种数据库类型
### 旧版预测接口的情景参数

`POST /api/v1/predictions/single` 接受车号或 UUID。可选参数 `daily_mileage_km` 表示情景日均公里数，默认 50；`prediction_horizon_days` 默认 180。返回值标记为 `LEGACY_SIMULATION_ONLY`。轮径来自该车最新一条轮对统计，840 mm 为旧版演示阈值；制动片、受电弓尺寸及各部件速率仍使用演示参数。字段 `overall_confidence` 和 `confidence_score` 在本版新记录中为空。历史记录保留原值。已有 PostgreSQL ORM 预测表先应用 `database/migrations/004_legacy_prediction_confidence.sql`，该脚本只放宽两列的非空约束。

剩余公里数 = max(当前尺寸 − 演示下限, 0) × 10000 / 磨耗率。剩余天数按情景日均公里数折算并向下取整。批量接口的 `total` 仍为成功数，`requested` 为请求数，`failed` 和 `failures` 给出失败数、对应车号与原因。风险汇总只覆盖成功项。每辆车的预测明细与汇总在同一事务中提交。

在 backend 目录安装项目依赖后运行接口测试。测试通过主应用路由访问独立的内存 SQLite，验证库表使用 ORM 定义创建。

```sh
DATABASE_URL=sqlite+aiosqlite:///:memory: python -m unittest discover -s tests
```

### 旧版 PostgreSQL 车辆表升级

`database/migrations/005_legacy_vehicle_api.sql` 适用于仍使用原始 `vehicle_number`、`line`、`commission_date` 和 `public.vehicle_status` 枚举的数据库。它在一个事务中补齐 API 别名并回填，保留已有视图与枚举。已使用新版初始化脚本的数据库无需执行。迁移需要该表和枚举的所有者权限，并短时获取表级排他锁。回填时间随数据量变化。

在原库副本上以 `psql -X -v ON_ERROR_STOP=1 -f database/migrations/005_legacy_vehicle_api.sql` 执行；再从 backend 目录执行 `python -m app.bootstrap` 创建缺少的 ORM 表。已有旧版预测表时另行执行迁移 004，允许新预测使用空置信度。005 不执行单轮沙箱迁移 003。

回归程序 `database/tests/legacy_vehicle_upgrade.py` 需要 asyncpg 和已加载原始模拟样例的专用数据库 `mmmsl_upgrade_test`。设置 `TEST_DATABASE_URL` 指向该测试库后运行。测试会实际应用迁移并写入模拟记录；应为每次测试准备新的数据库。升级结果保留历史字段中的空值，车辆登记仍使用原来的必填字段校验。

已部署 R3 或旧版 005 的数据库，使用迁移 006 更新车辆别名冲突检查；006 可重复执行。新版初始化和新版 005 已包含同样的检查。车号、线路、投运日期的新旧字段可以单独写入；同时提交相互矛盾的值时拒绝整条写入。SQL INSERT 中省略的列与显式 NULL 在行触发器内相同，单侧非空按单侧写入处理。可在测试库用 psql 的 ON_ERROR_STOP 模式执行 database/tests/vehicle_alias_conflicts.sql 核验；该脚本结束时回滚测试写入。
