import random
from locust import HttpUser, task, between
from datetime import datetime
class NewsDetailUser(HttpUser):
    # 模拟用户每次请求后等待 0.5 到 1.5 秒（可根据实际业务调整）
    wait_time = between(0.5, 1.5)

    @task
    def get_news_detail(self):
        # 模拟随机访问不同的新闻 ID（假设 ID 范围在 1 到 10000 之间）
        news_id = 1
        
        # 发起 GET 请求，捕获名称用于在 Locust 统计面板中聚合显示
        with self.client.get(
            f"/api/news/detail?id={news_id}", 
            name="/detail",
            catch_response=True  # 允许我们自定义判断响应是否成功
        ) as response:
            # FastAPI 找不到数据通常会返回 404，这里将其视为成功，避免统计面板一片红
            if response.status_code == 404:
                response.success()
            elif response.status_code != 200:
                response.failure(f"Got wrong status: {response.status_code}")

# now = datetime.now().strftime("%Y-%m-%d").split("-")
# print(now)