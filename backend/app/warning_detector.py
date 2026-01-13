"""
警告检测模块 v2

检测分句结果中可能需要人工审核的问题：
1. 句子过长（>80词）
2. 句子过短（<3词）
3. 引号未闭合（跟踪累计平衡状态）
4. 连续对话可能需要合并（多个引语之间没有归属语）
"""

import re
from typing import List, Dict, Tuple, Optional


# 对话归属动词
SPEECH_VERBS = {
    'said', 'says', 'asked', 'replied', 'answered', 'shouted', 'whispered',
    'muttered', 'murmured', 'cried', 'yelled', 'screamed', 'called',
    'exclaimed', 'added', 'continued', 'began', 'demanded', 'insisted',
    'suggested', 'explained', 'agreed', 'admitted', 'announced', 'declared',
    'remarked', 'observed', 'noted', 'commented', 'mentioned', 'repeated',
    'confirmed', 'denied', 'promised', 'warned', 'threatened', 'begged',
    'pleaded', 'urged', 'ordered', 'commanded', 'told', 'informed',
    'snapped', 'snarled', 'growled', 'hissed', 'spat', 'barked', 'roared',
    'bellowed', 'wailed', 'sobbed', 'sighed', 'breathed', 'gasped',
    'stammered', 'stuttered', 'mumbled', 'grumbled', 'grunted', 'groaned',
    'moaned', 'laughed', 'chuckled', 'giggled', 'grinned', 'smiled',
    'smirked', 'sneered', 'scoffed', 'mocked', 'retorted', 'countered',
    'argued', 'protested', 'objected', 'complained', 'wondered', 'thought',
    'mused', 'reflected', 'interrupted'
}

# 引号字符
QUOTE_CHARS = {'"', "'", '"', '"', ''', '''}


def is_dialogue_start(text: str) -> bool:
    """检查文本是否以引号开头"""
    text = text.strip()
    if not text:
        return False
    return text[0] in QUOTE_CHARS


def is_dialogue_end(text: str) -> bool:
    """检查文本是否以引号结尾"""
    text = text.strip()
    if not text:
        return False
    # 检查最后几个字符（考虑标点）
    for i in range(min(3, len(text))):
        if text[-(i+1)] in QUOTE_CHARS:
            return True
    return False


def has_attribution(text: str) -> bool:
    """检查文本是否包含归属语（如 said Harry）"""
    for verb in SPEECH_VERBS:
        # "said Harry" 或 "said the old man"
        if re.search(rf'\b{verb}\b\s+[A-Z]', text):
            return True
        # "Harry said" 或 "he said" (在引号外)
        if re.search(rf'["\'\u201d\u2019]\s*[,.]?\s*{verb}\b', text, re.IGNORECASE):
            return True
        if re.search(rf'\b{verb}\s*[,]?\s*["\'\u201c\u2018]', text, re.IGNORECASE):
            return True
    return False


