"""共享稿、跨区分享、版本修订与逐区审核路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, load_community, load_post, load_share
from .. import models as m
from .. import services as svc
from .. import schemas as sc
from ..serializers import post_out, review_item_out, share_summary

router = APIRouter()


@router.post("/posts")
def create_post(payload: sc.PostCreateIn,
                db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    day = svc.current_day(db)
    try:
        post = svc.create_post(db, user, payload.title, payload.body,
                               payload.community_ids, day, payload.author_note)
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return post_out(db, post, user, day)


@router.get("/posts/{post_id}")
def get_post(post_id: int, db: Session = Depends(get_db),
             user: m.User = Depends(get_current_user)):
    post = load_post(post_id, db)
    # 非作者只能看到自己有权限社区的分享行
    data = post_out(db, post, user, svc.current_day(db))
    if post.author_id != user.id:
        accessible = svc.accessible_community_ids(db, user.id)
        data["shares"] = [s for s in data["shares"] if s["community_id"] in accessible]
        if not data["shares"]:
            raise HTTPException(status_code=403, detail="你无权查看该共享稿的任何分区分享")
        data["versions"] = None  # 版本全文只对作者与具体分区视图开放
    return data


@router.get("/posts")
def list_my_posts(db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    """作者视角：我的共享稿与各社区当前状态（作者承诺追踪）。"""
    day = svc.current_day(db)
    posts = db.scalars(select(m.Post).where(
        m.Post.author_id == user.id).order_by(m.Post.id.desc())).all()
    return [post_out(db, p, user, day) for p in posts]


@router.post("/posts/{post_id}/share")
def share_to_community(post_id: int, payload: sc.ShareExistingIn,
                       db: Session = Depends(get_db),
                       user: m.User = Depends(get_current_user)):
    post = load_post(post_id, db)
    community = load_community(payload.community_id, db)
    try:
        sh = svc.share_existing_post(db, user, post, community, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return share_summary(db, sh, user)


@router.post("/posts/{post_id}/revisions")
def submit_revision(post_id: int, payload: sc.RevisionIn,
                    db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    post = load_post(post_id, db)
    try:
        v = svc.submit_revision(
            db, user, post, payload.title, payload.body, svc.current_day(db),
            author_note=payload.author_note,
            supersedes_error=payload.supersedes_error,
            error_notice_text=payload.error_notice_text,
        )
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": v.id, "version_no": v.version_no, "created_day": v.created_day}


@router.post("/posts/{post_id}/delete")
def delete_post(post_id: int, payload: sc.DeletePostIn,
                db: Session = Depends(get_db), user: m.User = Depends(get_current_user)):
    post = load_post(post_id, db)
    try:
        svc.delete_source_post(db, user, post, payload.reason, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": post.id, "source_status": post.source_status}


@router.get("/shares/{share_id}")
def get_share(share_id: int, db: Session = Depends(get_db),
              user: m.User = Depends(get_current_user)):
    share = load_share(share_id, db)
    day = svc.current_day(db)
    try:
        view = svc.share_view(db, share, user, day)
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    post = db.get(m.Post, share.post_id)
    view["post"] = {
        "id": post.id,
        "author": {"id": post.author_id,
                   "display_name": db.get(m.User, post.author_id).display_name},
        "is_mine": post.author_id == user.id,
        "source_status": post.source_status,
    }
    view["day"] = day
    return view


@router.post("/shares/{share_id}/withdraw")
def withdraw_share(share_id: int, payload: sc.WithdrawIn,
                   db: Session = Depends(get_db),
                   user: m.User = Depends(get_current_user)):
    share = load_share(share_id, db)
    try:
        svc.withdraw_share(db, user, share, svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"id": share.id, "status": share.status}


@router.get("/communities/{community_id}/review-queue")
def review_queue(community_id: int, db: Session = Depends(get_db),
                 user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        svc.require_moderator(db, c, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    items = db.scalars(select(m.ReviewItem).where(
        m.ReviewItem.community_id == community_id
    ).order_by(m.ReviewItem.id.desc()).limit(200)).all()
    out = []
    for it in items:
        d = review_item_out(db, it)
        post = db.get(m.Post, it.post_id)
        d["post_id"] = post.id
        d["author"] = {"id": post.author_id,
                       "display_name": db.get(m.User, post.author_id).display_name,
                       "username": db.get(m.User, post.author_id).username}
        d["is_self_post"] = post.author_id == user.id
        out.append(d)
    return out


@router.post("/review-items/{item_id}/decision")
def review_decision(item_id: int, payload: sc.ReviewIn,
                    db: Session = Depends(get_db),
                    user: m.User = Depends(get_current_user)):
    try:
        it = svc.review_item(db, user, item_id, payload.approve, payload.reason,
                             svc.current_day(db))
        db.commit()
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return review_item_out(db, it)


@router.get("/communities/{community_id}/shares")
def list_community_shares(community_id: int, db: Session = Depends(get_db),
                          user: m.User = Depends(get_current_user)):
    c = load_community(community_id, db)
    try:
        svc.require_view(db, c, user)
    except svc.DomainError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    shares = db.scalars(select(m.Share).where(
        m.Share.community_id == community_id
    ).order_by(m.Share.id)).all()
    day = svc.current_day(db)
    result = []
    for sh in shares:
        view = svc.share_view(db, sh, user, day, record_read=False)
        result.append(view)
    return result
