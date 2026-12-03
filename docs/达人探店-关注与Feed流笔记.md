# 达人探店 · 关注 / 互相关注 / Feed 推流

> 面向**后端与 Redis** 的整理。代码都来自本项目实际落盘的版本（2026-10-11），
> 不是伪代码；键名、字段名与 `config/redis_constant.py`、`crud/blog.py`、`router/blog.py` 一致。

---

## 0. 一张表看全：这几个功能各把数据放在哪

| 功能 | 存储 | 接口 | 为什么是它 |
| --- | --- | --- | --- |
| 关注 | `tb_follow` 表，唯一键 `(user_id, follow_user_id)` | `PUT /api/follow/{userId}` | 关系是真值，一份就够 |
| 互相关注 | 同一张表，反向再查一次 | `GET /api/user/{id}` 下发两个布尔值 | 由两个原始事实推导，不存「算好的结论」 |
| 共同关注 | 同一张表，自连接 | `GET /api/follow/mutual/{userId}` | 交集，一次索引扫就够 |
| Feed 推流 | DB 存关系 + Redis 收件箱 ZSet（**派生数据**） | `GET /api/blog/feed` | 读写比 + 扇出：把「排序合并」从读端挪到写端 |
| 点赞 | Redis ZSet + `tb_blog.liked` 写穿 | `PUT /api/blog/like/{id}` | 要判重（一人一赞）和排序（谁先赞） |

**选型判据只有一句话**：这个数据有没有 Redis 擅长的访问模式 ——

- 「判重 / 排序 / 预计算 / 高频点查」→ Redis
- 「关系真值 / 交集 / 复杂过滤 / 要事务」→ DB

「这个项目是练 Redis 的」不是理由。同一个项目里，共同关注用 DB、Feed 推流用 Redis，
就是因为这两个数据的访问模式不一样。

---

## 1. 关注：为什么最后选了 DB

### 1.1 表结构与模型

```sql
tb_follow(
  id             BIGINT   PRIMARY KEY AUTO_INCREMENT,
  user_id        BIGINT   NOT NULL,   -- 谁
  follow_user_id BIGINT   NOT NULL,   -- 关注了谁
  create_time    DATETIME NOT NULL,
  UNIQUE KEY uk_user_follow (user_id, follow_user_id)
)
```

唯一键是关键：它让「重复关注」在**数据库层面**就被挡掉，不必「先查再插」——
后者在两个请求同时提交时有竞态（都查到没有 → 都去插 → 两行）。

### 1.2 toggle 的实现要点

```python
async def toggle_blog_follow(db: AsyncSession, user_id: int, follow_user_id: int):
    is_followed = await is_following(db, user_id, follow_user_id)
    if is_followed:
        follow = (await db.execute(select(Follow).where(...))).scalar_one_or_none()
        if follow:
            await db.delete(follow)
    else:
        db.add(Follow(user_id=user_id, follow_user_id=follow_user_id))
    return not is_followed      # 返回「操作之后」的状态
```

1. **crud 里不 commit。** 事务边界在 `config/db.py::asyncSession`：请求正常返回后统一 commit，
   异常统一 rollback。如果 crud 里到处 commit，「一个请求里多个写操作」就再也没法做成原子的。
2. **返回操作后的状态，不让前端自己取反。** 连点、多端并发下前端猜必错 —— 这一点在点赞、
   关注、互相关注三处都用了同一条规矩。
3. **身份只认 token。** 请求体里根本没有 `user_id`，所以没法冒名关注别人。

### 1.3 为什么不用 Redis 的 Set（教程里那个做法）

黑马点评用 `follow:{userId}` 这个 Set 存关注关系，`SINTER` 求共同关注。它对**它自己的设计**
是成立的：课程里关注关系**只存在 Redis**，`tb_follow` 那张表基本没用起来（从 hmdp.sql 里建了，但一直空着）。

但那条路要付两个代价：

1. **双写**：Redis 和 DB 两份数据，每次关注/取关两边都要改，而且**没有事务能同时保证两边成功**
   → 迟早漂移。