def count_quote_balance(text: str) -> Tuple[int, int]:
    """
    计算文本中引号的平衡状态
    
    返回：(单引号平衡, 双引号平衡)
    - 正数表示有未闭合的开引号
    - 负数表示有多余的闭引号
    - 0 表示平衡
    
    核心策略：采用保守识别，只在非常明确的位置才识别为引号
    - 开引号：句首/标点后 + 紧跟字母（大写或特定模式）
    - 闭引号：紧跟在句末标点之后（.'  ,'  ?'  !'  …'  *'）
    - 其他情况：默认视为省略撇号
    """
    single_balance = 0
    double_balance = 0
    
    # 智能双引号可以直接计数（不用于缩写）
    double_balance += text.count('\u201C')   # 开双引号 "
    double_balance -= text.count('\u201D')   # 闭双引号 "
    
    # 注意：U+2018（开单引号）不再直接计数，而是通过规则判断
    # 因为有些省略形式如 'Snot (It's not) 使用 U+2018
    
    # 闭引号前的有效标点（包括省略号和斜体标记）
    CLOSE_QUOTE_PUNCTUATION = '.,?!;:–—…*'
    
    # 对于所有单引号字符，使用严格规则判断
    i = 0
    text_len = len(text)
    
    while i < text_len:
        char = text[i]
        
        # 处理 ASCII 双引号
        if char == '"':
            prev_char = text[i-1] if i > 0 else ' '
            if prev_char.isspace() or prev_char in '(\n-–—' or i == 0:
                double_balance += 1
            else:
                double_balance -= 1
            i += 1
            continue
        
        # 只处理可能是单引号的字符（包括U+2018开引号）
        if char not in ("'", '\u2019', '\u2018'):
            i += 1
            continue
        
        # 获取上下文
        prev_char = text[i-1] if i > 0 else '\n'
        next_char = text[i+1] if i < text_len - 1 else '\n'
        
        # ============================================
        # 特殊处理：U+2018 开单引号
        # ============================================
        if char == '\u2018':
            # 检查是否是句首省略形式如 'Snot, 'Twas
            if next_char.isalpha():
                word_after = ""
                j = i + 1
                while j < text_len and text[j].isalpha():
                    word_after += text[j]
                    j += 1
                word_lower = word_after.lower()
                # 首字母小写的省略形式（'em, 'er 等）
                first_char_lower = word_after[0].islower() if word_after else False
                # 特殊的大写开头省略形式（'Snot = It's not, 'Twas = It was）
                is_capital_elision = word_lower in ('snot', 'snothing', 'sright', 'swhat', 'sall',
                                                     'twas', 'tis', 'twere')
                if first_char_lower and word_lower in ('twas', 'tis', 'twere', 'cause', 'bout', 'gainst', 
                                  'cross', 'fore', 'til', 'neath', 'pon', 'round', 'mongst',
                                  'em', 'er', 'im', 'un', 'ave', 'ad', 'alf',
                                  'snot', 'snothing', 'sright', 'swhat', 'sall'):
                    # 小写省略形式，不是开引号
                    i += 1
                    continue
                if is_capital_elision:
                    # 大写省略形式，也不是开引号
                    i += 1
                    continue
            # 不是省略形式，是开引号
            single_balance += 1
            i += 1
            continue
        
        # ============================================
        # 规则1：明确的闭引号 - 紧跟在句末标点之后
        # 模式：.' ,' ?' !' –' —' …' *' 或句末的 '
        # 但要排除 *'大写字母 的情况（这是斜体开头的对话）
        # ============================================
        if prev_char in CLOSE_QUOTE_PUNCTUATION:
            # 特殊处理：*' 后面跟大写字母是开引号（斜体对话开头）
            if prev_char == '*' and next_char.isupper():
                # 这是 *'Oh 模式，是开引号
                single_balance += 1
                i += 1
                continue
            # 这是闭引号
            single_balance -= 1
            i += 1
            continue
        
        # ============================================
        # 规则1b：引号包围的词或短语（如 'Moon' 'the Seeker' 'Mimblewimble'）
        # 模式：开引号+内容+闭引号，这明显是引号包围的词/短语
        # 闭引号后面可以是空格、换行、标点或文本结束
        # 但要排除省略形式如 'An' (And), 'Las' (Last), 'Gallopin' (Galloping) 等
        # ============================================
        if prev_char.isalpha() and (next_char.isspace() or next_char == '\n' or next_char in '.,?!;:)' or i == text_len - 1):
            # 获取撇号前面的词（最后一个词）
            word_end = i
            word_start = i - 1
            while word_start > 0 and text[word_start-1].isalpha():
                word_start -= 1
            last_word = text[word_start:word_end].lower()
            
            # 先检查最后一个词是否是省略形式
            is_last_word_contraction = (
                # 单字母词如 O' (Of)
                len(last_word) == 1 or
                # 以 -in 结尾（如 lecturin', gallopin'）
                last_word.endswith('in') or
                # 短词以常见省略后缀结尾
                (len(last_word) <= 3 and last_word.endswith(('an', 'on', 'en', 'un', 'as', 'er', 'em', 'im', 'us'))) or
                # 已知省略词
                last_word in ('las', 'fer', 'ter', 'yer', 'ver', 'bout', 'gainst', 'tis', 'twas', 
                              'jus', 'don', 'won', 'bin', 'abou', 'wasn', 'didn', 'couldn', 'wouldn')
            )
            
            # 如果最后一个词是省略形式，这个撇号不是闭引号
            if is_last_word_contraction:
                i += 1
                continue
            
            # 向前搜索，寻找可能的开引号
            search_start = word_start - 1
            while search_start > 0 and text[search_start] not in '\u2018\u2019\n':
                search_start -= 1
            
            # 如果找到开引号，这是一个引号包围的词/短语
            if search_start >= 0 and text[search_start] == '\u2018':
                # 这是 'Word' 或 'some phrase' 格式，是闭引号
                single_balance -= 1
                i += 1
                continue
        
        # 注意：词尾的撇号（如 Dursleys', hours'）不应该被当作闭引号
        # 真正的闭引号前面一定是标点，所以这里不再处理"句末撇号"的情况
        
        # ============================================
        # 规则2：明确的开引号 - 在词首位置且后面是字母
        # 支持逗号后重新开始的对话 'Hello,' he said, 'world.'
        # 支持破折号开始的对话 '– INSULT...'
        # 支持斜体标记后的对话 *'Oh...'
        # ============================================
        if (prev_char.isspace() or prev_char in '(\n-–—""\u201C,*' or i == 0):
            # 检查后面是否是破折号+空格+大写字母（如 '– INSULT）
            if next_char in '-–—' and i + 2 < text_len:
                after_dash = text[i+2] if i + 2 < text_len else ' '
                if after_dash.isspace() and i + 3 < text_len and text[i+3].isupper():
                    # '– A 模式，是开引号
                    single_balance += 1
                    i += 1
                    continue
            
            if next_char.isalpha():
                # 检查是否是 'em, 'er, 'im 等省略形式（必须首字母小写）
                if i + 2 < text_len and text[i+1].islower():
                    two_chars = text[i+1:i+3].lower()
                    if two_chars in ('em', 'er', 'im', 'un', 'is', 'av', 'ad', 'ar'):
                        # 后面检查是否是词尾
                        end_pos = i + 3
                        while end_pos < text_len and text[end_pos].isalpha():
                            end_pos += 1
                        word_after = text[i+1:end_pos].lower()
                        if word_after in ('em', 'er', 'im', 'un', 'is'):
                            # 确实是省略形式
                            i += 1
                            continue
                
                # 检查是否是 'twas, 'tis, 'cause, 'bout 等省略形式（必须首字母小写）
                if text[i+1].islower():
                    word_after = ""
                    j = i + 1
                    while j < text_len and text[j].isalpha():
                        word_after += text[j].lower()
                        j += 1
                    if word_after in ('twas', 'tis', 'twere', 'cause', 'bout', 'gainst', 
                                      'cross', 'fore', 'til', 'neath', 'pon', 'round', 'mongst',
                                      'em', 'er', 'im', 'un', 'ave', 'ad', 'alf',
                                      'snot', 'snothing', 'sright', 'swhat', 'sall'):
                        # 省略形式
                        i += 1
                        continue
                
                # 不是省略形式，是开引号
                single_balance += 1
                i += 1
                continue
        
        # ============================================
        # 规则3：词中间的撇号 - 缩写或省略
        # 如 don't, can't, it's, myst'ry 等
        # ============================================
        if prev_char.isalpha() and next_char.isalpha():
            # 词中间，是缩写
            i += 1
            continue
        
        # ============================================
        # 规则4：词尾的撇号 - 省略形式
        # 如 somethin', an', don', goin', abou' 等
        # ============================================
        if prev_char.isalpha() and (next_char.isspace() or next_char in '.,?!;:)\n-–—…*' or i == text_len - 1):
            # 词尾撇号，几乎总是省略形式
            i += 1
            continue
        
        # ============================================
        # 规则5：所有格 's 或 s'
        # ============================================
        if prev_char == 's' and (next_char.isspace() or next_char in '.,?!;:)\n-–—'):
            # students' 形式的所有格
            i += 1
            continue
        if prev_char.isalpha() and next_char == 's':
            # Harry's 形式的所有格
            if i + 2 >= text_len or not text[i+2].isalpha():
                i += 1
                continue
        
        # ============================================
        # 规则6：其他情况 - 保守处理，视为省略
        # ============================================
        i += 1
    
    return single_balance, double_balance


