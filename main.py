import os


from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List
import redis
import json

from database import get_db
from models import User, WishList, WishItem
from schemas import (
    UserCreate, UserResponse, Token, WishListCreate, WishListResponse,
    WishItemCreate, WishItemResponse, WishItemStatusResponse
)
from auth import authenticate_user, create_access_token, get_current_user
from crud import (
    create_user, get_user_by_email, create_wishlist, get_wishlists,
    get_wishlist_by_id, add_wish_item, get_wish_items, mark_item_status,
    get_item_statuses
)

PROCESS_STARTED_AT = datetime.utcnow().isoformat() + "Z"

app = FastAPI(title="Wish List API", version="1.0.0")

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )


load_dotenv(override=False)

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173")

origins = [origin.strip() for origin in ALLOWED_ORIGINS.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
redis_client = redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=1, socket_timeout=1)



# redis_client = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

# docker run -d \
#   --name redis \
#   -p 6379:6379 \
#   redis:7-alpine

def cache_call(method, *args):
    """Cache is optional. A failed read is a miss; failed writes do not fail requests."""
    try:
        return getattr(redis_client, method)(*args)
    except redis.RedisError:
        return None


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


@app.post("/register", response_model=UserResponse)
async def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = get_user_by_email(db, email=user.email)
    if db_user:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )
    return create_user(db=db, user=user)


@app.post("/token", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token_expires = timedelta(minutes=30)
    access_token = create_access_token(
        data={"sub": user.email}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/users/me", response_model=UserResponse)
async def read_users_me(current_user: User = Depends(get_current_user)):
    return current_user


@app.post("/wishlists", response_model=WishListResponse)
async def create_new_wishlist(
        wishlist: WishListCreate,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    new_wishlist = create_wishlist(db=db, wishlist=wishlist, user_id=current_user.id)

    cache_call("delete", "all_wishlists")

    return new_wishlist


@app.get("/wishlists", response_model=List[WishListResponse])
async def get_all_wishlists(db: Session = Depends(get_db)):
    cached_wishlists = cache_call("get", "all_wishlists")
    if cached_wishlists:
        return json.loads(cached_wishlists)

    wishlists = get_wishlists(db)

    cache_call("setex", "all_wishlists", 300, json.dumps(
        [wishlist.to_dict() for wishlist in wishlists]
    ))

    return wishlists


@app.get("/my-wishlists", response_model=List[WishListResponse])
async def get_my_wishlists(
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)
):
    cached = cache_call("get", f"user_{current_user.id}_wishlists")
    if cached:
        return json.loads(cached)
    wishlists = db.query(WishList).filter(WishList.user_id == current_user.id).all()
    cache_call("setex", f"user_{current_user.id}_wishlists", 300,
                       json.dumps([wishlist.to_dict() for wishlist in wishlists]))

    return wishlists


@app.get("/wishlists/{wishlist_id}", response_model=WishListResponse)
async def get_wishlist(wishlist_id: int, db: Session = Depends(get_db)):
    wishlist = get_wishlist_by_id(db, wishlist_id)
    if wishlist is None:
        raise HTTPException(status_code=404, detail="Wishlist not found")
    return wishlist


@app.post("/wishlists/{wishlist_id}/items", response_model=WishItemResponse)
async def add_item_to_wishlist(
        wishlist_id: int,
        item: WishItemCreate,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    wishlist = get_wishlist_by_id(db, wishlist_id)
    if wishlist is None:
        raise HTTPException(status_code=404, detail="Wishlist not found")

    if wishlist.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    new_item = add_wish_item(db=db, item=item, wishlist_id=wishlist_id)

    cache_call("delete", f"wishlist_items_{wishlist_id}")
    cache_call("delete", "all_wishlists")

    return new_item


@app.delete("/wishlists/{wishlist_id}/items/{item_id}", response_model=WishItemResponse)
async def delete_item_from_wishlist(
        wishlist_id: int,
        item_id: int,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    wishlist = db.query(WishList).filter(WishList.id == wishlist_id).first()
    if wishlist is None:
        raise HTTPException(status_code=404, detail="Wishlist not found")

    if wishlist.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    item = db.query(WishItem).filter(
        WishItem.id == item_id,
        WishItem.wishlist_id == wishlist_id
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")

    db.delete(item)
    db.commit()

    cache_call("delete", f"wishlist_items_{wishlist_id}")
    cache_call("delete", "all_wishlists")

    return item


@app.get("/wishlists/{wishlist_id}/items", response_model=List[WishItemResponse])
async def get_wishlist_items(wishlist_id: int, db: Session = Depends(get_db)):
    cached_items = cache_call("get", f"wishlist_items_{wishlist_id}")
    if cached_items:
        return json.loads(cached_items)

    items = get_wish_items(db, wishlist_id)

    cache_call("setex", f"wishlist_items_{wishlist_id}", 180, json.dumps(
        [item.to_dict() for item in items]
    ))

    return items


@app.post("/wishlists/{wishlist_id}/items/{item_id}/mark")
async def mark_item(
        wishlist_id: int,
        item_id: int,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    wishlist = get_wishlist_by_id(db, wishlist_id)
    if wishlist is None:
        raise HTTPException(status_code=404, detail="Wishlist not found")

    items = get_wish_items(db, wishlist_id)
    item_exists = any(item.id == item_id for item in items)
    if not item_exists:
        raise HTTPException(status_code=404, detail="Item not found")

    status_record = mark_item_status(
        db=db,
        item_id=item_id,
        user_id=current_user.id
    )

    cache_call("delete", f"wishlist_items_{wishlist_id}")
    cache_call("delete", f"item_statuses_{item_id}")

    return {"message": "Item status updated", "marked": status_record.marked}


@app.get("/wishlists/{wishlist_id}/items/{item_id}/statuses", response_model=List[WishItemStatusResponse])
async def get_item_status_history(
        wishlist_id: int,
        item_id: int,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    wishlist = get_wishlist_by_id(db, wishlist_id)
    if wishlist is None:
        raise HTTPException(status_code=404, detail="Wishlist not found")

    if wishlist.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    cached_statuses = cache_call("get", f"item_statuses_{item_id}")
    if cached_statuses:
        return json.loads(cached_statuses)

    statuses = get_item_statuses(db, item_id)
    serialized_statuses = [status.to_dict() for status in statuses]

    cache_call("setex", f"item_statuses_{item_id}", 120, json.dumps(serialized_statuses))

    return serialized_statuses



@app.get("/version")
async def version():
    return {"revision": os.getenv("APP_REVISION", "development")}


@app.get("/health")
async def health_check():
    try:
        redis_client.ping()
        redis_status = "healthy"
    except redis.RedisError:
        redis_status = "unhealthy"

    return {
        "status": "healthy",
        "redis": redis_status,
        "started_at": PROCESS_STARTED_AT,
        "timestamp": datetime.utcnow()
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
