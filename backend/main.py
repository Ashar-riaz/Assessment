from __future__ import annotations

import uuid
import json
from datetime import datetime, timedelta
from typing import Optional, List, Literal, Dict, Any, Set

from fastapi import FastAPI, Depends, HTTPException, status, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from pydantic import BaseModel, EmailStr, Field, ConfigDict

from sqlalchemy import create_engine, String, DateTime, Text, select, or_
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session

from passlib.context import CryptContext
from jose import jwt, JWTError


DATABASE_URL = "sqlite:///./app.db"

JWT_SECRET = "CHANGE_ME_TO_A_LONG_RANDOM_SECRET"
JWT_ALG = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 1 day

ALLOWED_FRONTEND_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
]

LeadStatus = Literal["New", "Contacted", "Qualified", "Lost"]


# =========================
# DB SETUP (SQLAlchemy)
# =========================
class Base(DeclarativeBase):
    pass


class UserDB(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LeadDB(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="New")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # sqlite + FastAPI
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_access_token(sub: str) -> str:
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": sub, "exp": expire}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> UserDB:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        email = payload.get("sub")
        if not email:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    user = db.scalar(select(UserDB).where(UserDB.email == email))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# =========================
# Pydantic Schemas
# =========================
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    created_at: datetime


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: EmailStr
    status: LeadStatus
    created_at: datetime
    notes: Optional[str] = None


class LeadCreateIn(BaseModel):
    # According to your PDF: validates payload and auto-generates id + createdAt if missing
    id: Optional[str] = None
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    status: Optional[LeadStatus] = "New"
    createdAt: Optional[datetime] = None
    notes: Optional[str] = None


class LeadPatchIn(BaseModel):
    status: Optional[LeadStatus] = None
    notes: Optional[str] = None


# =========================
# WebSocket Manager
# =========================
class WSManager:
    def __init__(self) -> None:
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        if not self.active:
            return
        data = json.dumps(message, default=str)
        dead: List[WebSocket] = []
        for ws in self.active:
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = WSManager()


# =========================
# App
# =========================
app = FastAPI(title="NexCell FullStack Assessment - Part 2 Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_FRONTEND_ORIGINS + ["*"],  # if you want easiest for testing, keep "*"
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================
# Startup: create tables + seed
# =========================
def seed_leads_if_empty(db: Session) -> None:
    count = db.scalar(select(LeadDB).limit(1))
    if count is not None:
        return

    sample_statuses: List[LeadStatus] = ["New", "Contacted", "Qualified", "Lost"]
    now = datetime.utcnow()

    leads = []
    for i in range(1, 21):
        leads.append(
            LeadDB(
                id=str(uuid.uuid4()),
                name=f"Sample Lead {i}",
                email=f"lead{i}@example.com",
                status=sample_statuses[i % len(sample_statuses)],
                created_at=now - timedelta(days=i),
                notes="Seeded sample lead",
            )
        )
    db.add_all(leads)
    db.commit()


@app.on_event("startup")
def on_startup() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_leads_if_empty(db)
    finally:
        db.close()


# =========================
# AUTH ROUTES
# =========================
@app.post("/auth/signup", response_model=UserOut)
def signup(payload: SignupIn, db: Session = Depends(get_db)) -> UserOut:
    existing = db.scalar(select(UserDB).where(UserDB.email == payload.email))
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = UserDB(
        email=payload.email,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/auth/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)) -> TokenOut:
    # OAuth2PasswordRequestForm uses fields: username + password
    user = db.scalar(select(UserDB).where(UserDB.email == form.username))
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_access_token(sub=user.email)
    return TokenOut(access_token=token)


@app.get("/auth/me", response_model=UserOut)
def me(current_user: UserDB = Depends(get_current_user)) -> UserOut:
    return current_user


# =========================
# LEADS ROUTES (Protected)
# =========================
@app.get("/leads", response_model=List[LeadOut])
def list_leads(
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
    q: Optional[str] = Query(default=None, description="Search by name/email"),
    status_filter: Optional[LeadStatus] = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
) -> List[LeadOut]:
    stmt = select(LeadDB)

    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(LeadDB.name.ilike(like), LeadDB.email.ilike(like)))

    if status_filter:
        stmt = stmt.where(LeadDB.status == status_filter)

    stmt = stmt.order_by(LeadDB.created_at.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    rows = db.scalars(stmt).all()
    return rows


@app.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> LeadOut:
    lead = db.get(LeadDB, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@app.post("/leads", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
async def create_lead(
    payload: LeadCreateIn,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> LeadOut:
    lead_id = payload.id or str(uuid.uuid4())
    created_at = payload.createdAt or datetime.utcnow()

    lead = LeadDB(
        id=lead_id,
        name=payload.name,
        email=str(payload.email),
        status=payload.status or "New",
        created_at=created_at,
        notes=payload.notes,
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)

    # WebSocket broadcast: lead_created
    await ws_manager.broadcast(
        {"type": "lead_created", "lead": LeadOut.model_validate(lead).model_dump()}
    )

    return lead


@app.patch("/leads/{lead_id}", response_model=LeadOut)
async def patch_lead(
    lead_id: str,
    payload: LeadPatchIn,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> LeadOut:
    lead = db.get(LeadDB, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    if payload.status is None and payload.notes is None:
        raise HTTPException(status_code=400, detail="Provide status and/or notes")

    if payload.status is not None:
        lead.status = payload.status
    if payload.notes is not None:
        lead.notes = payload.notes

    db.commit()
    db.refresh(lead)

    # WebSocket broadcast: lead_updated
    await ws_manager.broadcast(
        {"type": "lead_updated", "lead": LeadOut.model_validate(lead).model_dump()}
    )

    return lead


from fastapi import Response, status

@app.delete("/leads/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lead(
    lead_id: str,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
):
    lead = db.get(LeadDB, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    db.delete(lead)
    db.commit()

    await ws_manager.broadcast({"type": "lead_deleted", "leadId": lead_id})

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# =========================
# WEBSOCKET: /ws/leads
# =========================
@app.websocket("/ws/leads")
async def ws_leads(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        while True:
            # Keep connection open; you can also receive messages if you want
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)