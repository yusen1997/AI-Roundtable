import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import get_current_user
from app.auth.jwt import create_access_token
from app.auth.password import hash_password, verify_password
from app.database.users import create_user, get_user_by_username
from app.models.user import TokenResponse, User, UserCreate, UserLogin, UserPublic


router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(request: UserCreate) -> dict[str, str]:
    if get_user_by_username(request.username) is not None:
        raise HTTPException(status_code=409, detail="Username is already registered. / 用户名已注册。")
    try:
        create_user(
            username=request.username,
            email=str(request.email) if request.email else None,
            password_hash=hash_password(request.password),
        )
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Username or email is already registered. / 用户名或邮箱已注册。") from error
    return {"message": "registered successfully"}


@router.post("/login", response_model=TokenResponse)
async def login(request: UserLogin) -> TokenResponse:
    user = get_user_by_username(request.username)
    if user is None or not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password. / 用户名或密码错误。",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserPublic)
async def me(current_user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(current_user.model_dump())
