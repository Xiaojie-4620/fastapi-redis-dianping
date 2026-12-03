# 优惠券秒杀 · 前后端接口契约

> 早期秒杀页面的设计记录。当前版本的启动方式见[项目首页](../README.md)，接口以运行中的 FastAPI /docs 为准。

前端工程：`voucher-web/`（Vue3 + TypeScript + Vite）
后端：本项目 FastAPI（`voucher.py` 路由 + `models/voucher.py` + `schemas/voucher.py`）

- 前端公共类型定义：`voucher-web/src/types/voucher.ts`
- 后端 Pydantic 定义：`schemas/voucher.py`（两边字段一一对应）
- 响应工具：`utils/resp.py`（`ok()` / `fail()`）

---

## 0. 通用约定

| 项 | 约定 |
|---|---|
| 基础路径 | 开发环境前端请求 `/api/...`，由 Vite 代理到 `http://127.0.0.1:8000`（见 `vite.config.ts`） |
| 统一响应体 | `{"msg": 200, "data": ..., "detail": null}`，`msg` 直接承载 HTTP 语义码 |
| 成功判定 | 前端要求 `HTTP 2xx` 且 `msg == 200` |
| 金额单位 | **分**（`payValue` / `actualValue`），前端展示时才 ÷100 |
| 时间格式 | ISO8601 字符串，例如 `"2025-06-01T12:00:00"`。**不要带 Z/时区偏移**，与后端 `datetime.now()` 的本地语义保持一致 |
| 认证 | `Authorization: Bearer <JWT>`，token 来自已有的 `POST /api/user/login` |
| 跨域 | 开发用 Vite 代理解决；若后端单独部署，需在 FastAPI 加 `CORSMiddleware` |

### 错误码约定

| msg | 含义 | detail 示例 |
|---|---|---|
| 200 | 成功 | `null` |
| 400 | 业务失败 | `库存不足` / `秒杀尚未开始` / `秒杀已结束` / `每人限购一张` |
| 401 | 未登录或 token 失效 | `请先登录`（前端收到后会清空本地 token 并弹登录框） |
| 404 | 资源不存在 | `优惠券不存在` |
| 500 | 服务端异常 | `服务器繁忙，请稍后再试` |

---

## 1. 分页查询优惠券

```
GET /api/voucher/list?types=1&current=1&size=10
```

| 位置 | 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|---|
| query | `types` | int | 是 | - | `0` 普通券，`1` 秒杀券（对应 `tb_voucher.type`，后端参数名为 `types`） |
| query | `current` | int | 否 | 1 | 页码，从 1 开始 |
| query | `size` | int | 否 | 10 | 每页条数 |

**响应**

```json
{
  "msg": 200,
  "data": {
    "total": 2,
    "current": 1,
    "size": 10,
    "records": [
      {
        "id": 1,
        "shopId": 1,
        "title": "100元代金券",
        "subTitle": "周一至周五可用",
        "rules": "全场通用\n不可叠加",
        "payValue": 8000,
        "actualValue": 10000,
        "type": 1,
        "status": 1,
        "stock": 100,
        "beginTime": "2025-06-01T11:00:00",
        "endTime": "2025-06-01T15:00:00",
        "seckillStatus": 1,
        "currentTime": "2025-06-01T12:00:00"
      }
    ]
  },
  "detail": null
}
```

字段说明：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 券 ID |
| `shopId` | int \| null | 商铺 ID |
| `title` / `subTitle` / `rules` | string | 标题 / 副标题 / 使用规则（`rules` 里的换行用 `\n`） |
| `payValue` | int | 支付金额（分） |
| `actualValue` | int | 抵扣金额（分） |
| `type` | int | 0 普通券，1 秒杀券 |
| `status` | int | 1 上架，2 下架，3 过期 |
| `stock` | int \| null | 剩余库存，**仅秒杀券**有值 |
| `beginTime` / `endTime` | string \| null | 生效 / 失效时间，**仅秒杀券**有值 |
| `seckillStatus` | int \| null | 0 未开始，1 抢购中，2 已结束，3 已售罄，**仅秒杀券**有值 |
| `currentTime` | string | **服务器当前时间**，前端用它校准倒计时 |

> `seckillStatus` 由后端根据「服务器当前时间 + 库存」计算，前端只展示、不自行判断：

