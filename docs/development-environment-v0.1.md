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

首次启动会构建 API 与 Web 镜像并启动 PostgreSQL。API 容器启动时会执行 Alembic 的 `upgrade head`，然后启动服务。

开发环境地址：
- Web：http://localhost:3000
- API 文档：http://localhost:8000/docs
- API 存活检查：http://localhost:8000/health/live
- API 就绪检查：http://localhost:8000/health/ready

## 数据库迁移
```sh
sh scripts/db-migrate.sh
sh scripts/db-revision.sh "describe approved schema change"
```

当前迁移链只有一个空基线版本；业务表要等数据架构评审通过后再加入。

## 前端依赖
前端依赖由 `apps/web/package-lock.json` 锁定。Docker 镜像和 CI 使用 `npm ci` 安装锁定依赖。修改 `package.json` 后，应运行 `npm install` 并提交同步更新的 package-lock.json。

## 停止与重置
```sh
sh scripts/stop.sh
sh scripts/reset-db.sh
```

注意：重置脚本会删除本地 PostgreSQL 数据卷。仅可用于本地开发数据。

## 安全边界
- `.env` 不得提交；只提交无秘密的 `.env.example`。
- 禁止使用真实会员资料、真实健康数据或生产数据库快照。
- 种子数据必须明确标记为虚构，并且只允许在本地/测试环境使用。
- 本地默认数据库密码仅用于本地开发，禁止复用到共享或生产环境。
- 生产密钥必须由部署环境的密钥管理机制注入。

## 当前限制
- 已建立迁移工具链，但尚无业务表和业务种子数据；空基线不代表业务数据库已经建模。
- API 冒烟/数据库就绪测试与 GitHub Actions 工作流已加入；CI 使用一次性 PostgreSQL 服务执行迁移和测试。
- Web CI 会执行依赖安装、ESLint 和 Next.js production build；锁文件由同仓库 PR 工作流生成并提交。
- Docker Compose 全栈构建和干净机器端到端启动仍需独立验收。