2. **丢数据**：Redis 重启、清库、换实例就没了。关注关系是**真值**，不是可以从别处重建的缓存。

你项目里 `tb_follow` 已经是真值，所以这条路是反的。

### 1.4 顺带说清一个口径

「我有没有关注 TA」这种点查，DB 用 `(user_id, follow_user_id)` 唯一键**也是一次索引点查**。
在一个已经被索引高效覆盖的访问模式上再叠一层 Redis，收益只是「省一次 DB 往返」，
代价是「多一份要维护的数据」。这笔账在小项目上不划算，在「每次请求都查、QPS 上万」时才划算。

---

## 2. 互相关注 vs 共同关注

### 2.1 先分清这两个词

- **共同关注**：我和 TA 关注了**同一个人**（交集）→ 主页里的那个 Tab。
- **互相关注**：我和 TA **互相关注对方**（双向）→ 关注按钮的第三种状态。

名字很像、含义完全不同。（我自己第一次问的时候就把这两个搞混了。）

### 2.2 互相关注：下发事实，不下发结论

后端只给两件事：

```python
is_followed    = await blog.is_following(session, current_user_id, user_id)  # 我关注了 TA
is_followed_by = await blog.is_following(session, user_id, current_user_id)  # TA 关注了我
```

「互相关注」不由后端计算，而是前端推导：`isFollowed && isFollowedBy`。

**为什么不直接下发一个算好的 `isMutual`**：本地点「取消关注」时只会更新 `isFollowed`，
那个算好的 `isMutual` 就变成了**页面加载时的死值** —— 你已经取关了，按钮还写着「互相关注」。
给两个原始事实，推导出来的值会跟着 `isFollowed` 一起变，全程不用再发一次请求。

> 这是一条通用经验：**下发事实，不下发结论。** 结论会在客户端状态变化之后过期。

### 2.3 共同关注：一条自连接 SQL

```python
me = aliased(Follow)      # me = 我关注的人
ta = aliased(Follow)      # ta = TA 关注的人

stmt = (
    select(User.id.label("user_id"), User.nickname, User.avatar)
    .select_from(me)
    .join(ta, ta.follow_user_id == me.follow_user_id)     # 交集：两边关注的是同一个人
    .join(User, User.id == me.follow_user_id)             # 回表取昵称/头像
    .where(
        me.user_id == my_id,
        ta.user_id == target_id,
        User.deleted_at.is_(None),
    )
    .order_by(me.create_time.desc())
)
```

四个细节：

1. **同一张表用两次必须 `aliased()`**。不 alias 的话两次引用指向同一个对象，
   SQLAlchemy 会以为自己和自己 join。
2. **`.select_from(me)`** 让 FROM 从 `tb_follow me` 起头。不写它的话 `user` 会成为主表，
   生成的 SQL 绕一圈 —— 虽然也能跑，但和脑子里的 SQL 对不上，读代码时要重新推一遍。
3. **分清「过滤」和「连接条件」**：join 条件只有一条（`ta.follow_user_id == me.follow_user_id`，
   即「同一个人」）；「我关注的人」「TA 关注的人」是 `where` 里的**过滤**。混在一起写就看不懂了。
4. **不用 `SINTER`**：交集用 DB 的索引扫一遍就够；而且最终要展示昵称和头像，
   **无论如何都要回表**，Redis 给一串 id 反而多一步（还要自己保序）。

```sql
-- 等价的裸 SQL
SELECT u.id, u.nickname, u.avatar
FROM tb_follow me
JOIN tb_follow ta ON ta.follow_user_id = me.follow_user_id
JOIN user u       ON u.id = me.follow_user_id
WHERE me.user_id = :my_id AND ta.user_id = :target_id AND u.deleted_at IS NULL
ORDER BY me.create_time DESC;
```

---

## 3. Feed 推流 · 写侧（推模式）

要解决的问题：**粉丝登录后就能看到关注的人新发的笔记。**

有两种做法，区别是「把代价放在读端还是写端」：

