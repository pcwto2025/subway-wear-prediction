# 上游源码固定引用
审计基线：`be68ae3a714ed1bbca8197b91f115e6f9303c1fe`。前期只读核查了 72 份源码。本 PR 不复制上游实现，使用以下永久链接保留必要证据。
| 源文件 | Git blob SHA | SHA-256 |
| --- | --- | --- |
| [database/init.sql](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/database/init.sql) | `74ebf6185b641f745cb8cbbe8b73447106386c42` | `3a1057bd47e24c9fead22cb4a1709d58a422246f0a734f181a761303f565670d` |
| [backend/app/models/prediction.py](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/models/prediction.py) | `bce720aa7f1ac62b57b581dba158ed417d6b0d69` | `e245625a8d9307350914b4cd46fd11e569fd7faf9c416b232154d2c20615c3f1` |
| [backend/app/services/prediction_service.py](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/services/prediction_service.py) | `332b8727dda266f6c2def679a350edb28a4f867a` | `187a2a2e8ed89bb7ee5c696076394dccdfa04278a4e61bf59c34e0a4cf2096f1` |
| [backend/app/models/vehicle.py](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/backend/app/models/vehicle.py) | `6ecc95455b37524e276e7b209cd398c02463ce09` | `d23db3fa9afa97f86f13d8cffdf33630a5b5caecbdeb2a9b3ffd386a23f6f881` |
| [docker-compose.yml](https://github.com/pcwto2025/subway-wear-prediction/blob/be68ae3a714ed1bbca8197b91f115e6f9303c1fe/docker-compose.yml) | `3c5e9c0c3b7f38829268149aaab9bd6fc2b65fdf` | `c2166eba12e9c309a921ded1d03c57326eb6653cd49aa8ccc04f1ce6ac5ad702` |

前期 UUID 缺陷复现采用 AST 提取与内存 fake session，未导入原数据库模块。结果见 REPOSITORY_AUDIT.md；本 PR 不重复提交该上游函数或专用复现副本。
