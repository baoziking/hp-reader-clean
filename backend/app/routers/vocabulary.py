from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from ..database import get_db
from .. import models, schemas

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])


@router.get("/{user_id}", response_model=List[schemas.Vocabulary])
def get_user_vocabulary(user_id: int, db: Session = Depends(get_db)):
    """Get all vocabulary for a user."""
    words = db.query(models.Vocabulary).filter(
        models.Vocabulary.user_id == user_id
    ).order_by(models.Vocabulary.created_at.desc()).all()
    return words


@router.post("/{user_id}", response_model=schemas.Vocabulary)
def add_vocabulary(
    user_id: int, 
    vocab: schemas.VocabularyCreate, 
    sentence_id: int = None,
    db: Session = Depends(get_db)
):
    """Add a word to user's vocabulary."""
    # Check if word already exists for user
    existing = db.query(models.Vocabulary).filter(
        models.Vocabulary.user_id == user_id,
        models.Vocabulary.word == vocab.word
    ).first()
    
    if existing:
        # Add sentence to examples if provided
        if sentence_id:
            examples = existing.example_sentences or []
            if sentence_id not in examples:
                examples.append(sentence_id)
                existing.example_sentences = examples
                db.commit()
        return existing
    
    # Create new vocabulary entry
    db_vocab = models.Vocabulary(
        user_id=user_id,
        word=vocab.word,
        pronunciation=vocab.pronunciation,
        part_of_speech=vocab.part_of_speech,
        definition=vocab.definition,
        example_sentences=[sentence_id] if sentence_id else []
    )
    db.add(db_vocab)
    db.commit()
    db.refresh(db_vocab)
    return db_vocab


@router.delete("/{user_id}/{word_id}")
def remove_vocabulary(user_id: int, word_id: int, db: Session = Depends(get_db)):
    """Remove a word from user's vocabulary."""
    vocab = db.query(models.Vocabulary).filter(
        models.Vocabulary.id == word_id,
        models.Vocabulary.user_id == user_id
    ).first()
    
    if not vocab:
        raise HTTPException(status_code=404, detail="Word not found")
    
    db.delete(vocab)
    db.commit()
    return {"status": "ok"}


@router.post("/{user_id}/{word_id}/master")
def toggle_word_mastered(user_id: int, word_id: int, db: Session = Depends(get_db)):
    """Toggle mastered status for a vocabulary word."""
    vocab = db.query(models.Vocabulary).filter(
        models.Vocabulary.id == word_id,
        models.Vocabulary.user_id == user_id
    ).first()
    
    if not vocab:
        raise HTTPException(status_code=404, detail="Word not found")
    
    vocab.mastered = not vocab.mastered
    vocab.review_count += 1
    db.commit()
    
    return {"status": "ok", "mastered": vocab.mastered}


@router.get("/{user_id}/stats")
def get_vocabulary_stats(user_id: int, db: Session = Depends(get_db)):
    """Get vocabulary statistics for a user."""
    words = db.query(models.Vocabulary).filter(
        models.Vocabulary.user_id == user_id
    ).all()
    
    return {
        "total_words": len(words),
        "mastered": sum(1 for w in words if w.mastered),
        "learning": sum(1 for w in words if not w.mastered)
    }
