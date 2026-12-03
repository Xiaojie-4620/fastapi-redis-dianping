# 优惠券秒杀与达人探店

用 FastAPI、Redis、MySQL 和 Vue 3 写的学习项目。前端可以领券下单、发布探店笔记、关注作者、浏览关注动态，以及按距离查找附近店铺。

## 从哪段代码开始读

| 功能 | 实现位置 | Redis 的作用 |
| --- | --- | --- |
| 优惠券秒杀 | [下单逻辑](crud/voucher.py)、[Lua 脚本](config/lua_scripts.py)、[订单消费者](worker/order_consumer.py) | Lua 在一次执行中检查库存和重复下单、预扣库存并写入 Stream。消费者读取消息后把订单写入 MySQL。 |
| 探店与关注 | [笔记与关注接口](router/blog.py)、[关注接口](router/follow.py)、[数据访问](crud/blog.py) | 用有序集合保存点赞顺序和关注动态，通过分数与偏移量分页。 |
| 附近店铺 | [店铺接口](router/shop.py)、[坐标导入](utils/warmup.py) | 按店铺分类建立 GEO 索引，查询附近的商家。 |
| 登录与签到 | [用户接口](router/user.py)、[验证码](utils/code.py)、[签到](crud/user.py) | 验证码设置有效期与发送限流，Bitmap 按月记录签到，登录身份由 JWT 表示。 |

[Vue 前端](voucher-web/) · [建表与示例数据](sql/) · [关注与 Feed 流学习笔记](docs/达人探店-关注与Feed流笔记.md) · [优惠券表结构截图](docs/schema/)

## 本地启动

准备 Python 3.12、uv、MySQL 8、Redis 7 和 Node.js 22。下面的命令从仓库根目录执行。

1. 安装后端依赖，创建本机配置。

   ```powershell
   uv sync --locked
   Copy-Item .env.example .env
   uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   将生成的值填入 `.env` 的 `JWT_SECRET_KEY`，按本机配置填写 `DATABASE_URL` 和 `REDIS_URL`。注册和邮箱验证码登录还需要 `SMTP_*` 四项设置。

2. 在 MySQL 中创建空库，从仓库根目录打开 MySQL 客户端，执行以下语句。示例数据包含固定主键，请在新库执行一次。

   ```sql
   CREATE DATABASE learn_redis CHARACTER SET utf8mb4;
   USE learn_redis;
   SOURCE sql/00_user_news.sql
   SOURCE sql/01_voucher.sql
   SOURCE sql/02_voucher_seed.sql
   SOURCE sql/03_voucher_order.sql
   SOURCE sql/04_blog_shop.sql
   SOURCE sql/05_blog_shop_seed.sql
   ```

3. 启动本机 Redis。在首次导入示例数据后运行 `uv run python -m utils.warmup`，将店铺坐标写入配置的 Redis。使用秒杀示例时，通过 `POST /api/voucher/add` 创建一张活动中的券，该接口会同步 Redis 库存。SQL 示例券只会写入 MySQL。

4. 启动后端，打开 <http://127.0.0.1:8000/docs> 查看接口和请求字段。

   ```powershell
   uv run uvicorn main:app --reload
   ```

5. 打开第二个终端启动前端。访问 <http://localhost:5173>，开发服务器将 API 和图片请求转发到本机 8000 端口。

   ```powershell
   cd voucher-web
   npm ci
   npm run dev
   ```

## 测试

- **分布式锁**　在 `REDIS_URL` 指向专用测试 Redis 后，运行 `uv run python -m pytest utils/test_mylock.py`。
- **同一账号并发抢券**　用 JMeter 打开 [并发抢券.jmx](test/jmeter/并发抢券.jmx)。在 JMeter 本机属性中设置 `account`、`password` 和 `voucherId`，分别填写测试账号、密码和刚创建的券 ID。计划会登录本机后端，提取 token，再并发提交订单。
- **前端构建**　在 `voucher-web` 下运行 `npm run build`，执行 TypeScript 检查并生成静态资源。
