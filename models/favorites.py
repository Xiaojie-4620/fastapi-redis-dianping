from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import Integer, DateTime, ForeignKey, UniqueConstraint, Index
from datetime import datetime
from models.news import News
from models.users import User

class Base(DeclarativeBase):
    pass

class Favorite(Base):
    __tablename__ = "favorite"

    __table_args__ = (
        # 当前用户只能收藏当前新闻一次
        UniqueConstraint("user_id", "news_id", name = "user_news_unique"),
        Index('fk_favorite_user_idx', 'user_id'),
        Index('fk_favorite_news_idx', 'news_id')
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="id"
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(User.id),
        unique=True,
        nullable=False,
        comment="用户id"
    )

    news_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(News.id),
        unique=True,
        nullable=False,
        comment="新闻id"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now(),
        comment="收藏时间"
    )

    def __repr__(self):
        return f"<favorite: id=({self.id}), user_id=({self.user_id}), news_id=({self.news_id}), created_at=({self.created_at})>"
