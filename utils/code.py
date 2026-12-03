"""
邮箱验证码工具（登录 / 注册 / 重置密码共用）

Redis key 设计（与参考项目 learn_redis_backend 保持一致）：
    sms:code:{email}:{scene}   验证码本体，SETEX 5 分钟过期
    sms:limit:{email}:{scene}  发送限流，SET NX EX 60 秒（同一邮箱同一场景 60s 内只能发一次）

与参考项目的差异：本项目 config/cache.py 的 redis_client 是 FastAPI 依赖
（yield 一个 client），不是 async context manager，所以这里把 redis 客户端
作为参数传入，由路由用 Depends(cache.redis_client) 注入。

SMTP 配置从 .env 读取：
    SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD
"""
import os
import random
import smtplib
from email.header import Header
from email.mime.text import MIMEText

import redis.asyncio as redis
from dotenv import load_dotenv

load_dotenv()  # 加载 .env 文件中的环境变量

CODE_EXPIRE = 300  # 验证码有效期（秒）：5 分钟
LIMIT_EXPIRE = 60  # 发送限流窗口（秒）
CODE_LENGTH = 6    # 验证码位数


def generate_code() -> str:
    """随机生成 6 位数字验证码（可能以 0 开头）"""
    return f"{random.randint(0, 999_999):06d}"


def _code_key(email: str, scene: str) -> str:
    return f"sms:code:{email}:{scene}"


def _limit_key(email: str, scene: str) -> str:
    return f"sms:limit:{email}:{scene}"


async def send_verify_code(email: str, scene: str, r: redis.Redis) -> bool:
    """
    生成验证码写入 Redis 并发送到邮箱。

    返回 False 表示被限流（60 秒内重复发送），由路由统一翻译成业务提示。
    发信失败会抛异常，由路由兜底返回 500。
    """
    # NX：键不存在才写入；返回 None 说明 60 秒内已经发过了
    if await r.set(_limit_key(email, scene), "1", nx=True, ex=LIMIT_EXPIRE) is None:
        return False

    code = generate_code()
    await r.setex(_code_key(email, scene), CODE_EXPIRE, code)

    # 开发阶段即使邮件发不出去，也能从 uvicorn 控制台直接看到验证码
    print(f"[verify code] email={email} scene={scene} code={code}")

    if not _send_email_code(email, code):
        raise RuntimeError("验证码邮件发送失败")

    return True


async def verify_code(email: str, scene: str, code: str, r: redis.Redis) -> bool:
    """校验验证码是否匹配（只读不删，删除时机由登录/注册成功后的流程决定）"""
    saved = await r.get(_code_key(email, scene))
    return saved is not None and saved == code


async def delete_code(email: str, scene: str, r: redis.Redis) -> int:
    """验证码使用成功后删除，避免被重复使用"""
    return await r.delete(_code_key(email, scene))


def _send_email_code(recipient: str, code: str) -> bool:
    """通过 SMTP SSL 发送验证码邮件"""
    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT") or 465)
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")

    if not (host and user and password):
        print("[verify code] 未配置 SMTP_HOST/SMTP_USER/SMTP_PASSWORD，跳过真实发信")
        return False

    subject = "[黑马点评] 登录验证码"
    html_body = f"""
                <html>
                <body>
                    <p><strong>黑马点评 · 优惠券秒杀</strong></p>
                    <p><b>验证您的邮箱地址</b></p>
                    <p>以下是您的邮箱验证码，请将它输入到登录界面的验证码输入框中：</p>
                    <p style="font-size: 24px; font-weight: bold; color: #2c3e50;">{code}</p>
                    <p>验证码 5 分钟内有效。若非本人操作请忽略本邮件，切勿转发以免信息泄露。</p>
                </body>
                </html>
                """

    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"] = Header(s=subject, charset="utf-8")  # type: ignore
    msg["From"] = user
    msg["To"] = recipient

    try:
        with smtplib.SMTP_SSL(host, port) as server:
            server.login(user, password)
            server.sendmail(user, [recipient], msg.as_string())
        print("=====LOGGED=====邮件发送成功")
        return True
    except Exception as e:
        print(f"=====LOGGED=====邮件发送失败：{e}")
        return False
