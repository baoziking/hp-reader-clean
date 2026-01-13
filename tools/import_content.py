#!/usr/bin/env python3
"""
HP Reader Content Import Tool

Import analysis content from Markdown files into the database.

Usage:
    python import_content.py --file chapter1_analysis.md --book-id 1 --chapter-num 1 --chapter-title "The Boy Who Lived"
"""

import re
import json
import argparse
import httpx
from pathlib import Path


API_BASE = "http://192.168.99.38:8000/api"


def parse_markdown_analysis(content: str) -> list:
    """Parse markdown analysis file into structured sentences.
    
    Supports nested grammar analysis format:
    - **[类型]**: target
      - detail 1
      - detail 2
    """
    sentences = []
    current_paragraph = None
    current_sentence = 0
    order_index = 0
    
    lines = content.split('\n')
    i = 0
    
    while i < len(lines):
        line = lines[i].strip()
        
        # Parse paragraph header: ### P01 (L007)
        para_match = re.match(r'^###\s+P(\d+)', line)
        if para_match:
            current_paragraph = int(para_match.group(1))
            current_sentence = 0
            i += 1
            continue
        
        # Parse quote block (original sentence)
        if line.startswith('> '):
            original_text = line[2:].strip()
            current_sentence += 1
            order_index += 1
            
            sentence_data = {
                'paragraph_num': current_paragraph or 1,
                'sentence_num': current_sentence,
                'order_index': order_index,
                'original_text': original_text,
                'translation': None,
                'grammar_analysis': [],
                'vocabulary': []
            }
            
            # Look ahead for translation, grammar, vocabulary
            i += 1
            while i < len(lines):
                next_line = lines[i].strip()
                
                # Stop at next quote or paragraph
                if next_line.startswith('> ') or next_line.startswith('### ') or next_line == '---':
                    break
                
                # Translation
                if next_line == '**翻译**':
                    i += 1
                    if i < len(lines):
                        sentence_data['translation'] = lines[i].strip()
                
                # Grammar - with nested structure support
                elif next_line == '**语法**':
                    i += 1
                    grammar_items = []
                    
                    while i < len(lines):
                        raw_line = lines[i]
                        stripped = raw_line.strip()
                        
                        # Stop conditions
                        if stripped.startswith('**') and not stripped.startswith('**['):
                            break
                        if stripped.startswith('> ') or stripped.startswith('### ') or stripped == '---':
                            break
                        if stripped == '':
                            i += 1
                            continue
                        
                        # Main grammar item - two formats supported:
                        # Format 1: - **[类型]**: target (with brackets)
                        # Format 2: - **类型**: target (without brackets)
                        if stripped.startswith('- **'):
                            current_item = None
                            
                            # Try format 1: - **[类型]**: target
                            grammar_match = re.match(r'-\s*\*\*\[([^\]]+)\]\*\*:\s*(.+)', stripped)
                            if grammar_match:
                                current_item = {
                                    'type': grammar_match.group(1),
                                    'target': grammar_match.group(2),
                                    'details': []
                                }
                            else:
                                # Try format 2: - **类型**: target (without brackets)
                                grammar_match2 = re.match(r'-\s*\*\*([^*\[]+)\*\*:\s*(.+)', stripped)
                                if grammar_match2:
                                    current_item = {
                                        'type': grammar_match2.group(1),
                                        'target': grammar_match2.group(2),
                                        'details': []
                                    }
                            
                            if current_item:
                                grammar_items.append(current_item)
                                i += 1
                                
                                # Collect nested details (indented with spaces)
                                while i < len(lines):
                                    detail_line = lines[i]
                                    # Check if indented (starts with spaces before -)
                                    if re.match(r'^  +- ', detail_line):
                                        detail_text = re.sub(r'^  +- ', '', detail_line).strip()
                                        current_item['details'].append(detail_text)
                                        i += 1
                                    else:
                                        break
                                continue
                            else:
                                i += 1
                                continue
                        
                        # Plain item without bold marker (rare)
                        elif stripped.startswith('- '):
                            note_text = stripped[2:]
                            grammar_items.append({
                                'type': 'note',
                                'target': note_text,
                                'details': []
                            })
                            i += 1
                            continue
                        
                        i += 1
                    
                    sentence_data['grammar_analysis'] = grammar_items
                    continue
                
                # Vocabulary - with multiple tag support
                elif next_line == '**词汇**':
                    i += 1
                    vocab_items = []
                    
                    while i < len(lines) and lines[i].strip().startswith('- '):
                        vocab_line = lines[i].strip()[2:]
                        
                        # Parse: `word` /IPA/ (pos.) [tag1] [tag2] definition
                        # Example: `hold with` /həʊld wɪð/ (phr.v.) [C1] [british] [idiom] 赞同
                        vocab_match = re.match(
                            r'`([^`]+)`\s*/([^/]+)/\s*\(([^)]+)\)\s*((?:\[[^\]]+\]\s*)*)(.*)',
                            vocab_line
                        )
                        if vocab_match:
                            word = vocab_match.group(1)
                            pronunciation = vocab_match.group(2)
                            pos = vocab_match.group(3)
                            tags_str = vocab_match.group(4).strip()
                            definition = vocab_match.group(5).strip()
                            
                            # Parse all tags: [C1] [british] [idiom] -> ['C1', 'british', 'idiom']
                            tags = re.findall(r'\[([^\]]+)\]', tags_str)
                            
                            # Extract CEFR level if present
                            level = ''
                            other_tags = []
                            for tag in tags:
                                if tag in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'proper']:
                                    level = tag
                                else:
                                    other_tags.append(tag)
                            
                            vocab_items.append({
                                'word': word,
                                'pronunciation': pronunciation,
                                'part_of_speech': pos,
                                'level': level,
                                'tags': other_tags,
                                'definition': definition
                            })
                        i += 1
                    
                    sentence_data['vocabulary'] = vocab_items
                    continue
                
                i += 1
            
            sentences.append(sentence_data)
            continue
        
        i += 1
    
    return sentences