- **拉模式**：不预计算。每次打开关注流，`tb_follow JOIN tb_blog ORDER BY create_time LIMIT 20`。
  写便宜（发一篇只写一行），读贵。
- **推模式**：发布时就把结果写进每个粉丝的「收件箱」。写贵（发一篇要写 N 个粉丝），读便宜。

### 3.1 键与结构

```
blog:inbox:{粉丝id}     ZSet     member = 笔记 id，score = 推送时间戳
```

```python
# config/redis_constant.py
BLOG_INBOX_KEY = "blog:inbox:"
```

**一个粉丝一个键。** 不要写成 `blog:inbox:{作者}:{粉丝}` 两个占位符 ——
那会把一个人的收件箱拆成 N 个键（每个作者一个），读的时候得扫一堆键再合并。

**member 用笔记 id，不是整篇笔记的 JSON。** 直觉上「把笔记内容存进去，读的时候省一次回表」
是合理的，但位置不对：

- 同一篇笔记会**按粉丝数复制 N 份**（万粉作者 = 存一万份正文）；
- 笔记被改或被删之后，这些副本永远留在里面，没有同步的手段；
- ZSet 的 member 是**字符串**，存进去之后你没法对"它"做任何 Redis 操作（比如判重、取字段）。

真想省回表，应该开一个**共享**的 `blog:cache:{id}`（String 存 JSON），一份数据所有粉丝共用。

**为什么是 ZSet 而不是 List：**

| 能力 | List | ZSet |
| --- | --- | --- |
| 按时间排序 | 只有头尾 O(1)，中间不行 | score 就是时间，天然有序 |
| 重复推送 | 会重复插一条 | member 相同就覆盖 → **天然幂等** |
| 删除某一条 | 按值删，O(N) | `ZREM` O(log N) |
| 未读计数 | 得全量数 | `ZCOUNT` 一个分数区间，O(log N) |

「天然幂等」这条在生产里特别值钱：重试推送、消息中间件重复投递，都不会让收件箱出现两份。

### 3.2 推送的时机与写法

```python
db.add(blog)
await db.flush()          # ← 必须在推流之前：下面要用 blog.id（自增主键 flush 之后才有）
fan_ids = (
    await db.execute(select(Follow.user_id).where(Follow.follow_user_id == user_id))
).scalars().all()         # ← scalars() 拿到 int；.all() 给的是 Row
if fan_ids:
    pipe = r.pipeline(transaction=False)      # ← 建在循环外
    now = time.time()
    for fan_id in fan_ids:
        pipe.zadd(redis_constant.BLOG_INBOX_KEY + str(fan_id), {blog.id: now})
    await pipe.execute()                      # ← 只 execute 一次；上面的 zadd 不能 await
return blog.id
```

四个点，每一个都对应一次真实的踩坑：

1. **`flush()` 之后**（而不是 commit 之后）：`blog.id` 是自增主键，flush 才生成，但**不需要 commit**。
   等于「先把 insert 发出去拿到 id」，事务还开着。
2. **`.scalars().all()`**：`.all()` 给的是 `Row` 对象，`str(Row)` 会变成 `(8,)` 这种东西，
   拼进键名就成了 `blog:inbox:(8,)`。读侧拼的是 `blog:inbox:8`，两边**永远对不上** ——
   而且不报错，接口 200、列表永远空。
3. **pipeline 建在循环外**：pipeline 是「攒命令 → execute 时一次性发出去」。
   每轮新建一个，等于把上一个连同它排好的命令一起丢掉 —— N 个粉丝只有最后一个收到，
   同样**不报错**。
4. **整批共用同一个 `now`**：所有粉丝看到的时间一致，也让「同一秒推送同一批」这件事变得明确
   （读侧的 offset 就是为它准备的，见 4.3）。

### 3.3 一致性的取舍（没有完美答案，只有取舍）

**推送发生在 commit 之前**（`asyncSession` 是路由返回之后才 commit 的），所以：

