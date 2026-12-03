from datetime import datetime

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import DateTime, UniqueConstraint, Index, Integer, ForeignKey

from models.news import News
from models.users import User


class Base(DeclarativeBase):
    pass

class History(Base):
    __tablename__ = 'history'

    __table_args__ = (
        UniqueConstraint("user_id", "news_id", name="user_news_unqiue"),
        Index("fk_user_id", "user_id"),
        Index("fk_news_id", "news_id")
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="历史id"
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(User.id),
        # unique=True,
        nullable=False,
        comment="用户id"
    )

    news_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(News.id),
        # unique=True,
        nullable=False,
        comment="新闻id"
    )

    view_time: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now(),
        comment="浏览时间"
    )
    def __repr__(self):
            return f"<favorite: id=({self.id}), user_id=({self.user_id}), news_id=({self.news_id}), vire_time=({self.view_time})>"