def import_chapter(book_id: int, chapter_num: int, chapter_title: str, sentences: list, api_base: str = API_BASE):
    """Import chapter and sentences to API."""
    # Create chapter
    print(f"Creating chapter {chapter_num}: {chapter_title}")
    
    chapter_resp = httpx.post(
        f"{api_base}/chapters/",
        json={
            "book_id": book_id,
            "number": chapter_num,
            "title": chapter_title
        }
    )
    
    if chapter_resp.status_code != 200:
        # Try to get existing chapter
        book_resp = httpx.get(f"{api_base}/books/{book_id}")
        book = book_resp.json()
        chapter = next((c for c in book['chapters'] if c['number'] == chapter_num), None)
        if chapter:
            chapter_id = chapter['id']
            print(f"Using existing chapter ID: {chapter_id}")
        else:
            print(f"Failed to create chapter: {chapter_resp.text}")
            return
    else:
        chapter_id = chapter_resp.json()['id']
        print(f"Created chapter ID: {chapter_id}")
    
    # Import sentences
    print(f"Importing {len(sentences)} sentences...")
    
    for s in sentences:
        sentence_data = {
            "chapter_id": chapter_id,
            "paragraph_num": s['paragraph_num'],
            "sentence_num": s['sentence_num'],
            "order_index": s['order_index'],
            "original_text": s['original_text'],
            "translation": s['translation'],
            "grammar_analysis": s['grammar_analysis'],
            "vocabulary": s['vocabulary']
        }
        
        resp = httpx.post(f"{api_base}/sentences/", json=sentence_data)
        if resp.status_code == 200:
            print(f"  ✓ P{s['paragraph_num']:02d} S{s['sentence_num']}")
        else:
            print(f"  ✗ P{s['paragraph_num']:02d} S{s['sentence_num']}: {resp.text}")
    
    print(f"Done! Imported {len(sentences)} sentences.")


def main():
    parser = argparse.ArgumentParser(description='Import HP analysis content')
    parser.add_argument('--file', required=True, help='Markdown analysis file')
    parser.add_argument('--book-id', type=int, default=1, help='Book ID')
    parser.add_argument('--chapter-num', type=int, required=True, help='Chapter number')
    parser.add_argument('--chapter-title', required=True, help='Chapter title')
    parser.add_argument('--api', default=API_BASE, help='API base URL')
    
    args = parser.parse_args()
    
    # Update API base if provided
    api_url = args.api
    
    # Read file
    content = Path(args.file).read_text(encoding='utf-8')
    
    # Parse
    sentences = parse_markdown_analysis(content)
    print(f"Parsed {len(sentences)} sentences from {args.file}")
    
    if not sentences:
        print("No sentences found!")
        return
    
    # Preview
    print("\nPreview:")
    for s in sentences[:3]:
        print(f"  P{s['paragraph_num']:02d} S{s['sentence_num']}: {s['original_text'][:50]}...")
    
    # Confirm
    confirm = input("\nImport these sentences? [y/N] ")
    if confirm.lower() != 'y':
        print("Cancelled.")
        return
    
    # Import
    import_chapter(args.book_id, args.chapter_num, args.chapter_title, sentences, api_url)


if __name__ == '__main__':
    main()
