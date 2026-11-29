# 邮袋落箱冲击码本

栖汀校园邮务夜间分拨点的纯后端工作流。倾倒邮袋后记录包裹软着陆、擦碰和二次碰撞的衰减特征，夜班需要在小内存分拣机上形成稳定的码本。向抽检台交接微簇中心、已有模式解释和待复查的弱支撑签名。

## 本机启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18266/healthz
curl --fail http://127.0.0.1:18266/api/workflow
```

直接访问 API 使用端口 19266，通过网关使用 18266，PostgreSQL 映射至 17766。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `mailbag-drop-N23.csv` 的合成观测、三种角色，以及一台已装好首个码本版本的演示分拣机 `sorter-N23`。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载（重复执行只补缺失项）。密码 `Local-postal-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/handling-signatures` 定位 `mailbag-drop-N23.csv`。自有批次通过 `POST /api/handling-signatures` 以名称和 JSON 行导入。CSV 文件通过 `POST /api/handling-signatures/csv?name=<文件名>` 上传，请求类型为 `text/csv`。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。通过 `GET /api/runs/{id}/triage` 分页取得待复核项。
5. 审核员检查 BIRCH 聚类特征树 指标 `frequent_signature_share`。门槛为 ≥ 0.78，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18266/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-postal-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 夜班分拣机码本

每台分拣机最多八码。一号到八号是固定码位，一个码位贴上码就占用一个微簇中心；断网时照贴旧码，抽检凭机号和码号认中心，所以每条箱签都带着贴码时的中心，腾号或换版后仍能回读原来的判定。

1. `POST /api/machines` 建机，名称唯一，重复提交返回同一台机。`GET /api/machines/{id}` 查看八个码位的占用、占用次数与停贴状态。
2. `POST /api/machines/{id}/versions` 发版，请求体为 `dataset_id` 及可选 `parameters`。按机加行锁后在确认时读空码：占号的旧中心原样保留、与新拟合的中心一起判群；空码用本班观测补拟合。整套过原门槛 `frequent_signature_share` ≥ 0.78 才发版，否则本次只记一条 `rejected`，旧版继续在用。重复使用同一 `Idempotency-Key` 回读原版本，不重复占码。
3. `POST /api/machines/{id}/codes/{code}/labels` 为某码追加箱签，同机同码跨占用连续编号；每条箱签保存观测与当时中心，距离超过 `radius × 1.5` 标 `review`。
4. `POST /api/machines/{id}/codes/{code}/stop` 机器报某码停贴与末张签号，`source` 可为 `online` 或 `offline`，离线补报同样计入。
5. `POST /api/machines/{id}/codes/{code}/verify` 审核员确认箱签；该码箱签从本占用首号到末号收齐并全部验完，才腾号并在下次发版时作为空码参与补拟合。`GET /api/machines/{id}/codes/{code}/release` 只读查看还差哪些签或哪些未验。

腾号与发版并发时，发版按确认时读到的空码复核：先腾号的码被补拟合，后腾号的码本版仍保留中心、下版再补。`GET /api/machines/{id}/versions` 与 `/versions/{version_id}` 回读每次发版的保留码、补码、空码、门槛值与判定。

## 下游接口

批准后可从 `GET /api/runs/{id}/release/pattern-catalog` 获取群组与异常分数目录。下游可按 `mode=all|routine|review` 筛选，并以 `limit` 和 `offset` 分页。每次分页都返回发布批次 SHA-256。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `impact_g` | 0–45 |
| `ringdown_ms` | 0–900 |
| `rebound_pct` | 0–100 |
| `contact_ms` | 0–350 |

调优字段为 `radius`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛、样本和分拣机码本（`codebook.py`）。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发可在宿主机运行 Python 3.11。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
