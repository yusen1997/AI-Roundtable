from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.chat import router as chat_router
from app.api.chatroom import router as chatroom_router
from app.api.roundtable import router as roundtable_router
from app.api.models import router as models_router
from app.api.sessions import router as sessions_router
from app.api.auth import router as auth_router
from app.api.api_keys import router as api_keys_router
from app.api.custom_models import router as custom_models_router
from app.api.memory import router as memory_router
from app.api.werewolf import router as werewolf_router
from app.api.discussions import (
    router as discussions_router,
)

app = FastAPI(
    title="AI Roundtable API",
    version="0.5.0",
    description=(
        "Backend service for AI Roundtable.\n"
        "AI圆桌讨论后端服务。"
    ),
    
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(chat_router)
app.include_router(chatroom_router)
app.include_router(roundtable_router)
app.include_router(models_router)
app.include_router(sessions_router)
app.include_router(auth_router)
app.include_router(api_keys_router)
app.include_router(custom_models_router)
app.include_router(memory_router)
app.include_router(werewolf_router)
app.include_router(
    discussions_router
)

@app.get("/")
async def root() -> dict[str, str]:
    return {
        "message": (
            "AI Roundtable backend is running.\n"
            "AI圆桌讨论后端正在运行。"
        )
    }


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok"
    }
