from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from typing import List
from datetime import datetime
from ..database import get_db
from .. import models, schemas

router = APIRouter(prefix="/progress", tags=["progress"])


@router.post("/{user_id}/sentence/{sentence_id}/listen")
def mark_listened(user_id: int, sentence_id: int, db: Session = Depends(get_db)):
    """Mark a sentence as listened."""
    # Check user exists
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Check sentence exists
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")
    
    # Get or create progress record
    progress = db.query(models.Progress).filter(
        models.Progress.user_id == user_id,
        models.Progress.sentence_id == sentence_id
    ).first()
    
    if progress:
        progress.listened = True
        progress.listen_count += 1
        progress.last_played_at = datetime.utcnow()
    else:
        progress = models.Progress(
            user_id=user_id,
            sentence_id=sentence_id,
            listened=True,
            listen_count=1,
            last_played_at=datetime.utcnow()
        )
        db.add(progress)
    
    db.commit()
    return {"status": "ok", "listen_count": progress.listen_count}


@router.post("/{user_id}/sentence/{sentence_id}/master")
def toggle_mastered(user_id: int, sentence_id: int, db: Session = Depends(get_db)):
    """Toggle mastered status for a sentence."""
    # Get or create progress record
    progress = db.query(models.Progress).filter(
        models.Progress.user_id == user_id,
        models.Progress.sentence_id == sentence_id
    ).first()
    
    if progress:
        progress.mastered = not progress.mastered
    else:
        progress = models.Progress(
            user_id=user_id,
            sentence_id=sentence_id,
            mastered=True
        )
        db.add(progress)
    
    db.commit()
    return {"status": "ok", "mastered": progress.mastered}


@router.get("/{user_id}/stats")
def get_user_stats(user_id: int, book_id: int = None, db: Session = Depends(get_db)):
    """Get user's learning statistics."""
    query = db.query(models.Progress).filter(models.Progress.user_id == user_id)
    
    if book_id:
        # Filter by book
        sentence_ids = db.query(models.Sentence.id).join(
            models.Chapter
        ).filter(models.Chapter.book_id == book_id).subquery()
        query = query.filter(models.Progress.sentence_id.in_(sentence_ids))
    
    progress_records = query.all()
    
    total_listened = sum(1 for p in progress_records if p.listened)
    total_mastered = sum(1 for p in progress_records if p.mastered)
    total_listens = sum(p.listen_count for p in progress_records)
    
    return {
        "sentences_listened": total_listened,
        "sentences_mastered": total_mastered,
        "total_play_count": total_listens
    }


@router.get("/{user_id}/chapter/{chapter_id}")
def get_chapter_progress(user_id: int, chapter_id: int, db: Session = Depends(get_db)):
    """Get user's progress for a specific chapter."""
    # Get all sentences in chapter
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).all()
    
    sentence_ids = [s.id for s in sentences]
    
    # Get progress records
    progress_records = db.query(models.Progress).filter(
        models.Progress.user_id == user_id,
        models.Progress.sentence_id.in_(sentence_ids)
    ).all()
    
    progress_map = {p.sentence_id: p for p in progress_records}
    
    return {
        "total": len(sentences),
        "listened": sum(1 for p in progress_records if p.listened),
        "mastered": sum(1 for p in progress_records if p.mastered),
        "sentences": {
            s.id: {
                "listened": progress_map.get(s.id, {}).listened if progress_map.get(s.id) else False,
                "mastered": progress_map.get(s.id, {}).mastered if progress_map.get(s.id) else False,
                "listen_count": progress_map.get(s.id, {}).listen_count if progress_map.get(s.id) else 0
            }
            for s in sentences
        }
    }
