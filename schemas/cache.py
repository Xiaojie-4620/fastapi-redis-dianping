from pydantic import BaseModel
from schemas.news import NewsItems, CategoryItems

class RedisNewsData(BaseModel):
    data: CategoryItems
    expire_time: int # 逻辑过期时间戳 （Unix Timestamp）