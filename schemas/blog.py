"""
达人探店相关的 Pydantic 模型（前后端契约定义的唯一处）

命名约定与 schemas/voucher.py 一致：Python 侧 snake_case，对外输出 camelCase（Field(alias=...)）。
前端 voucher-web/src/types/note.ts 与本文件一一对应。

和 tb_blog 的两个字段映射要点：
    images  库里是逗号拼接的 varchar(2048)，对外统一成 list[str]（见 BlogItem.split_images）
    liked   tb_blog.liked 只是冗余总数；「当前用户点没点过赞」要靠 Redis 的 Set，见 is_liked
"""
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

# PageResult 是项目里通用的分页结构，定义在 schemas/voucher.py。
# 复用同一个类，避免出现两份含义相同的分页定义
# （前端也是这么做的：types/note.ts 直接复用 types/voucher.ts 的 PageResult）。
from schemas.voucher import PageResult

__all__ = [
    "PageResult",
    "ShopTypeItem",
    "ShopItem",
    "BlogItem",
    "CommentItem",
    "CreatedId",
    "LikeResult",
    "BlogCreate",
    "CommentCreate",
    "FollowResult",
    "LikesUserResult",
    "FollowUserResult"
]


# ---------------------------------------------------------------------------
# 店铺
# ---------------------------------------------------------------------------
class ShopTypeItem(BaseModel):
    """店铺类型（tb_shop_type）"""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    name: Optional[str] = None
    sort: Optional[int] = None


class ShopItem(BaseModel):
    """店铺（tb_shop）—— 发布笔记时的店铺选择器用它"""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    name: str
    type_id: int = Field(alias="typeId")
    area: Optional[str] = None
    address: Optional[str] = None
    # ⚠️ 单位是【元】，和本项目其它金额字段（pay_value 那种「分」）不一样
    avg_price: Optional[int] = Field(None, alias="avgPrice")
    # 乘 10 保存：49 表示 4.9 分，前端展示时除以 10
    score: Optional[int] = None
    open_hours: Optional[str] = Field(None, alias="openHours")


# ---------------------------------------------------------------------------
# 笔记
# ---------------------------------------------------------------------------
class BlogItem(BaseModel):
    """笔记（列表项与详情通用）—— 对应前端 types/note.ts::NoteRecord

    由 tb_blog JOIN user（作者）LEFT JOIN tb_shop（店铺）组装而来。
    """

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    shop_id: int = Field(alias="shopId")
    shop_name: str = Field("", alias="shopName", description="联表带出：tb_shop.name")
    user_id: int = Field(alias="userId", description="作者 id")
    account: str = Field("", description="联表带出：user.account")
    nickname: str = Field("", description="联表带出：user.nickname")
    avatar: Optional[str] = None
    title: str
    content: str
    images: list[str] = Field(default_factory=list, description="库里是逗号串，对外是数组")
    liked: int = 0
    comments: int = 0
    create_time: Optional[datetime] = Field(None, alias="createTime")
    # 当前登录用户是否点过赞。
    # 真正的判重在 Redis 的 Set 里（见 crud/blog.py::toggle_blog_like 的说明），
    # 点赞还没实现之前，这里一律 False；做好之后换成真实查询结果，前端不用改。
    is_liked: bool = Field(False, alias="isLiked")
    is_followed: bool = Field(False, alias="isFollowed")

    @field_validator("images", mode="before")
    @classmethod
    def split_images(cls, value: Any) -> list[str]:
        """把库里逗号拼接的字符串拆成数组。

        mode="before" 让它在类型校验之前执行，所以既能吃下 "a.jpg,b.jpg" 这种字符串
        （直接 model_validate(ORM 对象) 时就是这种），也能吃下已经是 list 的情况
        （以后从 Redis 缓存里反序列化出来时会是 list）。
        """
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return list(value)

    @classmethod
    def from_join(cls, blog, author, shop, is_liked: bool = False, is_followed: bool = False) -> "BlogItem":
        """把联表查出来的三行对象拼成一个响应对象

        对应 crud/blog.py 的 select(Blog, User, Shop)。
        作者与店铺都做了兜底：作者被软删过、店铺被删掉时，笔记本身还要能正常展示出来。
        """
        return cls(
            id=blog.id,
            shop_id=blog.shop_id,
            shop_name=shop.name if shop else "",
            user_id=blog.user_id,
            account=author.account if author else "",
            nickname=(author.nickname or author.account) if author else "已注销用户",
            avatar=author.avatar if author else None,
            title=blog.title,
            content=blog.content,
            images=blog.images,
            liked=blog.liked or 0,
            comments=blog.comments or 0,
            create_time=blog.create_time,
            is_liked=is_liked,
            is_followed=is_followed,
        ) # type:ignore


