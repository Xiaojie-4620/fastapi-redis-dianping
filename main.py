import asyncio
from contextlib import asynccontextmanager
import contextlib
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import redis.asyncio as redis
from config.settings import REDIS_URL
from router.blog import blog_router
from router.news import new_router
from router.shop import shop_router
from router.user import user_router
from router.follow import follow_router
from router.voucher import router
from config import lua_scripts
from worker import order_consumer


STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(exist_ok=True) # 确保 static 目录存在

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 创建连接池
    pool = redis.ConnectionPool.from_url(REDIS_URL, decode_responses=True, max_connections=10)
    app.state.redis_pool = pool # 将连接池绑定到 app.state
    print("===Redis连接池创建成功===")

    # 秒杀订单消费者：后台协程任务
    consumer_redis = redis.Redis(connection_pool=pool)
    app.state.consumer_redis = consumer_redis
    consumer_task = asyncio.create_task(order_consumer.consume_forever(consumer_redis))
    print("===秒杀订单消费者已启动===")


    yield # fastapi 应用运行期间
    consumer_task.cancel() # 取消后台任务
    with contextlib.suppress(asyncio.CancelledError):
        await consumer_task
    print("===秒杀订单消费者已停止===")
    
    await pool.disconnect()
    print("===关闭redis连接池===")

orgins = [
    "localhost:5173",
    "localhost:6666",
    "127.0.0.1:5173"
]
app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=orgins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(user_router)
app.include_router(new_router)
app.include_router(router)
# 达人探店：店铺（GET）+ 笔记 / 评论（GET 已实现，写操作待补）
app.include_router(shop_router)
app.include_router(blog_router)
app.include_router(follow_router)


@app.get("/")
async def hello():
    return {"msg": "hello world"}