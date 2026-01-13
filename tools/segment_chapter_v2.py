#!/usr/bin/env python3
"""
预分句脚本 v2 - 修复版，保留所有内容
"""
import re
import json
import urllib.request
import sys

def segment_text(text):
    """对原文进行分句处理 - 保留所有内容"""
    lines = []
    for line in text.split("\n"):
        # 只跳过 Markdown 标题和章节分隔符
        if line.startswith("# ") or line.startswith("## ") or line.startswith("### ") or line.startswith("#### "):
            continue
        if line.strip() == "---" or line.strip() == "*":
            continue
        lines.append(line)

    text = "\n".join(lines)
    raw_paras = text.split("\n\n")

    result = {"paragraphs": []}
    para_num = 1

    for para in raw_paras:
        para = para.strip()
        if not para:
            continue

        # 短段落、斜体、全大写 - 作为单句保留
        if len(para) < 50 or para.startswith("*") or para.isupper():
            sentences = [{"text": para, "warning": None}]
        else:
            parts = re.split(r"(?<=[.!?])\s+", para)
            sentences = [{"text": s.strip(), "warning": None} for s in parts if s.strip()]

        if sentences:
            result["paragraphs"].append({
                "paragraph_num": para_num,
                "sentences": sentences
            })
            para_num += 1

    return result


def main():
    book_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chapter_num = int(sys.argv[2]) if len(sys.argv) > 2 else 3

    url = f"http://localhost:8000/api/admin/originals/{book_id}/chapter/{chapter_num}"
    resp = urllib.request.urlopen(url)
    data = json.loads(resp.read().decode())
    text = data.get("original_text", "")

    if not text:
        print(f"Error: No original text")
        sys.exit(1)

    print(f"原文长度: {len(text)} 字符")

    result = segment_text(text)
    total_sentences = sum(len(p["sentences"]) for p in result["paragraphs"])
    print(f"预分句完成: {len(result['paragraphs'])} 段落, {total_sentences} 句子")

    # 检查关键内容
    all_text = " ".join(s["text"] for p in result["paragraphs"] for s in p["sentences"])
    check_items = ["*Mr H. Potter*", "*The Cupboard under the Stairs*", "'But –'", "BOOM."]
    for item in check_items:
        status = "✓" if item in all_text else "✗"
        print(f"{status} {item}")

    output_file = f"/tmp/segment_b{book_id}_ch{chapter_num}_v2.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"已保存到: {output_file}")


if __name__ == "__main__":
    main()