def format_quote_balance(single: int, double: int) -> str:
    """
    格式化引号平衡状态为显示字符串
    
    例如：
    - +1' 表示有1个未闭合的单引号
    - -1" 表示有1个多余的双引号闭合
    - +1' +2" 表示有1个未闭合单引号和2个未闭合双引号
    """
    parts = []
    
    if single != 0:
        sign = '+' if single > 0 else ''
        parts.append(f"{sign}{single}'")
    
    if double != 0:
        sign = '+' if double > 0 else ''
        parts.append(f'{sign}{double}"')
    
    if not parts:
        return ""
    
    return " ".join(parts)


def detect_quote_groups(balance_info: List[Dict], max_group_size: int = 10) -> List[Tuple[int, int]]:
    """
    检测引号区间（从开引号到对应闭引号的范围）
    
    参数：
        balance_info: 每句的引号平衡信息
        max_group_size: 最大区间大小，超过此值不视为有效区间
    
    返回：[(start_idx, end_idx), ...] 表示每个引号区间
    
    注意：超过 max_group_size 的区间不会被返回，这些句子会被标记为
    普通的"未闭合/多余闭合"警告，而不是引号区间警告
    """
    groups = []
    n = len(balance_info)
    
    # 跟踪单引号区间
    i = 0
    while i < n:
        info = balance_info[i]
        if info['single'] > 0:
            # 找到开引号，寻找对应的闭引号
            start = i
            target_close = info['single']  # 需要找到这么多个闭引号
            found_close = 0
            j = i + 1
            
            # 限制搜索范围，避免产生超长区间
            max_search = min(n, i + max_group_size + 1)
            
            while j < max_search and found_close < target_close:
                if balance_info[j]['single'] < 0:
                    found_close += abs(balance_info[j]['single'])
                elif balance_info[j]['single'] > 0:
                    # 嵌套的开引号，增加需要找的闭引号数
                    target_close += balance_info[j]['single']
                j += 1
            
            if found_close >= target_close and j > start + 1 and (j - 1 - start + 1) <= max_group_size:
                # 找到了完整的区间，且区间大小在限制范围内
                groups.append((start, j - 1))
            i = j if found_close >= target_close else i + 1
        else:
            i += 1
    
    return groups


