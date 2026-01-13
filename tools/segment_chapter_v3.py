#!/usr/bin/env python3
"""
预分句脚本 v3 - 基于用户分句逻辑优化
核心规则：
1. 对话+归属语合并
2. 同一说话人多轮对话合并
3. 对话+后续动作合并（Then...）
4. 快速对话交替保持独立
5. 信件地址多行保留
6. 叙述段落按标准分句
"""
import re
import json
import urllib.request
import sys

# Unicode 引号
LEFT_SINGLE = '\u2018'  # '
RIGHT_SINGLE = '\u2019'  # '
EN_DASH = '\u2013'  # –


def segment_text(text):
    """对原文进行分句处理 - 优化版"""
    lines = []
    for line in text.split("\n"):
        # 跳过 Markdown 标题和章节分隔符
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

        sentences = segment_paragraph(para)

        if sentences:
            result["paragraphs"].append({
                "paragraph_num": para_num,
                "sentences": sentences
            })
            para_num += 1

    return result


def segment_paragraph(para):
    """对单个段落进行分句"""
    sentences = []

    # 规则1: 信件地址格式（包含多行斜体）
    if para.count('\n') >= 2 and '*' in para:
        # 检查是否是信件地址格式
        italic_lines = sum(1 for line in para.split('\n') if line.strip().startswith('*') and line.strip().endswith('*'))
        if italic_lines >= 2:
            sentences.append({"text": para, "warning": None})
            return sentences

    # 规则2: 短段落（< 50 字符）保持完整
    if len(para) < 50:
        sentences.append({"text": para, "warning": None})
        return sentences

    # 规则3: 全大写段落（如 BOOM.）保持完整
    if para.replace('.', '').replace('!', '').replace(' ', '').isupper():
        sentences.append({"text": para, "warning": None})
        return sentences

    # 规则4: 纯斜体段落保持完整
    if para.startswith('*') and para.endswith('*') and para.count('\n') == 0:
        sentences.append({"text": para, "warning": None})
        return sentences

    # 规则5: 对话段落特殊处理
    # 检测真正的对话（'内容'），而非所有格（Dudley's）
    if is_dialogue_paragraph(para):
        sentences = segment_dialogue_paragraph(para)
        return sentences

    # 规则6: 普通叙述段落 - 按句末标点分句
    parts = re.split(r'(?<=[.!?])\s+', para)

    for part in parts:
        part = part.strip()
        if part:
            sentences.append({"text": part, "warning": None})

    return sentences


def is_dialogue_paragraph(para):
    """检测段落是否包含真正的对话（而非所有格）"""
    # 真正的对话模式：'内容' 或 以 ' 开头
    # 排除所有格：word's

    # 检查是否以对话开头
    if para.startswith(LEFT_SINGLE):
        return True

    # 检查是否包含对话模式 'xxx' (至少3个字符在引号内)
    dialogue_pattern = re.compile(
        LEFT_SINGLE + r'.{3,}?' + RIGHT_SINGLE,
        re.DOTALL
    )
    if dialogue_pattern.search(para):
        return True

    # 检查是否有归属语模式：' said, ' asked 等
    attribution_pattern = re.compile(
        RIGHT_SINGLE + r'\s+(said|asked|shouted|snapped|replied|whispered|yelled|told|screamed|roared|muttered|groaned|gasped|informed|cried|demanded)',
        re.I
    )
    if attribution_pattern.search(para):
        return True

    return False


def segment_dialogue_paragraph(para):
    """处理包含对话的段落"""
    sentences = []

    # 检查是否是纯对话（无归属语）
    has_attribution = bool(re.search(
        r'(said|asked|shouted|snapped|replied|whispered|yelled|told|screamed|roared|muttered|groaned|gasped|informed|cried|demanded|pleaded)',
        para, re.I
    ))

    # 检查是否有后续动作（Then...）
    has_then_action = ' Then ' in para or ' then ' in para

    # 统计对话开始次数（同一说话人可能有多轮对话）
    dialogue_starts = para.count(LEFT_SINGLE)

    # 规则: 对话+归属语+可能的后续动作 → 整段保留
    if has_attribution:
        # 检查是否应该在某处分句
        # 如果对话后有明显的场景转换（新段落），可能需要分句
        # 但通常保持整段
        sentences.append({"text": para, "warning": None})
        return sentences

    # 规则: 纯对话（无归属语）且较短 → 保持完整
    if not has_attribution and len(para) < 100:
        sentences.append({"text": para, "warning": None})
        return sentences

    # 其他情况：尝试智能分句
    # 但对于复杂情况，可能需要人工调整
    sentences.append({"text": para, "warning": None})
    return sentences


def main():
    book_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chapter_num = int(sys.argv[2]) if len(sys.argv) > 2 else 3

    url = f"http://192.168.99.38:8000/api/admin/originals/{book_id}/chapter/{chapter_num}"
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
    check_items = ["*Mr H. Potter*", "*The Cupboard under the Stairs*", "'But", "BOOM."]
    for item in check_items:
        status = "[OK]" if item in all_text else "[MISS]"
        print(f"{status} {item}")

    output_file = f"tmp/segment_b{book_id}_ch{chapter_num}_v3.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"已保存到: {output_file}")


if __name__ == "__main__":
    main()
