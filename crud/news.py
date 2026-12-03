from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models.news import News, Category

async def get_news_by_id(
        id: int,
        db: AsyncSession
):
    stmt = select(News).where(News.id == id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def get_category(
        db: AsyncSession
):
    stmt = select(Category.id, Category.name)
    result = await db.execute(stmt)
    return result.mappings().all() # result.scalars().all()这个只会读取第一行的内容, 使用 mappings.all() 转换为字典列表