# 当前秒杀优惠券的库存
SECKILL_STOCK_PREFIX = "seckill:stock:"
# 秒杀业务，某个优惠券的订单
SECKILL_ORDER_PREFIX = "seckill:order:" 

# 基于redis的stream消息队列配置
SECKILL_GROUP = "g1"
SECKILL_STREAM = "stream.orders"
SECKILL_META_PREFIX = "seckill:meta:"
SECKILL_RESULT_PREFIX = "seckill:result:"

# 用于记录博客点赞的set的前缀
BLOG_LIKE_PREFIX = "blog:liked:"

# 粉丝的收件箱
BLOG_INBOX_KEY = "blog:inbox:"

# 附近店铺：按店铺类型分的 GEO 集合，member 是 shop_id
SHOP_GEO_PREFIX = "shop:geo:"

# 记录签到的key "sign:user_id:year:month"
SIGN_PREFIX = "sign:"