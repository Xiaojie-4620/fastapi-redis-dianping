"""
达人探店相关的数据库操作。

现状：
    ✅ 所有 GET 查询（店铺类型 / 店铺列表 / 笔记分页 / 笔记详情 / 评论列表）都已实现。
    ⬜ 三个写操作只留了骨架，等你自己补 —— 它们的 docstring 里写清了要做的事。
       其中 toggle_blog_like 是这一整块里**唯一需要动 Redis**的，里面给了键名设计建议。
"""
from typing import Optional
from fastapi.encoders import jsonable_encoder
import redis.asyncio as redis
from sqlalchemy import func, select, update
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession
import time
from config import redis_constant
from models.blog import Blog, BlogComment, Follow, Shop, ShopType
from models.users import User
from schemas.blog import (
    BlogCreate,
    BlogItem,
    CommentCreate,
    CommentItem,
    LikeResult,
    ShopItem,
    ShopTypeItem,
    LikesUserResult,
    FollowUserResult,
    ShopWithDistance
)


# ===========================================================================
# 店铺（已实现）
# ===========================================================================
async def get_shop_types(db: AsyncSession) -> list[ShopTypeItem]:
    """店铺类型列表，按 sort 升序 —— GET /api/shop/types"""
    stmt = select(ShopType).order_by(ShopType.sort.asc(), ShopType.id.asc())
    rows = (await db.execute(stmt)).scalars().all()
    return [ShopTypeItem.model_validate(row) for row in rows]


async def get_shop_list(db: AsyncSession, type_id: Optional[int] = None) -> list[ShopItem]:
    """店铺列表，可按类型过滤 —— GET /api/shop/list?typeId=

    发布笔记的店铺选择器用它。种子数据只有 14 家，先不分页；
    以后店铺上百了再加 current/size，前端的组件本身不用改。
    """
    stmt = select(Shop)
    if type_id:
        stmt = stmt.where(Shop.type_id == type_id)
    stmt = stmt.order_by(Shop.id.asc())

    rows = (await db.execute(stmt)).scalars().all()
    return [ShopItem.model_validate(row) for row in rows]

# ===========================================================================
# 笔记（已实现）
# ===========================================================================
async def get_blog_page(
    db: AsyncSession, current: int = 1, size: int = 10
) -> tuple[list[BlogItem], int]:
    """
    笔记分页列表 —— GET /api/blog/list

    SQL 等价于：
        SELECT b.*, u.*, s.*
        FROM tb_blog b
            JOIN      user     u ON u.id = b.user_id
            LEFT JOIN tb_shop  s ON s.id = b.shop_id
        ORDER BY b.create_time DESC, b.id DESC
        LIMIT :size OFFSET :offset

    1. 作者用 JOIN（作者不会没有），店铺用 **LEFT JOIN** ——
       tb_blog 没有外键，shop_id 指向一个被删掉的店是可能的，
       这时笔记不该从列表里整条消失，只是店铺名显示为空。
    2. 一次 JOIN 把作者、店铺全取回来，避免逐条再查（N+1）。

    返回 (当前页的笔记列表, 总条数)
    """
    stmt = (
        select(Blog, User, Shop)
        .join(User, User.id == Blog.user_id)
        .outerjoin(Shop, Shop.id == Blog.shop_id)
        .order_by(Blog.liked.desc(), Blog.id.desc())
        .limit(size)
        .offset((current - 1) * size)
    )
    rows = (await db.execute(stmt)).all()

    # 总条数单独 count：列表没有过滤条件，直接 count tb_blog 即可
    total = (await db.execute(select(func.count()).select_from(Blog))).scalar_one()

    items = [BlogItem.from_join(blog, author, shop) for blog, author, shop in rows]
    return items, total


