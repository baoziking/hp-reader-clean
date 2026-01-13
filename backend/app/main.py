from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from pathlib import Path

from .database import engine, Base
from .config import get_settings
from .routers import users, books, progress, tts, vocabulary, content, import_content, admin, audio_slicer, audio_review, grammar, covers, analysis, prompts
from . import models

# Create tables
Base.metadata.create_all(bind=engine)

# Create FastAPI app
app = FastAPI(
    title="HP Reader API",
    description="Harry Potter English Learning Platform",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routers with /api prefix
app.include_router(users.router, prefix="/api")
app.include_router(books.router, prefix="/api")
app.include_router(progress.router, prefix="/api")
app.include_router(tts.router, prefix="/api")
app.include_router(vocabulary.router, prefix="/api")
app.include_router(content.router, prefix="/api")
app.include_router(import_content.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(audio_slicer.router, prefix="/api")
app.include_router(audio_review.router, prefix="/api")
app.include_router(grammar.router, prefix="/api")
app.include_router(covers.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")
app.include_router(prompts.router, prefix="/api")

# Mount audio files directory
settings = get_settings()
audio_path = Path(settings.audio_path)
audio_path.mkdir(parents=True, exist_ok=True)
app.mount("/api/audio", StaticFiles(directory=str(audio_path)), name="audio")

# Static files path
STATIC_PATH = Path("/app/static")


@app.get("/api")
def api_root():
    return {
        "name": "HP Reader API",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    """Serve the frontend HTML."""
    index_file = STATIC_PATH / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse("<h1>HP Reader</h1><p>Frontend not found. Please upload frontend/src/index.html</p>")


@app.get("/bookshelf", response_class=HTMLResponse)
async def serve_bookshelf():
    """Serve the bookshelf page."""
    file = STATIC_PATH / "bookshelf.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy bookshelf.html to static folder.</p>")




@app.get("/admin/originals", response_class=HTMLResponse)
async def serve_admin_originals():
    """Serve the originals management page - now uses main index.html"""
    # 原文管理功能已集成到主页面
    file = STATIC_PATH / "index.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1>")


@app.get("/admin/import", response_class=HTMLResponse)
async def serve_admin_import():
    """Redirect to checker"""
    file = STATIC_PATH / "checker.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1>")


@app.get("/admin/checker", response_class=HTMLResponse)
async def serve_checker():
    """Serve the analysis checker page."""
    file = STATIC_PATH / "checker.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy checker.html to static folder.</p>")


@app.get("/admin/segment", response_class=HTMLResponse)
async def serve_segment():
    """Serve the sentence segmentation page."""
    file = STATIC_PATH / "segment.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy segment.html to static folder.</p>")


@app.get("/admin/settings", response_class=HTMLResponse)
async def serve_settings():
    """Serve the settings page."""
    file = STATIC_PATH / "settings.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy settings.html to static folder.</p>")


@app.get("/admin/audio-slicer", response_class=HTMLResponse)
async def serve_audio_slicer():
    """Serve the audio slicer page."""
    file = STATIC_PATH / "audio_slicer.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy audio_slicer.html to static folder.</p>")


@app.get("/admin/audio-review", response_class=HTMLResponse)
async def serve_audio_review():
    """Serve the audio review page."""
    file = STATIC_PATH / "audio_review.html"
    if file.exists():
        return FileResponse(file)
    return HTMLResponse("<h1>Page not found</h1><p>Please copy audio_review.html to static folder.</p>")


@app.get("/common.css")
async def serve_common_css():
    """Serve the common CSS file."""
    file = STATIC_PATH / "common.css"
    if file.exists():
        return FileResponse(file, media_type="text/css")
    return HTMLResponse("/* CSS not found */", status_code=404)


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.on_event("startup")
async def startup_event():
    """Initialize database with default data if empty."""
    from .database import SessionLocal
    
    db = SessionLocal()
    try:
        # Check if users exist
        user_count = db.query(models.User).count()
        if user_count == 0:
            # Create default users with passwords
            users_data = [
                {"name": "Parent", "password": "parent123", "avatar": "👨", "role": "parent"},
                {"name": "Kid", "password": "kid123", "avatar": "👦", "role": "learner"}
            ]
            for u in users_data:
                db.add(models.User(**u))
            
            # Create Harry Potter book
            book = models.Book(
                title="Harry Potter and the Philosopher's Stone",
                author="J.K. Rowling",
                cover_emoji="⚡"
            )
            db.add(book)
            db.commit()
            db.refresh(book)
            
            # Create first chapter placeholder
            chapter = models.Chapter(
                book_id=book.id,
                number=1,
                title="The Boy Who Lived"
            )
            db.add(chapter)
            db.commit()
            
            print("✅ Database initialized with default data")
    finally:
        db.close()