```python
now = datetime.now()
if now < begin_time:      status = SeckillStatus.NOT_STARTED   # 0
elif now > end_time:      status = SeckillStatus.ENDED         # 2
elif stock <= 0:          status = SeckillStatus.SOLD_OUT      # 3
else:                     status = SeckillStatus.RUNNING       # 1
```

---

## 2. 查询券详情

```
GET /api/voucher/{id}
```

| 位置 | 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| path | `id` | int | 是 | 优惠券 ID |

- 成功：`data` 为**上面 `records` 里的单个对象**（结构完全相同）
- 不存在：`{"msg": 404, "data": null, "detail": "优惠券不存在"}`

---

## 3. 普通券下单（不抢库存）✅ 后端已实现

```
POST /api/voucher/order/{voucher_id}
Content-Type: application/json
```

| 位置 | 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| path | `voucher_id` | int | 是 | 优惠券 ID（`type=0` 的普通券） |
| body | `userId` | int | 否 | 下单用户id；不传时后端用 `DEFAULT_USER_ID = 1` 兜底 |
| body | `payType` | int | 否 | 支付方式，默认 1（1 余额 / 2 支付宝 / 3 微信） |

请求体可以整个不传（`POST` 无 body 也能成功）。校验规则：券必须存在（否则 `404`），
且 `status = 1` 上架（否则 `400`：`优惠券已下架` / `优惠券已过期`）。

**成功响应**

```json
{ "msg": 200, "data": { "orderId": 1065432178906543217 }, "detail": null }
```

`orderId` 用 `utils/redisIdWorker.nextId("order")` 生成（时间戳左移 32 位 | Redis 当日自增），
**不是数据库自增**；订单写入 `tb_voucher_order`，初始 `status = 1`（未支付）。

**失败响应**

```json
{ "msg": 400, "data": null, "detail": "优惠券已下架" }
{ "msg": 404, "data": null, "detail": "优惠券不存在" }
```

**订单查询**

```
GET /api/voucher/order/{order_id}
```

```json
{ "msg": 200, "data": { "orderId": 1065432178906543217, "status": 1, "voucherId": 7 }, "detail": null }
```

| `status` | 1 未支付 / 2 已支付 / 3 已核销 / 4 已取消 / 5 退款中 / 6 已退款 |

前端行为：成功/失败都 Toast 提示，然后刷新该券状态。

> 需要的表：`tb_voucher_order`（建表脚本 `sql/03_voucher_order.sql`，已执行）。

---

## 4. 秒杀下单（⏳ 后端尚未实现）

> ⚠️ 前端秒杀券的「立即抢购」按钮已经按这个契约发出请求，但后端**还没有**
> `POST /api/voucher/seckill/{id}` 这个路由，所以现在点它会 Toast 报错。
> 按你视频的进度，库存扣减 / 一人一单 / 异步下单这几步做到这里时再实现即可。

```
POST /api/voucher/seckill/{id}
```

| 位置 | 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| path | `id` | int | 是 | 优惠券 ID |

> 前端当前是**纯展示 Demo，不带登录**，请求里没有 `Authorization` 头。
> 后端如果要求登录，直接返回 `401` 即可，前端会 Toast 提示并刷新列表（不做跳转）。

**成功响应**

```json
{ "msg": 200, "data": { "orderId": 1065432178906543217 }, "detail": null }
```

`orderId` 由 `utils/redisIdWorker.nextId("order")` 生成（时间戳左移 32 位 | 当日自增序列）。

**失败响应**

```json
{ "msg": 400, "data": null, "detail": "库存不足" }
{ "msg": 401, "data": null, "detail": "请先登录" }
```

抢购成功或失败后，前端都会调用 `GET /api/voucher/{id}` 把该券最新的 `stock` / `seckillStatus`
回填到列表里（该接口没实现时会退化为整页重新拉取列表）。

前端对这套契约的行为：

| 场景 | 前端表现 |
|---|---|
| `200` | Toast「抢购成功！订单号（全局 ID）：xxx」，随后刷新该券的库存 |
| `400` | Toast 显示 `detail`（如"库存不足"），随后刷新该券状态 |
| `401` | Toast 显示 `detail`（如"请先登录"），不做跳转（本项目无登录模块） |
| 网络失败 | Toast「无法连接服务器，请确认 FastAPI 已启动」 |

---

## 5. 秒杀结果查询（做成异步下单时轮询用）

```
GET /api/voucher/seckill/result/{orderId}
```

