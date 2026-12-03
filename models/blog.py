"""
达人探店领域的 ORM 模型：店铺类型 / 店铺 / 笔记 / 评论 / 关注

对应 sql/04_blog_shop.sql 建出来的 5 张表：
    tb_shop_type      店铺类型
    tb_shop           店铺
    tb_blog           探店笔记
    tb_blog_comments  笔记评论（两级：一级评论 + 回复）
    tb_follow         关注关系（这一版用不到，为后面「关注的人的 feed」先映射着）

两点说明：
1. 表已经由 sql/04_blog_shop.sql 建好了，ORM 不负责建表，所以这里不声明 unsigned
   之类的 MySQL 特有属性 —— 那些只影响 create_all 生成的 DDL，对读写没有意义。
2. tb_blog_comments 的两级关系（parent_id 指向一级评论）不用 relationship 表达，
   而是在 crud/blog.py::get_comments 里手工组装成嵌套结构 ——
   自引用 relationship 在这里只会让查询变复杂（容易触发懒加载 N+1）。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, Double, Index, Integer, SmallInteger, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ShopType(Base):
    """店铺类型（tb_shop_type）"""

    __tablename__ = "tb_shop_type"
    __table_args__ = ({"comment": "店铺类型表"},)

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True, comment="主键"
    )
    name: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, comment="类型名称"
    )
    icon: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="图标"
    )
    sort: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, comment="排序，小的在前"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    def __repr__(self) -> str:
        return f"<ShopType(id={self.id}, name='{self.name}')>"


class Shop(Base):
    """店铺（tb_shop）"""

    __tablename__ = "tb_shop"
    __table_args__ = (
        Index("idx_shop_type", "type_id"),
        {"comment": "店铺表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True, comment="主键"
    )
    name: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="商铺名称"
    )
    type_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="商铺类型的id"
    )
    images: Mapped[str] = mapped_column(
        String(1024), nullable=False, comment="商铺图片，多个以逗号隔开"
    )
    area: Mapped[Optional[str]] = mapped_column(
        String(128), nullable=True, comment="商圈，例如陆家嘴"
    )
    address: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="地址"
    )
    # 经纬度：做「附近店铺」（Redis GEO）时就是靠这两列 GEOADD
    x: Mapped[float] = mapped_column(Double, nullable=False, comment="经度")
    y: Mapped[float] = mapped_column(Double, nullable=False, comment="纬度")
    avg_price: Mapped[Optional[int]] = mapped_column(
        BigInteger, nullable=True, comment="人均价格，单位是【元】（注意不是分）"
    )
    sold: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), comment="销量"
    )
    comments: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), comment="评论数量"
    )
    score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="评分，1~5 分，乘 10 保存（37 表示 3.7 分）",
    )
    open_hours: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, comment="营业时间，例如 10:00-22:00"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    def __repr__(self) -> str:
        return f"<Shop(id={self.id}, name='{self.name}', type_id={self.type_id})>"


class Blog(Base):
    """探店笔记（tb_blog）"""

    __tablename__ = "tb_blog"
    __table_args__ = (
        Index("idx_blog_shop", "shop_id"),
        Index("idx_blog_user", "user_id"),
        Index("idx_blog_create_time", "create_time"),
        {"comment": "探店笔记表"},
    )

    # id 是数据库自增 —— 这一点和 tb_voucher_order 不同，
    # 订单号要全局唯一所以用 Redis 的全局 ID 生成器，笔记不需要。
    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True, comment="主键"
    )
    shop_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="关联 tb_shop.id"
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="作者，关联 user.id（从 JWT 取）"
    )
    title: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="标题"
    )
    images: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        comment="探店照片，最多 9 张，多张以逗号隔开（接口层是数组，入库前 join）",
    )
    content: Mapped[str] = mapped_column(
        String(2048), nullable=False, comment="探店的文字描述"
    )
    liked: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="点赞总数。真正的判重在 Redis 的 Set 里，这里只是冗余总数",
    )
    comments: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="评论总数。显式写 0，不要依赖 NULL 默认值",
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    def __repr__(self) -> str:
        return f"<Blog(id={self.id}, title='{self.title}', user_id={self.user_id})>"


class BlogComment(Base):
    """笔记评论（tb_blog_comments）"""

    __tablename__ = "tb_blog_comments"
    __table_args__ = (
        Index("idx_comment_blog", "blog_id"),
        Index("idx_comment_parent", "parent_id"),
        {"comment": "探店笔记评论表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True, comment="主键"
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="评论人，关联 user.id（从 JWT 取）"
    )
    blog_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="关联 tb_blog.id"
    )
    # 两个都是 NOT NULL DEFAULT 0：一级评论填 0，不要留空
    parent_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="所属一级评论的 id；一级评论填 0",
    )
    answer_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="被回复的那条评论 id；一级评论填 0",
    )
    content: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="回复的内容"
    )
    liked: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), comment="点赞数"
    )
    status: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="状态：0 正常，1 被举报，2 禁止查看",
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    def __repr__(self) -> str:
        return (
            f"<BlogComment(id={self.id}, blog_id={self.blog_id}, "
            f"parent_id={self.parent_id})>"
        )


class Follow(Base):
    """关注关系（tb_follow）

    这一版用不到，先映射着 —— 做「关注的人的笔记 feed」时直接用它，
    不用再回来加模型。表上有 (user_id, follow_user_id) 唯一键，重复关注会被库挡下。
    """

    __tablename__ = "tb_follow"
    __table_args__ = (
        Index("uk_user_follow", "user_id", "follow_user_id", unique=True),
        {"comment": "关注表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True, comment="主键"
    )
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="谁")
    follow_user_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="关注了谁"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )

    def __repr__(self) -> str:
        return f"<Follow(user_id={self.user_id}, follow_user_id={self.follow_user_id})>"
