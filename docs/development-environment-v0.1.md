# 本地开发环境 v0.1

## 前置条件
- Docker Desktop / Docker Engine，含 Docker Compose v2
- Git

## 启动
从仓库根目录执行：

```sh
cp .env.example .env
sh scripts/dev.sh
```

首次启动会构建 API 与 Web 镜像并启动 PostgreSQL。开发环境地址：
- Web：http://localhost:3000
- API 文档：http://localhost:8000/docs
- API 存活检查：http://localhost:8000/health/live
- API 就绪检查：http://localhost:8000/health/ready

## 停止与重置
```sh
sh scripts/stop.sh
sh scripts/reset-db.sh
```

注意：重置脚本会删除本地 PostgreSQL 数据卷。仅可用于本地开发数据。

## 安全边界
- `.env` 不得提交；只提交无秘密的 `.env.example`。
- 禁止使用真实会员资料、真实健康数据或生产数据库快照。
- 示例账号、测试数据必须虚构或脱敏。
- 本地默认数据库密码仅用于本地开发，禁止复用到共享或生产环境。
- 生产密钥必须由部署环境的密钥管理机制注入。

## 当前限制
- 当前仅建立服务骨架和数据库容器，尚未建立业务表、Alembic 迁移和种子数据。
- 当前尚未在 CI 或干净机器上实际运行 Docker 构建与测试；本文件不代表验收已经通过。
- npm 依赖版本已固定，但尚未生成并提交 package-lock.json；下一步应生成锁文件以进一步保证前端依赖可复现。
