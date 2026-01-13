"""
封面图片上传和管理 API
"""
import os
import re
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from PIL import Image
import io

from ..database import get_db
from .. import models

router = APIRouter(prefix="/covers", tags=["covers"])

# 封面存储路径
COVERS_BASE_PATH = Path(os.environ.get("COVERS_PATH", "/app/data/covers"))

# 支持的图片类型
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB

# 图片尺寸配置
IMAGE_SIZES = {
    "book": (300, 450),      # 2:3 比例
    "chapter": (400, 225),   # 16:9 比例
    "series": (400, 600),    # 2:3 比例
}


def slugify(text: str) -> str:
    """将文本转换为 URL 友好的 slug"""
    text = text.lower()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_-]+', '-', text)
    return text[:50].strip('-')


def ensure_covers_dir(cover_type: str) -> Path:
    """确保封面目录存在"""
    dir_path = COVERS_BASE_PATH / cover_type
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def process_image(file_content: bytes, cover_type: str) -> bytes:
    """处理图片：调整尺寸、转换格式"""
    img = Image.open(io.BytesIO(file_content))

    # 转换为 RGB（处理 RGBA 或其他模式）
    if img.mode in ('RGBA', 'LA', 'P'):
        background = Image.new('RGB', img.size, (255, 255, 255))
        if img.mode == 'P':
            img = img.convert('RGBA')
        background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
        img = background
    elif img.mode != 'RGB':
        img = img.convert('RGB')

    # 获取目标尺寸
    target_size = IMAGE_SIZES.get(cover_type, (300, 450))

    # 等比例缩放，确保覆盖目标尺寸
    img_ratio = img.width / img.height
    target_ratio = target_size[0] / target_size[1]

    if img_ratio > target_ratio:
        # 图片更宽，按高度缩放
        new_height = target_size[1]
        new_width = int(new_height * img_ratio)
    else:
        # 图片更高，按宽度缩放
        new_width = target_size[0]
        new_height = int(new_width / img_ratio)

    img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

    # 居中裁剪
    left = (new_width - target_size[0]) // 2
    top = (new_height - target_size[1]) // 2
    img = img.crop((left, top, left + target_size[0], top + target_size[1]))

    # 转换为 JPEG
    output = io.BytesIO()
    img.save(output, format='JPEG', quality=85, optimize=True)
    return output.getvalue()


@router.post("/upload")
async def upload_cover(
    file: UploadFile = File(...),
    cover_type: str = Form(...),  # book / chapter / series
    target_id: int = Form(...),
    db: Session = Depends(get_db)
):
    """
    上传封面图片

    - cover_type: book / chapter / series
    - target_id: 对应的 book_id / chapter_id / series_id
    """
    # 验证文件类型
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # 验证 cover_type
    if cover_type not in ["book", "chapter", "series"]:
        raise HTTPException(status_code=400, detail="Invalid cover_type")

    # 读取文件内容
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="File too large (max 5MB)")

    # 获取目标对象和名称
    name_slug = ""
    if cover_type == "book":
        book = db.query(models.Book).filter(models.Book.id == target_id).first()
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")
        name_slug = slugify(book.title)
    elif cover_type == "chapter":
        chapter = db.query(models.Chapter).filter(models.Chapter.id == target_id).first()
        if not chapter:
            raise HTTPException(status_code=404, detail="Chapter not found")
        name_slug = slugify(chapter.title)
    # series 暂不实现，后续阶段添加

    # 处理图片
    try:
        processed_content = process_image(content, cover_type)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to process image: {str(e)}")

    # 生成文件名
    unique_id = uuid.uuid4().hex[:8]
    filename = f"{target_id}_{name_slug}_{unique_id}.jpg"

    # 保存文件
    covers_dir = ensure_covers_dir(cover_type)
    file_path = covers_dir / filename

    # 删除旧封面
    for old_file in covers_dir.glob(f"{target_id}_*.jpg"):
        try:
            old_file.unlink()
        except Exception:
            pass

    # 写入新文件
    with open(file_path, "wb") as f:
        f.write(processed_content)

    # 更新数据库
    cover_url = f"/api/covers/{cover_type}/{filename}"

    if cover_type == "book":
        book.cover_image = cover_url
        db.commit()
    elif cover_type == "chapter":
        chapter.cover_image = cover_url
        db.commit()

    return {
        "success": True,
        "cover_url": cover_url,
        "filename": filename
    }


@router.get("/{cover_type}/{filename}")
async def get_cover(cover_type: str, filename: str):
    """获取封面图片"""
    if cover_type not in ["book", "chapter", "series"]:
        raise HTTPException(status_code=400, detail="Invalid cover_type")

    # 安全检查：防止路径遍历
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    file_path = COVERS_BASE_PATH / cover_type / filename

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Cover not found")

    return FileResponse(
        file_path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"}  # 缓存1天
    )


@router.delete("/{cover_type}/{target_id}")
async def delete_cover(
    cover_type: str,
    target_id: int,
    db: Session = Depends(get_db)
):
    """删除封面图片"""
    if cover_type not in ["book", "chapter", "series"]:
        raise HTTPException(status_code=400, detail="Invalid cover_type")

    # 删除文件
    covers_dir = COVERS_BASE_PATH / cover_type
    deleted = False
    for old_file in covers_dir.glob(f"{target_id}_*.jpg"):
        try:
            old_file.unlink()
            deleted = True
        except Exception:
            pass

    # 更新数据库
    if cover_type == "book":
        book = db.query(models.Book).filter(models.Book.id == target_id).first()
        if book:
            book.cover_image = None
            db.commit()
    elif cover_type == "chapter":
        chapter = db.query(models.Chapter).filter(models.Chapter.id == target_id).first()
        if chapter:
            chapter.cover_image = None
            db.commit()

    return {"success": True, "deleted": deleted}