- 可能出现「commit 失败，但已经推给粉丝了」→ 收件箱里有一条指向不存在笔记的记录。
  → **读侧必须容忍**：回表时 `if bid in by_id` 跳过，而不是 KeyError 把整页打成 500。
- 反方向：Redis 挂了会让整个发布请求失败、笔记跟着回滚。等于「发布强依赖 Redis」。
  接受与否是个产品决定；教程的做法是接受「推流可以丢、可以重」，靠读侧兜底。

**大 V 写放大**：同步 fan-out 意味着一个十万粉的作者发一篇，要在请求里写十万次 ZADD。
常见缓解：只推给活跃粉丝 / 异步推 / 大 V 走拉模式。
异步化正好可以复用本项目已有的 Stream 消费者（`worker/order_consumer.py`）——
把「推给粉丝」发一条 Stream 消息、由后台协程慢慢扩散，和秒杀那个单子一个套路。

---

## 4. Feed 推流 · 读侧（滚动分页）

### 4.1 为什么不能沿用页码分页

`LIMIT/OFFSET` 在「新内容不断插入」的场景会**重复和漏读**：你在看第 2 页时有人发了新笔记，
第 1 页整体后移一条，`OFFSET 10` 就切到了错的位置 —— 上一页的最后一条又出现一次。

收件箱正是最典型的这种场景（每次刷新都可能有人刚发），所以要用**游标分页（keyset）**：
把「从哪儿接着读」编码进请求本身，前面插进了什么不影响已经确定的窗口。

### 4.2 Redis 命令

```
ZREVRANGEBYSCORE blog:inbox:{我} max min WITHSCORES LIMIT offset count
```

- `max` / `min` 都是**闭区间**（含端点）。
- 首页 `max = "+inf"`（Redis 的无穷大字面量，注意是**字符串**）。
- `LIMIT offset count` 就是 SQL 的 `OFFSET n LIMIT m`（顺序反过来而已）。

```python
key = redis_constant.BLOG_INBOX_KEY + str(user_id)
max_score = last_time if last_time is not None else "+inf"

raw = await r.zrevrangebyscore(key, max_score, "-inf", start=offset, num=size, withscores=True)
if not raw:
    return [], None, 0

blog_ids = [int(ids) for ids, _ in raw]     # decode_responses=True → member 回来是 str
min_time = raw[-1][1]                        # 下一页游标 = 本页最后一条的 score
# ⚠️ 下面这一行是「本页同分条数」，还差一步（要累加上一页的 offset），见 4.3.1
new_offset = sum(1 for _, score in raw if score == min_time)
```

### 4.3 游标的两个坑（本篇最值得记住的一节）

同一秒内推送给同一个人的几篇笔记，**score 完全相同**。于是：

- 用**闭区间** `max = min_time` 且**不给 offset** → 上一页最后一条（以及所有同分的那几条）
  在下一页**重复出现**；
- 改用**开区间** `max = (min_time` → 「同一秒推送的那一批」被**整批跳过**，读者直接丢内容。

两个都不对。正确做法是「**闭区间 + offset**」：`offset` 跳过的是
「score 正好等于 `min_time`、且上一页已经看过的那几条」。

为什么这么跳是对的：第二次请求带 `max = min_time` 时，Redis 会把
「score ≤ min_time」的**全部**记录找出来（含上一页那些），`offset` 从这个集合的**最前面**开始跳。
上一页里 score 比 `min_time` 大的那些**根本不在这个集合里**，所以不用担心它们；
会被重复看到的只有同分的几条 —— offset 跳掉的正是它们。

> **一句话记法：闭区间负责「不漏」，offset 负责「不重」，两个一起才成立。**

### 4.3.1 第三个坑：offset 必须**累加**（少见，但会死循环）

`new_offset = 本页里同分的条数` 只在「相邻两页的末条不同分」时才成立。
一旦**同一个分数跨了页**（同一个 score 的条目排满一页以上），下一页的 offset 就会**偏小**
→ 重复取到已经看过的条目。实测（5 条数据，10/9/8 同分，每页 2 条）：