async def get_blog_page_by_user(
    db: AsyncSession, author_id: int, current: int = 1, size: int = 10
) -> tuple[list[BlogItem], int]:
    """
    某个用户发过的笔记 —— GET /api/blog/user/{user_id}（用户主页的「笔记」Tab）

    和 get_blog_page 只差两件事：多一个 WHERE，排序改成**按发布时间倒序**
    （主 feed 是按点赞数排的，主页不跟它走 —— 主页要的是「TA 最近发了什么」）。

    ⚠️ **where 写成一个变量，列表和 count 各用一次**。这类「在原查询上加条件」的
    查询最容易漏的就是 count：漏了不报错，只是分页信息全错 ——
    接口会告诉你「共 87 条」，实际只有 3 条，前端的 hasMore 永远为真，
    一直显示「加载更多」，点进去却是空页。抽成变量是为了让两处条件在物理上挨着，
    以后改条件时一眼能看到要改两个地方。

    参数名用 author_id 而不是 user_id：这个函数里其实有两个「用户」的概念
    （作者 / 当前登录用户），当初点赞那边就是因为复用了同一个变量名，
    调参数时改了一处漏了另一处。名字取得不一样，这种错就写不出来。

    返回 (当前页的笔记列表, 该用户的笔记总数)
    """
    where = Blog.user_id == author_id

    stmt = (
        select(Blog, User, Shop)
        .join(User, User.id == Blog.user_id)
        .outerjoin(Shop, Shop.id == Blog.shop_id)
        .where(where)
        .order_by(Blog.create_time.desc(), Blog.id.desc())
        .limit(size)
        .offset((current - 1) * size)
    )
    rows = (await db.execute(stmt)).all()

    total = (
        await db.execute(select(func.count()).select_from(Blog).where(where))
    ).scalar_one()

    items = [BlogItem.from_join(blog_row, author, shop) for blog_row, author, shop in rows]
    return items, total


async def get_blog_likes(db: AsyncSession, blog_id: int) -> int:
    """笔记点赞数 —— GET /api/blog/like/{id}"""
    stmt = select(Blog.liked).where(Blog.id == blog_id)
    return (await db.execute(stmt)).scalar_one_or_none() or 0

async def get_liked_blog_ids(
        r: redis.Redis,
        user_id: int,
        blog_ids: list[int]
    ) -> set[int]:
    """ 批量判断当前用户点过赞的博客的 blog_id 集合 """
    if not blog_ids:
        return set()
    
    pipe = r.pipeline(transaction=False)
    for blog_id in blog_ids:
        # pipe.sismember(redis_constant.BLOG_LIKE_PREFIX + str(blog_id), user_id) # type:ignore
        pipe.zscore(redis_constant.BLOG_LIKE_PREFIX + str(blog_id), user_id)

    scores = await pipe.execute()
    # return {blog_id for blog_id, liked in zip(blog_ids, flags) if liked}
    return {blog_id for blog_id, score in zip(blog_ids, scores) if score is not None}

async def get_blog_by_id(db: AsyncSession, blog_id: int):
    """笔记详情 —— GET /api/blog/{id}

    返回 SQLAlchemy 的 Row 元组 (Blog, User, Shop)，查不到返回 None。
    """
    stmt = (
        select(Blog, User, Shop)
        .join(User, User.id == Blog.user_id)
        .outerjoin(Shop, Shop.id == Blog.shop_id)
        .where(Blog.id == blog_id)
    )
    return (await db.execute(stmt)).first()


async def list_blog_likes(
        r: redis.Redis, 
        db: AsyncSession, 
        blog_id: int
    ):
    """找出前 5 个点赞的用户，返回 [(user_id, nickname, avatar), ...]"""
    # 1. 先查当前笔记最先点赞的前 5 个用户
    raw_idx = await r.zrange(redis_constant.BLOG_LIKE_PREFIX + str(blog_id), 0, 4)
    # 2. 解析出用户的id
    user_ids = [int(uid) for uid in raw_idx] # type: ignore

    if not user_ids:
        return []
    # 3. 再查这些用户的昵称和头像----把 user_ids 作为一个集合，用 SQLAlchemy 的 in_() 操作符一次性查出来
    stmt = (select(User.id.label("user_id"), User.avatar, User.nickname)
            .where(User.id.in_(user_ids), User.deleted_at.is_(None))
            # .order_by(func.field(User.id, *user_ids))  MySQL 有一个特殊函数 FIELD()，可以按给定的值列表顺序排序
        )
    rows = (await db.execute(stmt)).all()

    by_id = {item.user_id: item for item in rows}
    ordered = [by_id[uid] for uid in user_ids if uid in by_id]
    return [LikesUserResult.model_validate(data) for data in ordered]

async def is_following(db: AsyncSession, user_id: int, target_user_id: int) -> bool:
    """
    判断当前用户是否关注了其他用户
    """
    stmt = (
        select(Follow.id)
        .where(Follow.user_id == user_id, Follow.follow_user_id == target_user_id)
        .limit(1)
    )

    return await db.scalar(stmt) is not None

