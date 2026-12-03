from typing import Annotated
from fastapi import APIRouter, Depends, Path
from config import db
from utils.auth import get_current_user_id
from utils import result
from sqlalchemy.ext.asyncio import AsyncSession
from schemas.blog import FollowResult
from crud import blog

follow_router = APIRouter(prefix="/api/follow", tags=["关注"])


@follow_router.put("/{follow_user_id}")
async def toggle_follow(
    follow_user_id: Annotated[int, Path(description="要关注/取消关注的用户 id")],
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(db.asyncSession),
):
    resp = await blog.toggle_blog_follow(db, user_id, follow_user_id)

    return result.ok(FollowResult(is_followed=resp))

@follow_router.get("/mutual/{target_user_id}")
async def get_mutual_follows(
    target_user_id: Annotated[int, Path(description="对方用户的id")],
    user_id = Depends(get_current_user_id),
    db = Depends(db.asyncSession)
):
    """共同关注：我和 TA 都关注了的人。前端主页的「共同关注」Tab 调它。"""
    resp = await blog.follow_commons(user_id, target_user_id, db)
    # print(resp)
    return result.ok(resp)