def add_warnings(sentences: List[Dict]) -> Tuple[List[Dict], int]:
    """
    为句子列表添加警告标记和引号平衡状态
    
    返回：(带警告的句子列表, 警告总数)
    
    每个句子会添加以下字段：
    - warning: 警告消息
    - warning_type: 警告类型
    - quote_balance: 本句引号平衡 (single, double)
    - quote_balance_display: 显示用的平衡状态 如 "+1'"
    - cumulative_quote_balance: 累计引号平衡
    - quote_group: 引号区间信息 {group_id, position, size} 或 None
    """
    warning_count = 0
    result = []
    
    # 累计平衡状态
    cumulative_single = 0
    cumulative_double = 0
    
    # 第一遍：计算每句的引号平衡和累计状态
    balance_info = []
    for sent in sentences:
        text = sent.get('text', '')
        single, double = count_quote_balance(text)
        
        # 更新累计状态
        cumulative_single += single
        cumulative_double += double
        
        balance_info.append({
            'single': single,
            'double': double,
            'cumulative_single': cumulative_single,
            'cumulative_double': cumulative_double,
        })
    
    # 第二遍：检测引号区间
    quote_groups = detect_quote_groups(balance_info)
    
    # 创建索引到区间的映射
    idx_to_group = {}
    for group_id, (start, end) in enumerate(quote_groups):
        group_size = end - start + 1
        for i in range(start, end + 1):
            idx_to_group[i] = {
                'group_id': group_id,
                'position': i - start + 1,
                'size': group_size,
                'start': start,
                'end': end,
            }
    
    # 第三遍：标记引号问题和其他警告
    for idx, sent in enumerate(sentences):
        text = sent.get('text', '')
        # 清除旧的警告，总是重新计算
        warning = None
        warning_type = None
        
        info = balance_info[idx]
        single = info['single']
        double = info['double']
        cum_single = info['cumulative_single']
        cum_double = info['cumulative_double']
        
        # 生成显示用的平衡状态
        balance_display = format_quote_balance(single, double)
        
        # 获取引号区间信息
        quote_group = idx_to_group.get(idx)
        
        # 计算警告
        word_count = len(text.split())
        
        # 检查是否在引号区间内
        if quote_group and quote_group['size'] > 1:
            pos = quote_group['position']
            size = quote_group['size']
            if single > 0:
                warning = f"引号区间 ({pos}/{size})，开引号，需要与后续句子合并"
                warning_type = "quote_group_start"
            elif single < 0:
                warning = f"引号区间 ({pos}/{size})，闭引号，需要与前面句子合并"
                warning_type = "quote_group_end"
            else:
                warning = f"引号区间 ({pos}/{size})，在未闭合引号内"
                warning_type = "quote_group_middle"
            warning_count += 1
        
        # 检查独立的引号问题（不在区间内）
        elif single != 0 or double != 0:
            if single > 0 or double > 0:
                warning = f"引号未闭合 ({balance_display})，后续句子可能需要合并"
                warning_type = "quote_unclosed"
            else:
                warning = f"多余闭引号 ({balance_display})，可能需要与前句合并"
                warning_type = "quote_extra_close"
            warning_count += 1
        
        # 检查句子长度
        elif word_count > 80:
            warning = f"句子较长（{word_count} 词），建议拆分"
            warning_type = "long_sentence"
            warning_count += 1
        elif word_count < 3 and not is_dialogue_start(text):
            warning = "句子较短，可能需要合并"
            warning_type = "short_sentence"
            warning_count += 1
        
        result.append({
            **sent,
            'warning': warning,
            'warning_type': warning_type,
            'quote_balance': (single, double),
            'quote_balance_display': balance_display,
            'cumulative_quote_balance': (cum_single, cum_double),
            'quote_group': quote_group,
        })
    
    return result, warning_count