async def follow_commons(
        user_id: int, 
        target_user_id: int,
        db: AsyncSession, 
    ):
    """ 
    共同关注 我和 target_id 都关注了的人
    
    等价 SQL：
        SELECT u.id, u.nickname, u.avatar
        FROM tb_follow me            -- me = 我关注的人
        JOIN tb_follow ta            -- ta = TA 关注的人
          ON ta.follow_user_id = me.follow_user_id     -- 两边关注的是同一个人 → 交集
        JOIN user u ON u.id = me.follow_user_id
        WHERE me.user_id = :my_id AND ta.user_id = :target_id AND u.deleted_at IS NULL
        ORDER BY me.create_time DESC
    """
    me = aliased(Follow)
    ta = aliased(Follow)
    stmt = (
        select(User.id.label("user_id"), User.nickname, User.avatar)
        .select_from(me)
        .join(ta, ta.follow_user_id == me.follow_user_id)
        .join(User, User.id == me.follow_user_id)
        .where(
            me.user_id == user_id,
            ta.user_id == target_user_id,
            User.deleted_at.is_(None)
        )
    )

    rows = (await db.execute(stmt)).all()
    # items = []
    # for row in rows:
    #     items.append({"user_id": row[0], "nickname": row[1], "avatar": row[2]})
    return [FollowUserResult.model_validate(item) for item in rows]

async def is_blog_liked(r: redis.Redis, blog_id: int, user_id: int) -> bool:
    """判断当前用户是否点过赞"""
    key = redis_constant.BLOG_LIKE_PREFIX + str(blog_id)
    # return await r.sismember(key, user_id) # type:ignore
    return await r.zscore(key, user_id) is not None

async def get_comments(db: AsyncSession, blog_id: int) -> list[CommentItem]:
    """
    评论列表（两级）—— GET /api/blog/{id}/comments

    SQL 等价于：
        SELECT c.*, u.*
        FROM tb_blog_comments c
            JOIN user u ON u.id = c.user_id
        WHERE c.blog_id = :blog_id AND c.status = 0
        ORDER BY c.create_time ASC, c.id ASC

    为什么一次查完再在内存里拼两级，而不是查两次：
    评论量小的时候两次查询反而更慢，拼接逻辑也更绕。等单篇评论上千再改成两次查。

    另外 `status = 0` 不能省 —— 被举报/禁止查看的评论要过滤掉。
    这也是为什么建表时把 status 改成了 NOT NULL DEFAULT 0：
    原来是 NULL 默认值，用 status = 0 过滤会把「没显式写 status」的正常评论也一起筛掉。
    """
    stmt = (
        select(BlogComment, User)
        .join(User, User.id == BlogComment.user_id)
        .where(BlogComment.blog_id == blog_id, BlogComment.status == 0)
        .order_by(BlogComment.create_time.asc(), BlogComment.id.asc())
    )
    rows = (await db.execute(stmt)).all()

    # 先把一级评论建好，同时记下 id -> 作者昵称，
    # 后面「回复 xxx」要用它（回复对象可能是另一条回复，所以所有评论都登记进去）
    top_level: dict[int, CommentItem] = {}
    nickname_by_id: dict[int, str] = {}
    replies_rows: list[tuple[BlogComment, User]] = []

    for comment, author in rows:
        nickname_by_id[comment.id] = (author.nickname or author.account) if author else "已注销用户"
        if comment.parent_id == 0:
            top_level[comment.id] = CommentItem.from_join(comment, author)
        else:
            replies_rows.append((comment, author))

    for comment, author in replies_rows:
        item = CommentItem.from_join(
            comment, author, answer_nickname=nickname_by_id.get(comment.answer_id)
        )
        parent = top_level.get(comment.parent_id)
        if parent is None:
            # parent_id 指向了一条不存在/已隐藏的一级评论。
            # 不把这条回复丢掉，降级成一级评论展示出来，总比数据凭空消失好。
            top_level[comment.id] = item
        else:
            parent.replies.append(item)

    return list(top_level.values())


