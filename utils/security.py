"""
密码哈希工具。

线上 user 表的 password 字段存的是 argon2id 哈希
（形如 $argon2id$v=19$m=65536,t=3,p=4$...），
所以这里用 pwdlib 的 recommended()（即 Argon2id）与其保持一致。

依赖：pwdlib[argon2]
"""
from pwdlib import PasswordHash

pwd_context = PasswordHash.recommended()  # Argon2id


def verify_password(plain_pwd: str, hashed_pwd: str) -> bool:
    """校验明文密码与数据库中的哈希是否匹配（哈希格式非法时返回 False，不抛异常）"""
    try:
        return pwd_context.verify(plain_pwd, hashed_pwd)
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    """生成密码哈希（注册时使用）"""
    return pwd_context.hash(password)