| 公式 | 逐页结果 | 结果 |
| --- | --- | --- |
| `new_offset = 本页同分条数` | [11,9] → [8,10] → **[10,7]** | 10 重复出现 |
| `new_offset = 上一页 offset + 本页同分条数` | [11,9] → [8,10] → [7] | 不漏不重 ✓ |

极端情况（整页都是同一个 score）会**死循环**：每页都返回同样的两条，
「加载更多」永远点不完（前端的 id 去重会让列表一条都不涨，但按钮一直在）。

正确写法：

```python
same = sum(1 for _, score in raw if score == min_time)
# 上一页的 max 和本页的 min 是同一个分数 → 说明还在同一个分数段里，之前跳过的条数要继续累加；
# 否则说明刚进入一个新的分数段，从 0 起算。
new_offset = offset + same if (last_time is not None and min_time == last_time) else same
```

**为什么现在撞不到**：score 是 `time.time()`，微秒精度 —— 两次推送落在同一个微秒才同分，
人手点不出来（实测连发 6 条，score 两两都不同）。但它是个定时炸弹：
**哪天把 score 简化成整秒（`int(time.time())`，教程就是整秒），同分立刻变成常态。**

> 这一条也说明了「闭区间 + offset」这套机制的代价：正确性依赖 offset 的语义被完整实现，
> 少一半就是「平时没事、特定数据下重复甚至卡死」。如果哪天想简化，可以改用
> **`(create_time, id)` 复合游标**（把 id 也编进游标里当 tie-breaker），
> 就不再需要 offset 这个额外状态了。

### 4.4 回表与顺序还原

```python
stmt = (
    select(Blog, User, Shop)
    .join(User, User.id == Blog.user_id)        # ← 注意是 Blog.user_id，不是常量！
    .outerjoin(Shop, Shop.id == Blog.shop_id)
    .where(Blog.id.in_(blog_ids))
)
rows = (await db.execute(stmt)).all()

by_id = {
    blog_row.id: BlogItem.from_join(blog_row, author, shop)
    for blog_row, author, shop in rows
}
items = [by_id[bid] for bid in blog_ids if bid in by_id]
```

- **`IN (...)` 查回来的行序由数据库决定**，而「谁在前」正是这个功能的全部意义
  （ZSet 的 score 倒序）→ 必须按 `blog_ids` 手动重排，不能直接用 `rows` 的顺序。
- **`if bid in by_id` 兜底**：软删、未提交、推送先于 commit 的情况都会让 Redis 里出现
  DB 查不到的 id，跳过它，而不是 KeyError 把整页打成 500。
- 一次 `IN` 查完而不是逐条查，避免 N+1（这条在点赞那边也是同一个套路）。
- `is_liked` 同样批量补（一次 pipeline 打包这一页所有笔记的 `ZSCORE`），否则关注流里
  卡片的心形永远是灰的。

### 4.5 推模式的固有体验问题：新关注看不到历史

收件箱里只有「关注之后」推送过来的内容。刚关注一个已经发了很多笔记的人，**TA 的历史不会出现**。

这是推模式的固有行为（拉模式天然没有这个问题）。常见缓解：

- 关注的那一刻，把 TA 最近 N 篇塞进我的收件箱；
- 收件箱为空时，回退去 DB 用 4.1 那条 join 拉一次。

**这一条恰恰是「推 vs 拉」取舍里最难兼顾的地方**，也是面试时值得主动说的点。

---

## 5. 踩坑清单（按复用价值排）

每条都是「症状 → 原因 → 怎么快速定位」。这几条里有**六个的共性是：不抛异常，静默出错**。

### 5.1 路由顺序：`/feed` 被 `/{blog_id}` 吃掉

- **症状**：`GET /api/blog/feed` → 422，`detail` 里 `loc: ["path","blog_id"]`、`input: "feed"`。
- **原因**：路由**按注册顺序匹配，第一个匹配上的赢**。`/{blog_id}` 编译出来的正则是
  `^/api/blog/(?P<blog_id>[^/]+)$` —— `[^/]+` 是「任意一段」，**不是数字**，
  因为 FastAPI 里 `blog_id: int` 是**匹配成功之后的校验**，不是路径正则。
  所以 `/feed` 命中了它，请求交给详情处理函数，然后才在校验阶段发现 "feed" 转不成 int。
