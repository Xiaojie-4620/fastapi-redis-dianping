"""
达人探店 · 笔记与评论接口

    GET  /api/blog/list?current=&size=   笔记分页列表        ✅ 已实现
    GET  /api/blog/user/{userId}         某个用户发过的笔记   ✅ 已实现（用户主页的「笔记」Tab）
    GET  /api/blog/{id}                  笔记详情            ✅ 已实现（isLiked 留了 Redis 接入点）
    GET  /api/blog/{id}/comments         评论列表（两级）     ✅ 已实现

    POST /api/blog                       发布笔记            ⬜ 待你实现
    PUT  /api/blog/like/{id}             点赞 / 取消点赞      ⬜ 待你实现
    POST /api/blog/{id}/comment          发评论 / 回复        ⬜ 待你实现

三个写操作的完整实现要点写在 crud/blog.py 里对应函数的 docstring 中
（尤其是点赞那一个，里面有 Redis 的键名设计和几个要想清楚的取舍）。

⚠️ 两个容易踩的地方：
1. **路由顺序**：`/list` 必须声明在 `/{blog_id}` 之前。FastAPI 按注册顺序匹配，
   反过来的话 `/api/blog/list` 会先撞上 `/{blog_id}`，而 blog_id 是 int，
   解析 "list" 失败直接 422。
2. **写接口的 user_id 一律来自 JWT**（Depends(get_current_user_id)），
   请求体里根本没有 user_id —— 这样谁也没法冒名发帖 / 冒名点赞。
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, UploadFile, File
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession
import config.cache as cache
import config.db as db
from crud import blog
from schemas.blog import (
    BlogCreate,
    BlogItem,
    CommentCreate,
    CreatedId,
    PageResult,
    LikesUserResult,
    FeedPage
)
from utils import result
from utils.auth import get_current_user_id
# 上传的校验和存盘逻辑抽在 utils/upload.py，和用户头像共用同一份实现
from utils.upload import UploadError, save_upload_image


blog_router = APIRouter(
    prefix="/api/blog",
    tags=["blog_ops"],
)


# ===========================================================================
# GET：已实现
# ===========================================================================
# ↓ 注意：这个必须排在 /{blog_id} 前面（原因见文件头注释）
@blog_router.get("/list")
async def get_blog_list(
    current: int = Query(1, ge=1, description="页码，从 1 开始"),
    size: int = Query(10, ge=1, le=50, description="每页条数"),
    session: AsyncSession = Depends(db.asyncSession),
    user_id: int = Depends(get_current_user_id),
    r: redis.Redis = Depends(cache.redis_client)
):
    """
    笔记分页列表（按发布时间倒序）。

    后端做了 tb_blog JOIN user（作者）LEFT JOIN tb_shop（店铺），
    所以每条记录里同时带上了作者昵称/头像和店铺名，前端不用再逐条去查。
    """
    items, total = await blog.get_blog_page(session, current, size)

    liked_ids = await blog.get_liked_blog_ids(r, user_id, [item.id for item in items])
    for item in items:
        item.is_liked = item.id in liked_ids

    return result.ok(
        PageResult[BlogItem](total=total, current=current, size=size, records=items)
    )


# 同理，字面量路径 "/user/..." 也排在 /{blog_id} 前面。
# （其实这里不会撞：/{blog_id} 只有两段，而这个是三段；
#   真正会撞的是两段的 "/user"，所以以后别加 GET /api/blog/user 这种不带 id 的路径。）
@blog_router.get("/user/{user_id}")
async def get_user_blog_list(
    user_id: Annotated[int, Path(description="作者的用户 id")],
    current: int = Query(1, ge=1, description="页码，从 1 开始"),
    size: int = Query(10, ge=1, le=50, description="每页条数"),
    session: AsyncSession = Depends(db.asyncSession),
    current_user_id: int = Depends(get_current_user_id),
    r: redis.Redis = Depends(cache.redis_client),
):
    """
    某个用户发过的笔记（用户主页的「笔记」Tab）。

    和 /list 的区别只有两点：多一个 user_id 过滤、排序改成按发布时间倒序。

    1. **作者不存在 / 没发过笔记，都返回空列表，不返回 404** ——
       主页头部会先调 GET /api/user/{userId} 查一次人，查不到那边已经 404 了；
       这里再 404 一次没有意义。而且对前端来说「这个人没有笔记」和「查不到人」
       是同一种展示（空态），多一个错误分支反而要在前端多写一段。
    2. **is_liked 要和 /list 一样批量补上**，否则主页上卡片的心形永远是灰的 ——
       详情页那种「进去才查」的写法在这里不适用，一页十几张卡片逐个查就是 N+1。

    ⚠️ 注意两个用户 id 的名字：`user_id` 是**被看的那个作者**，
    `current_user_id` 是**当前登录的人**（判 is_liked 用）。
    点赞那块踩过坑：两个概念共用一个变量名，改一处漏一处，接口直接 500。
    """
    items, total = await blog.get_blog_page_by_user(session, user_id, current, size)

    liked_ids = await blog.get_liked_blog_ids(
        r, current_user_id, [item.id for item in items]
    )
    for item in items:
        item.is_liked = item.id in liked_ids

    return result.ok(
        PageResult[BlogItem](total=total, current=current, size=size, records=items)
    )

"""
因为路由匹配是按注册顺序、第一个匹配上的就赢，
而 /api/blog/{blog_id} 编译出来的正则根本不是「数字」：
    ^/api/blog/(?P<blog_id>[^/]+)$
    匹配 /api/blog/6     -> ✓ 命中  blog_id='6'
    匹配 /api/blog/feed  -> ✓ 命中  blog_id='feed'      ← 它就是匹配上了
