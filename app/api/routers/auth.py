from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, EmailStr
from typing import Optional

from app.db.session import get_db
from app.core.security import (
    verify_password,
    hash_password,
    create_access_token,
    get_current_user,
)
from app.models import User

router = APIRouter()


# =========================
# REQUEST MODELS
# =========================

class LoginRequest(BaseModel):
    username: str
    password: str


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: Optional[str] = None
    role: Optional[str] = "buyer"


# =========================
# RESPONSE MODELS
# =========================

class UserResponse(BaseModel):
    id: str
    email: str
    full_name: Optional[str] = None
    role: str
    is_active: bool


class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse


# =========================
# LOGIN
# =========================

@router.post("/login", response_model=Token)
async def login(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    # Find user
    result = await db.execute(
        select(User).where(User.email == data.username)
    )

    user = result.scalar_one_or_none()

    # User not found
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    # Verify password
    try:
        password_ok = verify_password(
            data.password,
            user.hashed_password
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Invalid password hash"
        )

    # Wrong password
    if not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wrong password"
        )

    # Inactive user
    if not user.is_active:
        raise HTTPException(
            status_code=400,
            detail="Inactive user"
        )

    # Create token
    token = create_access_token({
        "sub": str(user.id),
        "role": str(user.role)
    })

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": str(user.id),
            "email": str(user.email),
            "full_name": user.full_name,
            "role": str(user.role),
            "is_active": bool(user.is_active)
        }
    }

# =========================
# REGISTER
# =========================

@router.post("/register", response_model=UserResponse)
async def register(
    data: UserCreate,
    db: AsyncSession = Depends(get_db)
):
    try:
        # Check existing user
        result = await db.execute(
            select(User).where(User.email == data.email)
        )

        existing_user = result.scalar_one_or_none()

        if existing_user:
            raise HTTPException(
                status_code=400,
                detail="Email already registered"
            )

        # Create new user
        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            role=data.role,
        )

        db.add(user)

        await db.commit()
        await db.refresh(user)

        return UserResponse(
            id=str(user.id),
            email=str(user.email),
            full_name=user.full_name,
            role=str(user.role),
            is_active=bool(user.is_active)
        )

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )


# =========================
# CURRENT USER
# =========================

@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user)
):
    return UserResponse(
        id=str(current_user.id),
        email=str(current_user.email),
        full_name=current_user.full_name,
        role=str(current_user.role),
        is_active=bool(current_user.is_active)
    )