- **定位**：「你请求的是 `/feed`，报错却说是 `blog_id` 有问题」—— 这种自相矛盾的组合就是路由顺序。
- **规则**：所有**字面量路径**必须排在动态路径前面。只有同样「段数」的才冲突：
  `/feed` 和 `/{blog_id}` 都是一段 → 冲突；`/user/{user_id}` 是两段 → 不冲突。

### 5.2 `.all()` 忘了 `.scalars()`

- **症状**：Redis 里出现 `blog:inbox:(8,)` 这种键名；接口返回 200，但关注流**永远是空的**。
- **原因**：`select(一列).all()` 返回的是 `Row` 列表，`str(Row)` = `(8,)`。
  写进去是 `blog:inbox:(8,)`，读出来拼的是 `blog:inbox:8`，两边永远对不上。
- **定位**：`SCAN blog:inbox:*` 看键名 —— 看到括号和逗号就知道是 Row 被字符串化了。
  （注意：单列查询用 `.scalars()`，这是本项目里出现频率最高的一条。）

### 5.3 `jsonable_encoder(ORM 对象)` 当 ZSet member

- **症状**：`TypeError: unhashable type: 'dict'`。
- **原因**：`jsonable_encoder` 对 ORM 对象返回的是 **dict**，而 `{dict: score}` 这个字面量
  要求键可哈希。
- **顺带**：即使包成 `json.dumps` 也不该这么做 —— member 应该是 id，理由见 3.1。

### 5.4 pipeline 建在循环里

- **症状**：N 个粉丝只有最后一个收到推送，**不报任何错**。
- **原因**：pipeline 攒命令、execute 才发。每轮新建等于把上一个连同它排好的命令一起丢掉。
- **定位**：最阴的一类 —— 没有异常、没有日志。写完 pipeline 先问自己一句
  「是不是只有一个 `execute`」。

### 5.5 `by_id[id]` 用了内建函数

- **症状**：`KeyError: <built-in function id>`。
- **原因**：循环变量叫 `bid`，`id` 落到了内建函数上。
- **定位**：KeyError 的键不是数字而是 `<built-in function ...>` / `<class ...>`，
  就是变量名撞了内置名。

### 5.6 join 条件写成常量

- **症状**：`InvalidRequestError: Can't determine which FROM clause to join from,
  there are multiple FROMS which can join to this entity.`
- **原因**：`.join(User, User.id == user_id)` —— `user_id` 是 Python 常量，
  ON 条件没有引用任何已有的表，SQLAlchemy 无从判断「从哪张表 join」。
  应该是 `User.id == Blog.user_id`。
- **定位**：报错里提到 `multiple FROMS` / 建议你用 `.select_from()` 时，
  先检查 ON 条件是不是意外写成了常量比较。

### 5.7 游标返回了入参，而不是新算出来的值

- **症状**：翻页时上一页最后几条重复出现；前端按 id 去重之后表现为「加载不出新东西」。
- **原因**：算了 `new_offset` 却 `return items, min_time, offset`。
- **教训**：游标类代码里，「算出来的」和「传进来的」名字一定要分得开（`new_x` / `x`）。
  这类 bug 静默且难查，因为它只在**翻页**时出现。

### 5.8 命名占位符配了位置参数

- **症状**：`KeyError: 'my_id'`。
- **原因**：`"blog:inbox:{my_id}:{fans_id}".format(a, b)` —— 命名占位符必须用关键字参数。
- **教训**：键名模板用**前缀常量**（`"blog:inbox:" + str(id)`）比多占位符模板更难写错，
  也更符合本项目 `BLOG_LIKE_PREFIX` 的既有风格。

### 5.9 （更早期）redis.asyncio 的两条相反规则

