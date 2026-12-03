# 优惠券秒杀前端（Vue3 + TypeScript + Vite）

> 早期秒杀页面的设计记录。当前版本的启动方式见[项目首页](../README.md)，接口以运行中的 FastAPI /docs 为准。

对接本项目 FastAPI 后端的优惠券展示 / 秒杀抢购页面。接口契约见 [`API.md`](./API.md)。

## 技术选型

| 项 | 选择 | 理由 |
|---|---|---|
| 框架 | Vue 3（`<script setup>` + TypeScript） | 与你的技术栈一致 |
| 构建 | Vite 6 | 秒级启动，`vite.config.ts` 里配置了 `/api` 代理，避免跨域 |
| HTTP | 原生 `fetch` 封装（`src/api/request.ts`） | 不引入 axios，减少噪音；统一处理 `msg`/`401` |
| 状态 | `ref` + composable | 不引入 Pinia，学习期够用 |
| 样式 | 手写 CSS（scoped + CSS 变量） | 不引入 UI 组件库 |

## 目录结构

```
voucher-web/
├─ API.md                     # 前后端接口契约（请求/返回参数全在这里）
├─ index.html
├─ vite.config.ts             # /api -> http://127.0.0.1:8000 代理
├─ .env.development           # 后端地址、代理目标
└─ src/
   ├─ main.ts
   ├─ App.vue                 # 页面骨架：Tab、抢购流程、Toast
   ├─ api/
   │  ├─ request.ts           # fetch 封装 + ApiError
   │  └─ voucher.ts           # 优惠券相关接口
   ├─ components/
   │  ├─ VoucherList.vue      # 列表取数 / 加载 / 错误 / 空状态 / 单条回填
   │  ├─ VoucherCard.vue      # 普通券卡片
   │  ├─ SeckillVoucherCard.vue # 秒杀券卡片（库存进度 + 倒计时 + 抢购按钮）
   │  └─ CountdownTimer.vue   # 倒计时展示
   ├─ composables/
   │  └─ useCountdown.ts      # 倒计时（用服务器时间校准）
   ├─ types/voucher.ts        # 与后端 Pydantic 一一对应的类型
   └─ utils/format.ts         # 分→元、时间格式化
```

> 本项目是纯展示 Demo，**不含登录模块**：所有请求都不带 `Authorization` 头。
> 将来要加登录，只需在 `api/request.ts` 里按需加上 token 请求头，无需改动画布逻辑。

## 启动

```bash
cd voucher-web
npm install          # 已安装过可跳过
npm run dev          # http://localhost:5173
```

后端（FastAPI，默认 8000 端口）需要先启动，否则页面会提示「无法连接服务器」：

```bash
# 项目根目录
uvicorn main:app --reload --port 8000
```

其他命令：

```bash
npm run type-check   # 仅类型检查（vue-tsc）
npm run build        # 类型检查 + 构建到 dist/
npm run preview      # 预览构建产物
```

## 页面行为说明

1. **两个 Tab**：普通券（默认）/ 秒杀券，都调 `GET /api/voucher/list?types=&current=1&size=10`，
   `types` 分别为 0 和 1。
2. **秒杀券卡片**：
   - 价格按「分 → 元」展示（`payValue: 8000` → `¥80`）
   - 剩余库存进度条 + 剩余张数
   - 倒计时：未开始时显示「距开始」，抢购中显示「距结束」；
     **以接口返回的 `currentTime` 校准本机时钟**，归零时自动刷新列表
   - 按钮状态：`未开始` / `立即抢购` / `已售罄` / `已结束`
3. **下单流程**（无登录环节）：
   - 普通券点「立即购买」→ `POST /api/voucher/order/{voucher_id}`（**后端已实现**，
     订单写入 `tb_voucher_order`，订单号由 Redis 全局 ID 生成器产出）
   - 秒杀券点「立即抢购」→ `POST /api/voucher/seckill/{id}`（后端尚未实现，点了会 Toast 报错）
   - 成功都 Toast 显示全局 ID 生成器产出的 `orderId`，并尝试调用 `GET /api/voucher/{id}` 回填最新状态
     （该详情接口暂未实现，此时自动退化为整页刷新列表）
   - 失败（400/404）Toast 显示后端 `detail`，同样刷新该券状态
4. **金额/时间约定**：后端永远传「分」和本地时间字符串，单位换算只在 `utils/format.ts` 做；
   使用规则里的换行若被后端返回成字面 `\n`，由 `normalizeMultiline()` 统一转成真换行。

## 排错

| 现象 | 原因 |
|---|---|
| 页面提示「无法连接服务器」 | FastAPI 没启动，或端口不是 8000（改 `.env.development` 的 `VITE_PROXY_TARGET`） |
| 列表为空 | 后端 `/api/voucher/list` 没按 `types` 过滤，或没执行 `sql/02_voucher_seed.sql` |
| 点「立即购买」报「请求失败」 | 没执行 `sql/03_voucher_order.sql` 建 `tb_voucher_order` 表 |
| 点「立即抢购」报「请求失败」 | `POST /api/voucher/seckill/{id}` 后端还没实现（见 `API.md` 第 4 节） |
| 抢购返回 401 | 前端没带 token（本项目未做登录）；后端暂时不要加登录校验 |
| 倒计时不动 / 库存显示 0 | 接口没返回 `currentTime`、`stock`、`beginTime`、`endTime`、`seckillStatus` |
| 页面完全白板 | 打开 F12 Console 看有无红字；再确认地址是终端里 Vite 打印的 `Local:` 地址 |
