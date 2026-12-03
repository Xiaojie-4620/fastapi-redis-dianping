"""
Lua 脚本集中管理 + 预加载

关于 register_script / script_load 的区别（实测结论，别踩坑）：

1. ``r.register_script(lua)`` **不发送任何命令给 Redis**。
   它只是把字符串包成一个本地的 ``AsyncScript`` 对象返回，
   不写 Redis 脚本缓存，也不是协程，写 ``await r.register_script(...)`` 没有意义。
   实测：调用后 ``SCRIPT EXISTS <sha>`` → False。

2. 真正把脚本写进 Redis 脚本缓存，要显式执行 ``SCRIPT LOAD``，即
   ``await r.script_load(lua)``，返回 sha1。

3. 其实预加载**不是必需的**：``AsyncScript.__call__`` 内部走 EVALSHA，
   失败会回退 EVAL（EVAL 本身就会把脚本缓存起来）。预加载省掉的只是
   「第一次调用的 EVALSHA 失败 → 回退 EVAL」这一次多余往返。

4. 预加载只影响启动期，运行期拿到脚本对象仍然靠 ``register_script``。
   所以下面 ``load_scripts`` 两件事都做：落缓存 + 返回可调用对象。
"""
from typing import TYPE_CHECKING, Dict
import redis.asyncio as redis

# ---------------------------------------------------------------------------
# acquire_lock：可重入加锁。key 是 Hash，field=持有者 token，value=重入次数
# ---------------------------------------------------------------------------
acquire_lock = """
local key = KEYS[1]; --- 锁的 key
local token = ARGV[1]; --- 加锁的任务的唯一标识
local releaseTime = ARGV[2]; --- 锁的自动释放时间（秒）
--- 判断锁是否存在
--- 1. 锁不存在
if (redis.call('exists', key) == 0) then
    redis.call('hset', key, token, '1');
    redis.call('expire', key, releaseTime);
    return 1; --- 首次获取
end;
--- 2. 锁存在, 先判断是不是自己的锁
if (redis.call('hexists', key, token) == 1) then
    redis.call('hincrby', key, token, '1');
    redis.call('expire', key, releaseTime);
    return 2; --- 重入成功
end;
return 0 --- 锁不是自己的
"""

# ---------------------------------------------------------------------------
# unlock：可重入解锁。必须用 HEXISTS/HINCRBY 与上面的 Hash 结构配对！
# 注意 ARGV[2] 是 TTL（重入未归零时要续期），不是可选的
# ---------------------------------------------------------------------------
unlock = """
local key = KEYS[1];
local token = ARGV[1];
local releaseTime = tonumber(ARGV[2]);

if (redis.call('hexists', key, token) == 0) then
    return -1; --- 不是我的锁
end;

local count = redis.call('hincrby', key, token, -1);
if (count > 0) then
    redis.call('expire', key, releaseTime);
    return count; --- 还有重入层，不能删 key
else
    redis.call('del', key);
    return 0; --- 完全释放
end;
"""

# ---------------------------------------------------------------------------
# seckill_voucher：库存预扣 + 一人一单，原子完成
# 返回：0 成功 / 1 库存不足 / 2 重复下单
# ---------------------------------------------------------------------------
seckill_voucher = """
local stockKey = KEYS[1] 
local userSetKey = KEYS[2] 
local streamKey = KEYS[3]
local user_id = ARGV[1]
local order_id = ARGV[2]
local voucher_id = ARGV[3]

-- 先判一人一单，再判库存。
-- 顺序很重要：已经下过单的用户，即使此刻库存已归零，也应该收到「重复下单」，
-- 而不是被库存分支提前拦成「库存不足」。
if redis.call('sismember', userSetKey, user_id) == 1 then
    return 2
end

-- 判断库存是否充足（redis.call('get') 返回字符串，必须 tonumber 才能比较）
local stock = tonumber(redis.call('get', stockKey) or '-1')
if stock <= 0 then
    return 1
end

-- 扣库存 + 记录用户
redis.call('decr', stockKey)
redis.call('sadd', userSetKey, user_id)
-- 发消息
local ok = pcall(function()
    redis.call("XADD", streamKey, "*", "userId", user_id, "voucherId", voucher_id, "id", order_id)
end)
if not ok then
    redis.call("incr", stockKey)
    redis.call("srem", userSetKey, user_id)
    return 3
end
return 0
"""

# 脚本源码清单：新增脚本只要加到这里就会被预加载
LUA_SCRIPTS: Dict[str, str] = {
    "acquire_lock": acquire_lock,
    "unlock": unlock,
    "seckill_voucher": seckill_voucher,
}


# async def load_scripts(r: redis.Redis) -> Dict[str, "AsyncScript"]:
#     """
#     把 LUA_SCRIPTS 里所有脚本 SCRIPT LOAD 进 Redis，并返回 {名字: AsyncScript}。

#     AsyncScript 调用方式（注意 keys / args 是两个列表，不是平铺的）：
#         await scripts["acquire_lock"](keys=["lock:1"], args=[token, 10], client=r)

#     :param r: redis.asyncio 客户端（必须连得上 Redis，否则会抛 ConnectionError）
#     """
#     scripts: Dict[str, "AsyncScript"] = {}
#     for name, source in LUA_SCRIPTS.items():
#         sha = await r.script_load(source)  # 这一步才是真正写进 Redis 脚本缓存
#         scripts[name] = r.register_script(source)  # 本地包装对象，供 EVALSHA 调用
#         print(f"[lua] {name} 已加载, sha={sha}")
#     return scripts
