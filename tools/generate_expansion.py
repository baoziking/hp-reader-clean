#!/usr/bin/env python3
"""
批量生成拓展例句脚本
为 Book 1 Chapter 3 的所有语法点生成 B2-C1 级别的拓展例句
"""

import json
import time
import sys
import urllib.request
import urllib.error

# 配置
SERVER_URL = "http://192.168.99.38:8000"
BOOK_ID = 1
CHAPTER_NUM = 3
DELAY_BETWEEN_REQUESTS = 1.5  # 请求间隔(秒)，避免 API 限流


def get_sentences():
    """获取章节所有句子"""
    url = f"{SERVER_URL}/api/admin/sentences/{BOOK_ID}/chapter/{CHAPTER_NUM}"
    resp = urllib.request.urlopen(url)
    data = json.loads(resp.read().decode())
    # API 返回 {"sentences": [...], "count": N}
    if isinstance(data, dict) and 'sentences' in data:
        return data['sentences']
    return data


def expand_grammar(grammar_type, grammar_target, original_sentence):
    """调用 API 生成拓展例句"""
    url = f"{SERVER_URL}/api/grammar/expand"
    data = json.dumps({
        "grammar_type": grammar_type,
        "grammar_target": grammar_target,
        "original_sentence": original_sentence
    }).encode('utf-8')

    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    try:
        resp = urllib.request.urlopen(req, timeout=90)
        return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        print(f"  [ERROR] HTTP {e.code}: {e.read().decode()[:100]}")
        return None
    except Exception as e:
        print(f"  [ERROR] {str(e)}")
        return None


def update_grammar(sentence_id, grammar_analysis):
    """更新句子的语法分析"""
    url = f"{SERVER_URL}/api/admin/sentences/{sentence_id}/grammar"
    # API 期望格式: {"grammar_analysis": [...]}
    data = json.dumps({"grammar_analysis": grammar_analysis}).encode('utf-8')

    req = urllib.request.Request(
        url,
        data=data,
        method='PUT',
        headers={"Content-Type": "application/json"}
    )

    try:
        resp = urllib.request.urlopen(req, timeout=30)
        return True
    except urllib.error.HTTPError as e:
        print(f"  [ERROR] Update failed: HTTP {e.code}")
        return False
    except Exception as e:
        print(f"  [ERROR] Update failed: {str(e)}")
        return False


def process_sentence(sentence, force_regenerate=False):
    """处理单个句子的所有语法点"""
    sentence_id = sentence['id']
    order_index = sentence['order_index']
    original_text = sentence['original_text']
    grammar_analysis = sentence.get('grammar_analysis') or []

    if not grammar_analysis:
        return 0

    updated = False
    points_processed = 0

    for i, grammar in enumerate(grammar_analysis):
        grammar_type = grammar.get('type', '')
        grammar_target = grammar.get('target', '')
        has_expansion = grammar.get('expansion') is not None

        # 跳过已有拓展的（除非强制重新生成）
        if has_expansion and not force_regenerate:
            continue

        print(f"  [{i+1}/{len(grammar_analysis)}] {grammar_type}: {grammar_target[:30]}...")

        # 生成拓展例句
        result = expand_grammar(grammar_type, grammar_target, original_text)

        if result and result.get('sentences'):
            grammar_analysis[i]['expansion'] = {
                "explanation": result.get('explanation', ''),
                "examples": [
                    {
                        "english": s.get('english', ''),
                        "chinese": s.get('chinese', ''),
                        "level": s.get('level', 'B2'),
                        "highlight": s.get('highlight', '')
                    }
                    for s in result.get('sentences', [])
                ]
            }
            updated = True
            points_processed += 1
            print(f"    -> 生成 {len(result['sentences'])} 条例句")
        else:
            print(f"    -> 生成失败")

        time.sleep(DELAY_BETWEEN_REQUESTS)

    # 更新数据库
    if updated:
        if update_grammar(sentence_id, grammar_analysis):
            print(f"  [OK] L{order_index:03d} 已更新")
        else:
            print(f"  [FAIL] L{order_index:03d} 更新失败")

    return points_processed


def main():
    # 命令行参数
    start_index = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    end_index = int(sys.argv[2]) if len(sys.argv) > 2 else 999
    force_regenerate = '--force' in sys.argv

    print(f"=== 拓展例句生成脚本 ===")
    print(f"范围: L{start_index:03d} - L{end_index:03d}")
    print(f"强制重新生成: {force_regenerate}")
    print()

    # 获取句子
    print("获取句子数据...")
    sentences = get_sentences()
    print(f"共 {len(sentences)} 句")
    print()

    # 过滤范围
    sentences_to_process = [
        s for s in sentences
        if start_index <= s['order_index'] <= end_index
    ]

    print(f"处理 {len(sentences_to_process)} 句 (L{start_index:03d}-L{end_index:03d})")
    print("-" * 50)

    total_processed = 0

    for s in sentences_to_process:
        order_index = s['order_index']
        print(f"\nL{order_index:03d}: {s['original_text'][:50]}...")

        # L001-L005 强制重新生成
        force = force_regenerate or (1 <= order_index <= 5)
        points = process_sentence(s, force_regenerate=force)
        total_processed += points

    print()
    print("=" * 50)
    print(f"完成! 共处理 {total_processed} 个语法点")


if __name__ == "__main__":
    main()
