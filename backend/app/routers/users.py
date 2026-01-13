from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from pydantic import BaseModel
from ..database import get_db
from .. import models, schemas

router = APIRouter(prefix="/users", tags=["users"])


class LoginRequest(BaseModel):
    name: str
    password: str


class LoginResponse(BaseModel):
    success: bool
    user_id: int = None
    name: str = None
    role: str = None
    avatar: str = None
    message: str = None


@router.post("/login", response_model=LoginResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    """User login with password."""
    user = db.query(models.User).filter(models.User.name == req.name).first()
    
    if not user:
        return LoginResponse(success=False, message="用户不存在")
    
    if user.password != req.password:
        return LoginResponse(success=False, message="密码错误")
    
    return LoginResponse(
        success=True,
        user_id=user.id,
        name=user.name,
        role=user.role,
        avatar=user.avatar
    )


@router.get("/", response_model=List[schemas.User])
def get_users(db: Session = Depends(get_db)):
    """Get all users."""
    return db.query(models.User).all()


@router.get("/{user_id}", response_model=schemas.User)
def get_user(user_id: int, db: Session = Depends(get_db)):
    """Get a specific user."""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/", response_model=schemas.User)
def create_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    """Create a new user."""
    db_user = models.User(**user.model_dump())
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


@router.put("/{user_id}", response_model=schemas.User)
def update_user(user_id: int, user: schemas.UserCreate, db: Session = Depends(get_db)):
    """Update a user."""
    db_user = db.query(models.User).filter(models.User.id == user_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")
    
    for key, value in user.model_dump().items():
        setattr(db_user, key, value)
    
    db.commit()
    db.refresh(db_user)
    return db_user
