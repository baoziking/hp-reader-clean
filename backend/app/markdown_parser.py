"""
Markdown 分析结果解析器

解析 DeepSeek 输出的 Markdown 格式分析结果，提取结构化数据。
"""

import re
from typing import List, Dict, Any, Optional


def parse_markdown_analysis(content: str) -> Dict[str, Any]:
    """
    解析 Markdown 格式的分析结果
    """
    result = {
        "original": "",
        "phonetics": "",
        "translation": "",
        "sentences": [],
        "vocabulary": []
    }

    # 提取各部分内容 - 只匹配行首的 [Section]
    sections = _extract_sections(content)

    result["original"] = sections.get("original", "").strip()
    result["phonetics"] = _normalize_phonetics(sections.get("phonetics", "").strip())
    result["translation"] = sections.get("translation", "").strip()

    if "sentence analysis" in sections:
        result["sentences"] = _parse_sentences(sections["sentence analysis"])

    if "key vocabulary" in sections:
        result["vocabulary"] = _parse_vocabulary(sections["key vocabulary"])

    return result


def _normalize_phonetics(phonetics: str) -> str:
    """
    规范化 phonetics 格式:
    - 将 TAB 和多余空格规范化
    - 确保格式为: word /ipa/    word2 /ipa2/ (1个空格+4个空格分隔)
    """
    if not phonetics:
        return ""

    # 1. 将所有 TAB 替换为4个空格
    normalized = phonetics.replace('\t', '    ')

    # 2. 规范化: /后面的空格统一为4个 (词条分隔)
    normalized = re.sub(r'/\s+', '/    ', normalized)

    # 3. 规范化: /前面的空格统一为1个 (word和ipa之间)
    normalized = re.sub(r'\s+/', ' /', normalized)

    return normalized.strip()


def _extract_sections(content: str) -> Dict[str, str]:
    """提取各个 section 的内容 - 只匹配行首的 [Section Name]"""
    sections = {}

    # 匹配行首的 [Section Name] (可能有前导空格)
    section_pattern = r'^\s*\[(Original|Phonetics|Translation|Sentence Analysis|Key Vocabulary)\]\s*$'

    lines = content.split('\n')
    current_section = None
    current_lines = []

    for line in lines:
        match = re.match(section_pattern, line, re.IGNORECASE)
        if match:
            # 保存之前的 section
            if current_section:
                sections[current_section] = '\n'.join(current_lines).strip()
            current_section = match.group(1).lower()
            current_lines = []
        elif current_section:
            current_lines.append(line)

    # 保存最后一个 section
    if current_section:
        sections[current_section] = '\n'.join(current_lines).strip()

    return sections


def _parse_sentences(content: str) -> List[Dict[str, Any]]:
    """解析 Sentence Analysis 部分"""
    sentences = []

    # 按 "Sentence N:" 分割，使用更宽松的匹配
    # 找到所有 Sentence N: 的位置
    pattern = r'Sentence\s+(\d+)\s*[:：]'
    matches = list(re.finditer(pattern, content))

    for i, match in enumerate(matches):
        index = int(match.group(1))
        start = match.end()

        # 找到下一个 Sentence 或末尾
        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(content)

        block = content[start:end].strip()

        sentence_data = {
            "index": index,
            "text": "",
            "grammar": []
        }

        # 分离原句和语法部分
        lines = block.split('\n')

        # 第一行是原句
        if lines:
            first_line = lines[0].strip()
            # 跳过空行和分隔符
            line_idx = 0
            while line_idx < len(lines) and (not lines[line_idx].strip() or lines[line_idx].strip() == '---'):
                line_idx += 1
            if line_idx < len(lines):
                sentence_data["text"] = lines[line_idx].strip()

        # 找 Grammar 部分
        grammar_start = -1
        for j, line in enumerate(lines):
            if line.strip().lower() == 'grammar':
                grammar_start = j + 1
                break

        if grammar_start > 0:
            grammar_lines = lines[grammar_start:]
            sentence_data["grammar"] = _parse_grammar(grammar_lines)

        if sentence_data["text"]:  # 只添加有内容的句子
            sentences.append(sentence_data)

    return sentences


def _parse_grammar(lines: List[str]) -> List[Dict[str, Any]]:
    """解析语法分析部分"""
    grammar_items = []
    current_item = None

    for line in lines:
        # 遇到分隔符就停止
        if line.strip() == '---':
            break

        stripped = line.strip()
        if not stripped:
            continue

        # 检查缩进级别
        indent = len(line) - len(line.lstrip())

        # 主语法点: - [类型]: 描述 或 - [类型]：描述
        main_match = re.match(r'^-\s*\[([^\]]+)\]\s*[:：]\s*(.*)$', stripped)
        if main_match:
            if current_item:
                grammar_items.append(current_item)
            current_item = {
                "type": main_match.group(1),
                "description": main_match.group(2).strip(),
                "details": []
            }
            continue

        # 子项说明: 缩进的 - 开头
        if current_item and stripped.startswith('-') and indent > 0:
            detail = stripped[1:].strip()
            if detail:
                current_item["details"].append(detail)

    if current_item:
        grammar_items.append(current_item)

    return grammar_items


def _parse_vocabulary(content: str) -> List[Dict[str, Any]]:
    """解析词汇部分"""
    vocabulary = []

    for line in content.split('\n'):
        stripped = line.strip()
        if not stripped or stripped == '---':
            continue
        if not stripped.startswith('-'):
            continue

        # 去掉开头的 -
        vocab_line = stripped[1:].strip()

        # 匹配: word /ipa/ (pos) [level] [tag1] [tag2] 释义
        # 分步解析更可靠
        word = ""
        ipa = ""
        pos = ""
        level = ""
        tags = []
        definition = ""

        # 提取 word (第一个单词或短语，直到 /)
        word_match = re.match(r'^(.+?)\s+/([^/]+)/', vocab_line)
        if word_match:
            word = word_match.group(1).strip()
            ipa = word_match.group(2).strip()
            rest = vocab_line[word_match.end():].strip()

            # 提取 (pos)
            pos_match = re.match(r'^\(([^)]+)\)\s*', rest)
            if pos_match:
                pos = pos_match.group(1).strip()
                rest = rest[pos_match.end():].strip()

            # 提取所有 [xxx] 标签
            while True:
                tag_match = re.match(r'^\[([^\]]+)\]\s*', rest)
                if tag_match:
                    tag = tag_match.group(1).strip()
                    # 判断是 level 还是 tag
                    if tag.upper() in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'NA']:
                        level = tag.upper()
                    else:
                        tags.append(tag.lower())
                    rest = rest[tag_match.end():].strip()
                else:
                    break

            # 剩下的是释义
            definition = rest

            vocabulary.append({
                "word": word,
                "ipa": f"/{ipa}/",
                "pos": pos,
                "level": level,
                "tags": tags,
                "def": definition
            })

    return vocabulary


def convert_to_import_format(parsed: Dict[str, Any], paragraph_num: int) -> List[Dict[str, Any]]:
    """
    将解析结果转换为导入格式
    """
    sentences = []

    for i, sent in enumerate(parsed["sentences"]):
        sentence_data = {
            "paragraph_num": paragraph_num,
            "sentence_num": sent["index"],
            "original_text": sent["text"],
            "translation": parsed["translation"],
            "grammar_analysis": sent["grammar"],
            "vocabulary": parsed["vocabulary"] if i == 0 else [],
            "phonetics": parsed["phonetics"] if i == 0 else ""
        }
        sentences.append(sentence_data)

    return sentences
