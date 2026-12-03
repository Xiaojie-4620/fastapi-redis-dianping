from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession

from config.settings import require_setting

DATABASE_URL = require_setting("DATABASE_URL")

engine = create_async_engine(
    url=DATABASE_URL
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_ = AsyncSession,
    expire_on_commit=False # 防止提交后访问属性时触发额外查询
)

async def asyncSession():
    async with AsyncSessionLocal() as session:
        try:
            yield session # 将 session 注入到路由函数中
            await session.commit() # 请求成功则自动提交事务
        except Exception:
            await session.rollback()  # 发生异常则自动回滚事务
            raise
        finally:
            await session.close() # 确保连接被安全释放回连接池