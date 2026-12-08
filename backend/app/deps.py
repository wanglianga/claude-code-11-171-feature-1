"""FastAPI 公共依赖：认证与对象加载。"""
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session
from .database import get_db
from . import models as m


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> m.User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")
    token = authorization.removeprefix("Bearer ").strip()
    row = db.get(m.AuthToken, token)
    if row is None:
        raise HTTPException(status_code=401, detail="登录态无效或已过期")
    user = db.get(m.User, row.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")
    return user


def load_community(community_id: int, db: Session) -> m.Community:
    community = db.get(m.Community, community_id)
    if community is None:
        raise HTTPException(status_code=404, detail="社区不存在")
    return community


def load_post(post_id: int, db: Session) -> m.Post:
    post = db.get(m.Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="共享稿不存在")
    return post


def load_share(share_id: int, db: Session) -> m.Share:
    share = db.get(m.Share, share_id)
    if share is None:
        raise HTTPException(status_code=404, detail="分享不存在")
    return share