- `r.sismember(...)` **漏 await** → 返回一个 coroutine，永远为真 → 每次调用都走「取消点赞」
  分支，计数一路往下掉，只打一条 RuntimeWarning。
- **pipeline 上的命令故意不能 await**（它是排队，不是协程），而**普通命令必须 await**。
  这两条规则相反，是 `redis.asyncio` 最容易记混的地方。
- 另外还踩过「两个同名函数后定义覆盖前定义」→ 调用处参数对不上 → TypeError。

### 5.10 游标 offset 漏了累加（潜伏中，还没被触发）

- **症状**：同一个 score 跨页时，下一页把上一页看过的条目又返回一次；极端情况（整页同分）
  会死循环，「加载更多」永远点不完但列表一条不涨。
- **原因**：`new_offset = 本页同分条数`，少加了「上一页已经消耗掉的同分条数」。详见 **4.3.1**。
- **为什么现在没爆**：score 是 `time.time()`（微秒精度），同分概率趋近于 0；
  一旦简化成整秒就会天天撞。
- **教训**：「让搜索/分页这类代码的错误**静默**的，往往不是逻辑，而是数据分布」——
  测试数据造得太「干净」，这类 bug 一辈子不会现形。所以本例是靠**人为制造同分**
  才把它逼出来的。

---

## 6. 怎么验证这类东西（工具与方法）

**接口层：不启动服务也能打真接口**

```python
token = auth.create_access_token({"sub": "hxj", "userId": 6, "account": "hxj"})
H = {"Authorization": f"Bearer {token}"}

app = FastAPI()
app.include_router(blog_router)
# 手动组 app 没有 lifespan，而 config/cache.py::redis_client 依赖它 —— 照 main.py 补一句
# （from_url 只是建池，不真连）
app.state.redis_pool = redis.ConnectionPool.from_url("redis://127.0.0.1:6379/0?decode_responses=True")

async def main():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/api/blog/feed?offset=0&size=12", headers=H)

asyncio.run(main())
```

三个坑：

1. **别用 `fastapi.testclient.TestClient`**：它在单独线程的 portal loop 里跑应用，
   aiomysql 会报 `Future ... attached to a different loop`。
   用 `httpx.ASGITransport` + 同一个 `asyncio.run` 就没这问题。
2. **`app.routes` 里看不到 `include_router` 进来的子路由**（是 `_IncludedRouter` 对象），
   想确认注册结果要用 `app.openapi()["paths"]`。
3. 想确认某条路由的正则，直接看 `route.path_regex.pattern`。

**查数据**

- 真库：只读查询，跑完 `rollback()`，别留副作用。
- Redis：`SCAN blog:inbox:*`（看键名，能立刻发现 5.2 那种脏键）、
  `ZREVRANGE blog:inbox:{id} 0 -1 WITHSCORES`（看内容）。

**前端**

- `npx vue-tsc -b --force`（不要用 `build`）。
- 样式核对：把组件的 `<style scoped>` 用正则原样抽出来、拼一个静态 HTML 再截图 ——
  比把整个 app 跑起来快得多，而且能顺便复刻「悬停」这类静态截图抓不到的状态。

### 6.1 自己动手验一遍 Feed 流（照着做）

```bash
# 1) 清掉历史上写坏的键（键名带括号逗号，命令行要加引号）
redis-cli -a <密码> DEL "blog:inbox:(8,)" "blog:inbox:(9,)"

# 2) 用「被关注的那个人」的账号发一篇笔记（走正常前端或 POST /api/blog/publish）

# 3) 看收件箱有没有东西（假设粉丝是 6 号）
redis-cli -a <密码> SCAN 0 MATCH "blog:inbox:*"
redis-cli -a <密码> ZREVRANGE "blog:inbox:6" 0 -1 WITHSCORES
#    期望：member 是纯数字的笔记 id（不是 "(6,)"），score 是形如 1791641201.5995245 的时间戳

# 4) 用粉丝的账号拉接口
#    GET /api/blog/feed?offset=0&size=12      -> records 里应该出现那篇笔记
#    GET /api/blog/feed?lastTime=<上一步的 minTime>&offset=<上一步的 offset>&size=12   -> 不重复、不漏
```

