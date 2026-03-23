"""JWT Authentication endpoints."""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import jwt
from backend.models import get_db, User, Portfolio, UserMemory
from backend.config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])
security = HTTPBearer(auto_error=False)

JWT_SECRET = settings.secret_key
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 72

class RegisterRequest(BaseModel):
    email: str
    password: str
    risk_profile: str = "balanced"

class LoginRequest(BaseModel):
    email: str
    password: str

def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def _create_token(user_id: str) -> str:
    payload = {
        "user_id": user_id,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRY_HOURS),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def _decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Optional[str]:
    """Extract user_id from JWT token. Returns None if no token (allows demo mode)."""
    if not credentials:
        return None
    payload = _decode_token(credentials.credentials)
    return payload["user_id"]

@router.post("/register")
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    # Check existing
    result = await db.execute(select(User).where(User.email == body.email))
    if result.scalars().first():
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        email=body.email,
        password_hash=_hash_password(body.password),
        risk_profile=body.risk_profile,
    )
    db.add(user)
    await db.flush()

    # Create default portfolio
    portfolio = Portfolio(user_id=user.user_id, name="我的持仓")
    db.add(portfolio)

    # Create memory
    memory = UserMemory(user_id=user.user_id)
    db.add(memory)

    await db.commit()
    await db.refresh(user)

    token = _create_token(str(user.user_id))
    return {
        "token": token,
        "user_id": str(user.user_id),
        "email": user.email,
        "risk_profile": user.risk_profile,
    }

@router.post("/login")
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # Verify password (allow login for demo users without password_hash)
    if user.password_hash and user.password_hash != _hash_password(body.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = _create_token(str(user.user_id))
    return {
        "token": token,
        "user_id": str(user.user_id),
        "email": user.email,
        "risk_profile": user.risk_profile,
    }

@router.get("/me")
async def get_me(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    result = await db.execute(select(User).where(User.user_id == user_id))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "user_id": str(user.user_id),
        "email": user.email,
        "risk_profile": user.risk_profile,
    }