所以，要把@blog_router.get("/feed") 挪到 /{blog_id} 前面
"""

@blog_router.get("/feed")
async def get_feed_blog(
    user_id: Annotated[int, Depends(get_current_user_id)],
    session: Annotated[AsyncSession, Depends(db.asyncSession)],
    r: Annotated[redis.Redis, Depends(cache.redis_client)],
    last_time: Annotated[float | None, Query(alias="lastTime", description="上一页返回的 minTime；不传=从最新的开始")] = None,
    offset: Annotated[int, Query(ge=0, description="上一页返回的offset；首页返回0")] = 0,
    size: Annotated[int, Query(ge=1, le=12, description="每一页多少个博客")] = 10,
):
    """
    关注流：我关注的人发过的笔记（Redis 收件箱）。
    身份只认 token —— 收件箱是「谁的」，由 token 里的 userId 决定，请求里没有这个参数。
    """
    items, minTime, new_offset = await blog.get_feed_blog_page(
        r, session, user_id, last_time, offset, size
    )

    liked_ids = await blog.get_liked_blog_ids(r, user_id, [item.id for item in items])
    for item in items:
        item.is_liked = item.id in liked_ids

    return result.ok(
        FeedPage(records=items, minTime=minTime, offset=new_offset)
    )

@blog_router.get("/{blog_id}")
async def get_blog_detail(
    blog_id: Annotated[int, Path(description="笔记 id")],
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client),
):
    """
    笔记详情。

    isLiked 目前固定返回 False：真正的判重在 Redis 的 Set 里（blog:liked:{blog_id}）。
    等你把 crud/blog.py::toggle_blog_like 实现出来，把下面的 is_liked 换成真实查询即可，
    前端一行都不用改。

    依赖登录（因为要判「当前用户点没点过赞」）。如果以后想让未登录也能看详情，
    需要一个「可选登录」的依赖 —— utils/auth.py 现在没有，得自己加一个
    （提示：把 HTTPBearer(auto_error=False) 那套拿出来，取不到用户就返回 None）。
    """
    row = await blog.get_blog_by_id(session, blog_id)
    if not row:
        return result.fail(404, "笔记不存在或已删除")

    blog_row, author, shop = row

    is_liked = await blog.is_blog_liked(r, blog_id, user_id)
    is_followed = await blog.is_following(session, user_id, blog_row.user_id)

    return result.ok(BlogItem.from_join(blog_row, author, shop, is_liked=is_liked, is_followed=is_followed))


@blog_router.get("/{blog_id}/comments")
async def get_blog_comments(
    blog_id: Annotated[int, Path(description="笔记 id")],
    session: AsyncSession = Depends(db.asyncSession),
):
    """
    评论列表（两级）。

    返回一级评论数组，每条一级评论的 replies 里是它的回复。
    只返回 status = 0 的（被举报 / 禁止查看的不会返回）。
    """
    comments = await blog.get_comments(session, blog_id)
    return result.ok(comments)

# ===========================================================================
# 写操作：待你实现
#
# 三个函数的参数已经全部注入好了（当前用户、session、redis 客户端），
# 你只要把 return 那一行换成调用 crud 的两行就行。逻辑写在 crud/blog.py 里。
# 现在统一返回 501 + 一句说明，前端会把这句 detail 直接显示给用户，
# 所以点到这些按钮时不会是白屏，而是明确告诉你「还没实现」。
# ===========================================================================
@blog_router.post("/publish")
async def publish_blog(
    payload: BlogCreate,
    user_id: int = Depends(get_current_user_id),
    r: redis.Redis = Depends(cache.redis_client),
    session: AsyncSession = Depends(db.asyncSession),
):
    """
    ⬜ 发布笔记 —— 待实现。

    改法（把下面 return 换成两行）：
        new_id = await blog.create_blog(session, user_id, payload)
        return result.ok(CreatedId(id=new_id))

    注意 payload.images 是数组，入库前要 join 成逗号串 —— 这一步在
    crud/blog.py::create_blog 里做，docstring 里列了 6 个要点。
    """
    new_id = await blog.create_blog(r, session, user_id, payload)
    return result.ok(CreatedId(id=new_id))
    # return result.fail(501, "发布笔记接口还没实现（POST /api/blog/publish）")


@blog_router.put("/like/{blog_id}")
async def toggle_blog_like(
    blog_id: Annotated[int, Path(description="笔记 id")],
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client),
):
    """
    ⬜ 点赞 / 取消点赞（同一个接口做切换）—— 待实现。

    改法（把下面 return 换成两行）：
        res = await blog.toggle_blog_like(r, session, blog_id, user_id)
        return result.ok(res)

    r（Redis 客户端）和 session 都已经注入好了，直接用。
    这个函数是整个达人探店里唯一需要动 Redis 的，crud/blog.py 里对应函数的
    docstring 写了建议的键名（Set 判重 + ZSet 排行）和 4 个要想清楚的取舍。

    ⚠️ 做完之后记得回头把 GET /{blog_id} 里的 is_liked 也接上，
    否则详情页会一直显示「没点过赞」。
    """
    resp = await blog.toggle_blog_like(r, session, blog_id, user_id)
    if resp is None:
        return result.fail(404, "笔记不存在或已删除")
    return result.ok(resp)


@blog_router.post("/{blog_id}/comment")
async def publish_comment(
    payload: CommentCreate,
    blog_id: Annotated[int, Path(description="笔记 id")],
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
):
    """
    ⬜ 发评论 / 回复 —— 待实现。

    改法（把下面 return 换成两行）：
        new_id = await blog.create_comment(session, blog_id, user_id, payload)
        return result.ok(CreatedId(id=new_id))

    参数约定：一级评论 payload.parent_id / answer_id 都是 0；
    回复则分别是「所属一级评论 id」和「被回复的那条评论 id」。
    crud/blog.py::create_comment 的 docstring 里列了 6 个要点，其中
    「tb_blog.comments 要 +1」和「parent_id 目标要校验」最容易漏。
    """
    return result.fail(501, "发评论接口还没实现（POST /api/blog/{id}/comment）")


@blog_router.post("/upload")
async def upload_image(
    file: UploadFile = File(..., description="图片文件"),
    user_id: int = Depends(get_current_user_id),
):
    """上传一张笔记配图，返回可以直接放进 <img src> 的地址"""
    try:
        url = await save_upload_image(file)
    except UploadError as e:
        return result.fail(400, e.message)
    return result.ok({"url": url})


@blog_router.get("/likes/{blog_id}")
async def get_liked_blogs(
    blog_id: Annotated[int, Path(description="笔记 id")],
    db: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client),
):
    resp = await blog.list_blog_likes(r, db, blog_id)

    return result.ok(resp)