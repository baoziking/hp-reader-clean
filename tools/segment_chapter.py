#!/usr/bin/env python3
"""
预分句脚本 - 由 Claude Code 执行
将原文分割成段落和句子，保存到 SegmentTask
"""
import re
import json
import urllib.request
import sys

def segment_text(text):
    """对原文进行分句处理"""
    # 清理标题和分隔符
    lines = []
    for line in text.split("\n"):
        # 跳过 Markdown 标题
        if line.startswith("#"):
            continue
        # 跳过分隔符
        if line.strip() == "*" or line.startswith("---"):
            continue
        lines.append(line)

    text = "\n".join(lines)

    # 按段落分割（双换行）
    raw_paras = text.split("\n\n")
    paragraphs = [p.strip() for p in raw_paras if p.strip() and len(p.strip()) > 10]

    result = {"paragraphs": []}
    para_num = 1

    for para in paragraphs:
        # 跳过纯斜体段落（信件地址等）- 但保留多行的
        if para.startswith("*") and para.endswith("*") and para.count("\n") == 0 and len(para) < 100:
            continue

        # 分句 - 按句子结束符分割，但要处理引号
        # 简单策略：按 . ! ? 后跟空格或换行分割
        parts = re.split(r'(?<=[.!?])\s+', para)

        sentences = []
        for s in parts:
            s = s.strip()
            if s and len(s) > 3:
                sentences.append({"text": s, "warning": None})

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

    # 获取原文
    url = f"http://localhost:8000/api/admin/originals/{book_id}/chapter/{chapter_num}"
    resp = urllib.request.urlopen(url)
    data = json.loads(resp.read().decode())
    text = data.get("original_text", "")

    if not text:
        print(f"Error: Chapter {chapter_num} has no original text")
        sys.exit(1)

    print(f"原文长度: {len(text)} 字符")

    # 分句
    result = segment_text(text)

    # 统计
    total_sentences = sum(len(p["sentences"]) for p in result["paragraphs"])
    print(f"预分句完成: {len(result['paragraphs'])} 段落, {total_sentences} 句子")

    # 显示前几个段落
    print("\n预览:")
    for p in result["paragraphs"][:5]:
        print(f"\n### P{p['paragraph_num']:02d} ({len(p['sentences'])} 句)")
        for i, s in enumerate(p["sentences"][:2], 1):
            txt = s["text"][:70] + "..." if len(s["text"]) > 70 else s["text"]
            print(f"  {i}. {txt}")
        if len(p["sentences"]) > 2:
            print(f"  ... 还有 {len(p['sentences'])-2} 句")

    # 保存到文件
    output_file = f"/tmp/segment_b{book_id}_ch{chapter_num}.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n分句结果已保存到: {output_file}")

    # 输出 JSON 供后续使用
    print("\n=== JSON OUTPUT ===")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
