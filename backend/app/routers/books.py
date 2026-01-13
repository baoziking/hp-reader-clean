from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from typing import List
from ..database import get_db
from .. import models, schemas

router = APIRouter(prefix="/books", tags=["books"])


@router.get("/", response_model=List[schemas.BookWithChapters])
def get_books(db: Session = Depends(get_db)):
    """Get all books with their chapters."""
    books = db.query(models.Book).options(
        joinedload(models.Book.chapters)
    ).all()
    return books


@router.get("/{book_id}", response_model=schemas.BookWithChapters)
def get_book(book_id: int, db: Session = Depends(get_db)):
    """Get a specific book with chapters."""
    book = db.query(models.Book).options(
        joinedload(models.Book.chapters)
    ).filter(models.Book.id == book_id).first()
    
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return book


@router.post("/", response_model=schemas.Book)
def create_book(book: schemas.BookCreate, db: Session = Depends(get_db)):
    """Create a new book."""
    db_book = models.Book(**book.model_dump())
    db.add(db_book)
    db.commit()
    db.refresh(db_book)
    return db_book


@router.get("/{book_id}/chapters/{chapter_num}", response_model=schemas.ChapterLearning)
def get_chapter_for_learning(
    book_id: int, 
    chapter_num: int, 
    user_id: int,
    db: Session = Depends(get_db)
):
    """Get a chapter with all sentences and user's progress for learning view."""
    # Get chapter
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    # Get book title
    book = db.query(models.Book).filter(models.Book.id == book_id).first()
    
    # Get sentences with progress
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter.id
    ).order_by(models.Sentence.order_index).all()
    
    # Get user progress for these sentences
    progress_map = {}
    if user_id:
        progress_records = db.query(models.Progress).filter(
            models.Progress.user_id == user_id,
            models.Progress.sentence_id.in_([s.id for s in sentences])
        ).all()
        progress_map = {p.sentence_id: p for p in progress_records}
    
    # Build response
    sentences_with_progress = []
    listened_count = 0
    mastered_count = 0
    
    for s in sentences:
        progress = progress_map.get(s.id)
        swp = schemas.SentenceWithProgress(
            id=s.id,
            chapter_id=s.chapter_id,
            paragraph_num=s.paragraph_num,
            sentence_num=s.sentence_num,
            order_index=s.order_index,
            original_text=s.original_text,
            translation=s.translation,
            grammar_analysis=s.grammar_analysis,
            vocabulary=s.vocabulary,
            audio_filename=s.audio_filename,
            audio_generated=s.audio_generated,
            listened=progress.listened if progress else False,
            listen_count=progress.listen_count if progress else 0,
            mastered=progress.mastered if progress else False
        )
        sentences_with_progress.append(swp)
        
        if progress:
            if progress.listened:
                listened_count += 1
            if progress.mastered:
                mastered_count += 1
    
    return schemas.ChapterLearning(
        id=chapter.id,
        book_id=chapter.book_id,
        number=chapter.number,
        title=chapter.title,
        created_at=chapter.created_at,
        book_title=book.title,
        sentences=sentences_with_progress,
        total_sentences=len(sentences),
        listened_count=listened_count,
        mastered_count=mastered_count
    )


@router.delete("/{book_id}")
def delete_book(book_id: int, db: Session = Depends(get_db)):
    """Delete a book and all its chapters and sentences."""
    book = db.query(models.Book).filter(models.Book.id == book_id).first()
    
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    
    # Get all chapters for this book
    chapters = db.query(models.Chapter).filter(models.Chapter.book_id == book_id).all()
    
    # Delete all sentences for each chapter
    for chapter in chapters:
        db.query(models.Sentence).filter(models.Sentence.chapter_id == chapter.id).delete()
    
    # Delete all chapters
    db.query(models.Chapter).filter(models.Chapter.book_id == book_id).delete()
    
    # Delete the book
    db.delete(book)
    db.commit()
    
    return {"success": True, "message": f"已删除书籍: {book.title}"}