**当前状态（2026-10-11 实测）**：已生成 6 条测试笔记（`tb_blog.id` = 8~13，标题以「分页测试」开头，
作者 user_id = 6）。8 号和 9 号的收件箱各 7 条（6 条新的 + 1 条旧的 id=7）。

三个分页接口**逐页拉 + 查重**的结果：

| 接口 | 数据量 | 每页 | 结果 |
| --- | --- | --- | --- |
| `GET /api/blog/feed`（user 8） | 7 | 2 | 4 页、无重无漏 ✓ |
| `GET /api/blog/list` | 13 | 5 | 3 页、无重无漏 ✓ |
| `GET /api/blog/user/6` | 10 | 4 | 3 页、无重无漏 ✓ |

（注意 `/api/blog/list` 的排序是 `liked desc, id desc`，所以第一页是 `[3,1,2,4,5]` 这种顺序 ——
想按时间看应该用 `/api/blog/feed` 或 `/api/blog/user/{id}`。）

**清理测试数据**（验完记得删，否则关注流里永远挂着这 6 条）：

```bash
# 1) 删笔记（MySQL）
DELETE FROM tb_blog WHERE title LIKE '分页测试 %';

# 2) 把收件箱里对应的 member 也删掉
#    ⚠️ 只删 MySQL 不删 Redis 也「能用」—— 读侧的 if bid in by_id 会静默跳过它们。
#    那正是 4.4 里那条兜底的实际用途，但别拿它当清理手段。
redis-cli -a <密码> ZREM blog:inbox:8 8 9 10 11 12 13
redis-cli -a <密码> ZREM blog:inbox:9 8 9 10 11 12 13
```

---

## 7. 面试 / 简历怎么讲

### 7.1 讲「推 vs 拉」的取舍，而不是「我用了 ZSet」

- 关注流是典型的**读极多、写极少** → 把「合并 + 排序」的代价从读端挪到写端。
- 拉模式（DB join）每次打开都要现算，而且 `LIMIT 20` **并不能让排序变小**：
  数据库得先找出「我关注的所有人的所有笔记」再排。收件箱是**预计算好的有序结果**，
  读只有 `O(log N + 20)`。
- **主动说出推模式的代价**（这一步最能加分）：写放大（大 V）、内存、冗余数据要能重建、
  **新关注看不到历史**。
- 结论落在「生产上是两者结合」：DB 存关系真值，Redis 存推流结果，
  收件箱空了 / Redis 挂了就回源 DB。

### 7.2 讲清游标设计

「闭区间 + offset」为什么能同时避免重复和漏读（4.3）—— 比背 API 名字有说服力得多。

### 7.3 还能继续做的方向（都是加分项）

| 方向 | 做法 | 练到的东西 |
| --- | --- | --- |
| 推送异步化 | 复用已有的 Stream 消费者，发布只发一条消息 | Stream / 消费者组 / 幂等 |
| 未读红点 | `ZCOUNT blog:inbox:{我} (上次查看时间 +inf`，一次 O(log N) | ZSet 范围计数 |
| 收件箱裁剪 | `ZREMRANGEBYRANK blog:inbox:{我} 0 -(N+1)` 只留最近 N 条 | 防 ZSet 无限增长 |
| 关注时补历史 | 关注的那一刻把 TA 最近 N 篇塞进收件箱 | 补推模式的那个体验坑 |
| 大 V 走拉模式 | 粉丝数超过阈值就不扇出，读时回源 DB | 混合推拉 |

### 7.4 三个可以直接背下来的 Redis 判断

1. **要判重 → ZSet/Set 的「member 唯一」**（`ZADD ... NX`、`SADD` 的返回值），不要用 String 计数。
2. **要排序/分页 → ZSet 的 score**，不要用 List。
3. **要「数量」但不想把数据拉回来 → ZCOUNT**，不要 `ZRANGE` 回来看 `len()`。

