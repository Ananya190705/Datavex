from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .api import assistant, auth, chats, exports, projects
from .config import settings
from .database import Base, engine
from . import models  # noqa: F401 - ensures SQLAlchemy registers all models before create_all

Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.APP_NAME)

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

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(assistant.router)
app.include_router(chats.router)
app.include_router(exports.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME}