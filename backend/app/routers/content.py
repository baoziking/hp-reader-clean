from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from ..database import get_db
from .. import models, schemas

router = APIRouter(tags=["content"])


# Chapters
@router.post("/chapters/", response_model=schemas.Chapter)
def create_chapter(chapter: schemas.ChapterCreate, db: Session = Depends(get_db)):
    """Create a new chapter."""
    # Check if chapter already exists
    existing = db.query(models.Chapter).filter(
        models.Chapter.book_id == chapter.book_id,
        models.Chapter.number == chapter.number
    ).first()
    
    if existing:
        raise HTTPException(status_code=400, detail="Chapter already exists")
    
    db_chapter = models.Chapter(**chapter.model_dump())
    db.add(db_chapter)
    db.commit()
    db.refresh(db_chapter)
    return db_chapter


@router.get("/chapters/{chapter_id}", response_model=schemas.Chapter)
def get_chapter(chapter_id: int, db: Session = Depends(get_db)):
    """Get a chapter by ID."""
    chapter = db.query(models.Chapter).filter(models.Chapter.id == chapter_id).first()
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return chapter


# Sentences
@router.post("/sentences/", response_model=schemas.Sentence)
def create_sentence(sentence: schemas.SentenceCreate, db: Session = Depends(get_db)):
    """Create a new sentence."""
    db_sentence = models.Sentence(**sentence.model_dump())
    db.add(db_sentence)
    db.commit()
    db.refresh(db_sentence)
    return db_sentence


@router.get("/sentences/{sentence_id}", response_model=schemas.Sentence)
def get_sentence(sentence_id: int, db: Session = Depends(get_db)):
    """Get a sentence by ID."""
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")
    return sentence


@router.put("/sentences/{sentence_id}", response_model=schemas.Sentence)
def update_sentence(sentence_id: int, sentence: schemas.SentenceBase, db: Session = Depends(get_db)):
    """Update a sentence."""
    db_sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not db_sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")
    
    for key, value in sentence.model_dump().items():
        setattr(db_sentence, key, value)
    
    db.commit()
    db.refresh(db_sentence)
    return db_sentence


@router.delete("/sentences/{sentence_id}")
def delete_sentence(sentence_id: int, db: Session = Depends(get_db)):
    """Delete a sentence."""
    db_sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not db_sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")
    
    db.delete(db_sentence)
    db.commit()
    return {"status": "ok"}


@router.get("/chapters/{chapter_id}/sentences", response_model=List[schemas.Sentence])
def get_chapter_sentences(chapter_id: int, db: Session = Depends(get_db)):
    """Get all sentences for a chapter."""
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).order_by(models.Sentence.order_index).all()
    return sentences