def recount_warnings(sentences: List[Dict]) -> int:
    """重新计算警告数量"""
    return sum(1 for s in sentences if s.get('warning'))


# 测试
if __name__ == '__main__':
    test_sentences = [
        {'index': 1, 'text': "'You don't mean – you can't mean the people who live here?' cried Professor McGonagall."},
        {'index': 2, 'text': "'Dumbledore – you can't."},
        {'index': 3, 'text': "I've been watching them all day."},
        {'index': 4, 'text': "You couldn't find two people who are less like us."},
        {'index': 5, 'text': "And they've got this son – I saw him kicking his mother."},
        {'index': 6, 'text': "Harry Potter come and live here!'"},
        {'index': 7, 'text': "'It's the best place for him,' said Dumbledore firmly."},
        {'index': 8, 'text': "'His aunt and uncle will be able to explain everything.'"},
    ]
    
    result, count = add_warnings(test_sentences)
    
    print(f"检测到 {count} 个警告:\n")
    print("=" * 80)
    for s in result:
        balance_str = s.get('quote_balance_display', '')
        balance_tag = f"[{balance_str}]" if balance_str else "[  0]"
        warning_mark = "⚠️" if s.get('warning') else "  "
        
        text_preview = s['text'][:50] + "..." if len(s['text']) > 50 else s['text']
        print(f"#{s['index']:2d} {balance_tag:>8} {warning_mark} {text_preview}")
        
        if s.get('warning'):
            print(f"    └─ {s['warning']}")
        print()