async def get_feed_blog_page(
        r: redis.Redis,
        db: AsyncSession,
        user_id: int,
        last_time: float | None,
        offset: int = 0,
        size: int = 10
) -> tuple[list[BlogItem], float | None, int]:
    """
    关注流的一页 —— GET /api/blog/feed

    数据来自 Redis 收件箱 ZSet（blog:inbox:{我}，member = 笔记 id，score = 推送时间）。
    返回 (本页笔记列表, 下一页的 minTime, 下一页的 offset)；没有下一页时 minTime 为 None。

    翻页是**滚动分页**（游标 = 上一条的 score），不是页码分页：
    收件箱每时每刻都可能有新笔记进来，用 OFFSET 页码会让上一页的最后几条
    在下一页重复出现。这里 offset 的语义也完全不是「第几页」，见下面。
    """
    key = redis_constant.BLOG_INBOX_KEY + str(user_id)
    # 首页没有游标，max 用字符串 "+inf"（Redis 的无穷大写法）。
    max_score = last_time if last_time is not None else "+inf"
    # zrevrangebyscore(name, max, min, start, num, withscores) 
    # 从上一个分页的最小的分数开始，一直到最小的分数中选择
    raw = await r.zrevrangebyscore(key, max_score, "-inf", start=offset, num=size, withscores=True) # 得到当前页的 blog id 和 score
    if not raw: 
        return [], None, 0

    blog_ids = [int(ids) for ids, _ in raw]
    # 下一页的游标
    min_time = raw[-1][1]
    # 下一页要跳过几条：本页里 score 正好等于 min_time 的条数。
    # 为什么需要它：同一秒推送给同一个人的几篇笔记 score 完全相同，
    # 光用时间当游标 —— 闭区间会把上一页最后一条又捞一遍，开区间会把同一秒的整批跳过。
    # offset 就是用来消这个歧义的：它跳过的是「score == min_time 且已经看过的那几条」
    new_offset = sum(1 for _, score in raw if score == min_time)

    stmt = (
        select(Blog, User, Shop)
        .join(User, User.id == Blog.user_id)
        .outerjoin(Shop, Shop.id == Blog.shop_id)
        .where(Blog.id.in_(blog_ids))
    )

    rows = (await db.execute(stmt)).all()

    by_id = {
        blog.id: BlogItem.from_join(blog, author, shop)
        for blog, author, shop in rows
    } # 按照{id: Item ...} 的形式组织字典
    # 再根据原始的id顺序依次读取字典中记录的Item
    items = [by_id[bid] for bid in blog_ids if bid in by_id]

    return items, min_time, new_offset

async def get_shops_by_distance(
        db: AsyncSession,
        r: redis.Redis,
        type_id: int,
        x: float,
        y: float,
        radius_km: float = 5.0,
        count: int = 20,
) -> list[ShopWithDistance]:
    """ 
    附近店铺
    paras:
        type_id: 商家类型，
        x: 经度，
        y: 纬度
        radius_km: 范围的半径
        count: 返回的商铺个数
    """
    key = f"{redis_constant.SHOP_GEO_PREFIX}{type_id}"

    rows = await r.geosearch(
        key,
        longitude=x,
        latitude=y,
        radius=radius_km,
        unit='km',
        sort='ASC',
        count=count,
        withdist=True
    )
    # 得到一个 [["8", "0.95"], ["17", "2.31"], ...] 的rows
    if not rows:
        return []

    ids = [int(shop_id) for shop_id, _ in rows]
    dist_by_id = {int(shop_id): float(dist) for shop_id, dist in rows}

    stmt = select(Shop).where(Shop.id.in_(ids))
    shops = (await db.execute(stmt)).scalars().all()
    shop_by_id = {s.id: s for s in shops}

    # 必须按 ids 的顺序组装 —— GEOSEARCH 的顺序就是距离顺序，
    # 而 MySQL 的 IN 查询不保证返回顺序，直接遍历 shops 会让距离乱掉
    out = []
    for sid in ids:
        shop = shop_by_id[sid]
        if shop is None: # Redis 里有、MySQL 里没了的脏 id，跳过
            continue
        item = ShopWithDistance.model_validate(shop)
        item.distance = dist_by_id[sid]
        out.append(item)

    return out

# ===========================================================================
# 写操作 —— 待你实现
# ===========================================================================
async def create_blog(
    r: redis.Redis,
    db: AsyncSession, 
    user_id: int, 
    payload: BlogCreate
) -> int:
    """
    发布笔记 —— POST /api/blog

    Redis 可选】如果以后要「把新笔记推给粉丝」，推的时机就在这里
    (ZADD feed:{粉丝id} {时间戳} {blog_id})。建议等关注功能做完再加，
    现在加了没有粉丝可推，还会让这个函数变复杂。

    返回：新笔记的 id（int）
    """
    blog = Blog(
        user_id=user_id, 
        shop_id=payload.shop_id,
        title=payload.title,
        images=",".join(payload.images),
        content=payload.content,
        liked=0,
        comments=0
    )
    db.add(blog)
    await db.flush()
    # 博客发布后，推送到粉丝的收件箱
    fans_ids = (await db.execute(
        select(Follow.user_id)
        .where(Follow.follow_user_id == user_id)
        )).scalars().all()
    if not fans_ids:
        return blog.id

    pipe = r.pipeline(transaction=False)
    now = time.time()
    for fans_id in fans_ids:
        key = redis_constant.BLOG_INBOX_KEY + str(fans_id) + str()
        pipe.zadd(key, {blog.id: now}) # type:ignore

    await pipe.execute()

    return blog.id