**响应**

```json
{
  "msg": 200,
  "data": { "orderId": 1065432178906543217, "status": 1, "voucherId": 1 },
  "detail": null
}
```

| 字段 | 说明 |
|---|---|
| `status` | 0 处理中，1 成功，2 失败 |
| `reason` | 失败原因（`status=2` 时给出） |

---

## 6. 登录（项目已有接口，前端**当前未使用**）

本项目前端是纯展示 Demo，不接登录，所以这一节只是备查；将来要加登录时可以直接复用：

```
POST /api/user/login
Content-Type: application/json

{ "username": "demo", "password": "<本机测试密码>" }
```

```json
{
  "msg": "登录成功",
  "data": {
    "JWT": "<JWT>",
    "user": { "name": "Jay", "surname": "Chou", "company": "redis", "age": "30" }
  }
}
```

> ⚠️ 项目里 `router/user.py` 的登录接口返回的 `msg` 是字符串 `"登录成功"`（不是 200）。
> 前端 `request.ts` 为了兼容，判定规则是 **HTTP 2xx + (`msg === 200` 或 `msg` 不是数字)**。
> 新写的 `/api/voucher/*` 接口建议统一用 `utils/resp.ok()/fail()`（`msg` 为数字），风格更一致。

---

## 7. 后端实现状态

| 项 | 状态 |
|---|---|
| `models/voucher.py`（含 `VoucherOrder`） | ✅ |
| `schemas/voucher.py`（`VoucherItem` / `PageResult` / `VoucherOrderCreate` / `VoucherOrderInfo`） | ✅ |
| `sql/01_voucher.sql`、`02_voucher_seed.sql`、`03_voucher_order.sql` | ✅（`tb_voucher_order` 已建表） |
| `crud/voucher.py`：`get_voucher_list` / `get_voucher_by_id` / `create_voucher_order` / `get_order_by_id` | ✅ |
| `router/voucher.py`：`GET /list`（已按 `types` 过滤）、`POST /order/{voucher_id}`、`GET /order/{order_id}` | ✅ |
| `router/voucher.py`：`GET /{id}`（券详情，前端下单后回填状态用） | ⏳ 未实现（前端有兜底：会退化为整页刷新） |
| `router/voucher.py`：`POST /seckill/{id}`（秒杀下单） | ⏳ 未实现 |
| `GET /list` 的秒杀字段（`stock` / `beginTime` / `endTime` / `seckillStatus` / `currentTime`） | ⏳ 未实现，所以秒杀券卡片暂时没有库存进度和倒计时 |

待办（按你的学习进度推进）：

1. `GET /list` 组装 `VoucherItem` 时补齐 `seckillStatus`、`currentTime`、`stock`、`beginTime`、`endTime`
   （秒杀券用 `selectinload(Voucher.seckill)` 或 `join(SeckillVoucher)` 取库存，别在 async 里触发懒加载）
2. `GET /{id}` 券详情
3. `POST /seckill/{id}` 秒杀下单（下一步就是它）
4. 下单目前用 `DEFAULT_USER_ID = 1` 兜底（前端不带 token）。将来接入登录时，把
   `auth.get_current_user(token)` 解析出的 `user_id` 替换掉它：

```python
from fastapi import Header, HTTPException

async def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    return auth.get_current_user(authorization.removeprefix("Bearer ").strip())
```

8. 秒杀接口后续演进（学一步加一层，前端契约不变）：
   - 第一步：数据库直接扣库存（`UPDATE ... SET stock = stock - 1 WHERE voucher_id=? AND stock > 0`）
   - 第二步：Redis 预扣库存 + Lua 脚本保证原子性
   - 第三步：`SETNX seckill:order:{voucherId}:{userId}` 实现一人一单
   - 第四步：`nextId("order")` 生成订单号后丢进阻塞队列/Stream 异步落库，接口先返回 `orderId`，前端轮询第 4 节接口

---

## 8. 前端类型对照表

| 后端 Pydantic 字段 | JSON 字段 | 前端 TS 字段 |
|---|---|---|
| `pay_value` | `payValue` | `payValue: number` |
| `actual_value` | `actualValue` | `actualValue: number` |
| `seckill_status` | `seckillStatus` | `seckillStatus?: number` |
| `current_time` | `currentTime` | `currentTime?: string` |
| `order_id` | `orderId` | `orderId: number` |