class CommentItem(BaseModel):
    """笔记评论 —— 对应前端 types/note.ts::CommentItem

    只做两级：
        一级评论  parent_id = 0，它的回复放在 replies 里
        回复      parent_id = 所属一级评论的 id
    replies 不是数据库结构，是 crud/blog.py::get_comments 组装出来的。
    """

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    user_id: int = Field(alias="userId")
    nickname: str = ""
    avatar: Optional[str] = None
    content: str
    liked: int = 0
    create_time: Optional[datetime] = Field(None, alias="createTime")
    parent_id: int = Field(0, alias="parentId", description="一级评论为 0")
    answer_id: int = Field(0, alias="answerId", description="回复的目标评论 id，一级评论为 0")
    answer_nickname: Optional[str] = Field(
        None, alias="answerNickname", description="回复的是谁（前端显示「回复 xxx」）"
    )
    # 只有一级评论会用到；回复的 replies 恒为空数组
    replies: list["CommentItem"] = Field(default_factory=list)

    @classmethod
    def from_join(
        cls,
        comment,
        author,
        answer_nickname: Optional[str] = None,
        replies: Optional[list["CommentItem"]] = None,
    ) -> "CommentItem":
        """把 (评论行, 作者) 拼成一个响应对象"""
        return cls(
            id=comment.id,
            user_id=comment.user_id,
            nickname=(author.nickname or author.account) if author else "已注销用户",
            avatar=author.avatar if author else None,
            content=comment.content,
            liked=comment.liked or 0,
            create_time=comment.create_time,
            parent_id=comment.parent_id,
            answer_id=comment.answer_id,
            answer_nickname=answer_nickname,
            replies=replies or [],
        ) # type:ignore


# ---------------------------------------------------------------------------
# 写操作的请求体 / 响应体（接口骨架已经引用了它们，你只需要写逻辑）
# ---------------------------------------------------------------------------
class BlogCreate(BaseModel):
    """发布笔记请求体 —— POST /api/blog，对应前端 types/note.ts::PublishNotePayload

    ⚠️ 这里**没有 user_id**：作者必须由路由从 JWT 里解出来，
    否则任何人都能冒名发笔记。前端也没法传。
    """

    model_config = ConfigDict(populate_by_name=True)

    shop_id: int = Field(..., alias="shopId", description="关联 tb_shop.id")
    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1, max_length=2048, description="库是 varchar(2048)")
    images: list[str] = Field(
        ..., min_length=1, max_length=9, description="最多 9 张；入库前要 join 成逗号串"
    )

    @field_validator("images")
    @classmethod
    def normalize_images(cls, value: list[str]) -> list[str]:
        """去掉空白项后重新校验条数。

        先做 min_length/max_length 会被空字符串干扰（[""] 看起来是 1 条），
        所以这里清一遍再判断，报错信息也更清楚。
        """
        cleaned = [item.strip() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("至少要有 1 张图片")
        if len(cleaned) > 9:
            raise ValueError("最多 9 张图片")
        return cleaned


class CommentCreate(BaseModel):
    """发评论 / 回复请求体 —— POST /api/blog/{id}/comment

    一级评论：parent_id 和 answer_id 都传 0（前端会显式传 0）。
    回复：parent_id = 所属一级评论 id，answer_id = 被回复的那条评论 id。
    """

    model_config = ConfigDict(populate_by_name=True)

    content: str = Field(..., min_length=1, max_length=255, description="库是 varchar(255)")
    parent_id: int = Field(0, alias="parentId", description="一级评论传 0")
    answer_id: int = Field(0, alias="answerId", description="一级评论传 0")


class CreatedId(BaseModel):
    """新建资源成功的返回 —— 前端从 data.id 取新 id

    发布笔记（POST /api/blog）和发评论（POST /api/blog/{id}/comment）
    两个接口的响应体都是 { id }，所以共用一个模型。
    """

    model_config = ConfigDict(populate_by_name=True)

    id: int


class LikeResult(BaseModel):
    """点赞 / 取消点赞的结果 —— PUT /api/blog/like/{id}

    直接返回**操作后的状态**，而不是让前端自己 ±1：
    并发下前端猜数字必错，以服务端返回为准。
    """

    model_config = ConfigDict(populate_by_name=True)

    is_liked: bool = Field(..., alias="isLiked", description="操作后是否已点赞")
    liked: int = Field(..., description="操作后的点赞总数")

class FollowResult(BaseModel):
    """关注 / 取消关注的结果 —— PUT /api/follow/{id}"""

    model_config = ConfigDict(populate_by_name=True)

    is_followed: bool = Field(..., alias="isFollowed", description="操作后是否已关注")


class LikesUserResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    user_id: int = Field(..., alias="userId")
    nickname: str
    avatar: Optional[str] = None

class FollowUserResult(BaseModel):
    """ 共同关注里的人 """

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    user_id: int = Field(..., alias="userId")
    nickname: str
    avatar: Optional[str] = None

class FeedPage(BaseModel):
    """关注流的一页

    和 PageResult **不是**一个东西，别混：收件箱是 Redis 的 ZSet，
    翻页靠游标（minTime + offset），**没有 total 这个概念**。
    前端拿到 minTime 为 null（或本页没取满）就知道到底了。
    """
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    records: list[BlogItem]
    min_time: Optional[float | None] = Field(None, alias="minTime", description="下一页游标：本页最后一条的 score")
    offset: int = Field(0, description="下一页要跳过几条 score == minTime 的记录")


class ShopWithDistance(ShopItem):
    """附近店铺：在 ShopItem 基础上多一个距离字段"""
    distance: Optional[float] = None   # 单位 km，由 GEOSEARCH 算出