async def toggle_blog_follow(
    db: AsyncSession, user_id: int, follow_user_id: int
):
    """ 
    切换关注状态，
    如果当前已关注则取消关注，否则关注。
    返回操作后的状态：True = 已关注，False = 已取消关注 
    """
    is_followed = await is_following(db, user_id, follow_user_id)
    if is_followed:
        # 取消关注
        stmt = (
            select(Follow)
            .where(Follow.user_id == user_id, Follow.follow_user_id == follow_user_id)
            .limit(1)
        )
        follow = (await db.execute(stmt)).scalar_one_or_none()
        if follow:
            await db.delete(follow)
    else:
        # 关注
        follow = Follow(user_id=user_id, follow_user_id=follow_user_id)
        db.add(follow)

    return not is_followed  # 返回操作后的状态：True = 已关注，False = 已取消关注

async def toggle_blog_like(
    r: redis.Redis, db: AsyncSession, blog_id: int, user_id: int
) -> LikeResult | None:
    """
    点赞 / 取消点赞（toggle）—— PUT /api/blog/like/{id}

    为什么不能只在 tb_blog 上加个字段：
    需要「一人一赞」的判重，以及「谁先赞的」的排行。加字段做不到判重（要么全表扫，
    要么给每个笔记建行），这两件事正是 Set 和 ZSet 的强项。
    """
    if await db.scalar(select(Blog.id).where(Blog.id == blog_id)) is None:
        return None

    stmt_plus = (update(Blog).where(Blog.id == blog_id).values(liked=Blog.liked + 1))
    stmt_minus = (update(Blog).where(Blog.id == blog_id, Blog.liked > 0).values(liked=Blog.liked - 1)) # 加上 Blog.liked > 0 条件，避免负数
    key = redis_constant.BLOG_LIKE_PREFIX + str(blog_id)

    # if await r.sadd(key, user_id):
    # 小优化 await r.zscore(key, user_id) is None
    if await r.zadd(key, {user_id: time.time()}, nx=True):  # type:ignore nx=True 保证已存在时不改 score、返回 0
        # 未点过赞
        await db.execute(stmt_plus)
        is_liked = True
    else:
        # 已经点过赞了，取消点赞
        await r.zrem(key, user_id)
        await db.execute(stmt_minus)
        is_liked = False

    return LikeResult(is_liked=is_liked, liked=await get_blog_likes(db, blog_id)) # type: ignore

async def create_comment(
    db: AsyncSession, blog_id: int, user_id: int, payload: CommentCreate
) -> int:
    """
    发评论 / 回复 —— POST /api/blog/{id}/comment

    ⬜ 待实现。要点：

    1. **user_id 用参数传进来的**（路由从 JWT 解的）。
    2. **parent_id / answer_id 一级评论要写 0**。模型字段有 default=0，
       但显式写出来更清楚，也不至于以后有人把 default 去掉就悄悄坏掉。
    3. **status 写 0**。表默认就是 0（我建表时改过），之所以还强调：
       你的评论列表查询用的是 `status = 0` 过滤，只要这里没写、
       而某天默认值被人改成 NULL，刚发的评论就会在列表里查不出来。
    4. **回复要校验目标**：parent_id 那条评论必须存在，且 blog_id 和当前笔记一致 ——
       否则能靠构造请求把回复挂到别的笔记下面去。
    5. **tb_blog.comments 要 +1**：
       `UPDATE tb_blog SET comments = comments + 1 WHERE id = :blog_id`。
       因为列是 NOT NULL DEFAULT 0，这条 SQL 是安全的；
       如果列是可空 NULL，这里会静默变成 NULL —— 评论数从此永远不涨。
       【可优化】把「插入评论」和「计数 +1」放进同一个事务，避免评论进去了但计数没加。
    6. 不要在这里 commit（同 create_blog）。

    返回：新评论的 id（int）
    """
    raise NotImplementedError("crud/blog.py::create_comment 还没实现")
