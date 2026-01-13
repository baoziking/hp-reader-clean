"""
统一分句器 v2.0

核心策略：
1. 在引号内的句号不分句（保持对话完整）
2. 只在以下位置分句：
   - 引号外的句号/问号/感叹号后
   - 归属语后面跟新的开引号时
3. 正确处理缩写词（Mr. Mrs. Dr. 等）
4. 正确处理省略形式（'Snot, 'twas 等）
"""

import re
from typing import List, Dict, Tuple, Optional


# 常见对话动词
SPEECH_VERBS = {
    'said', 'says', 'asked', 'replied', 'answered', 'shouted', 'whispered',
    'muttered', 'murmured', 'cried', 'yelled', 'screamed', 'called',
    'exclaimed', 'added', 'continued', 'began', 'started', 'finished',
    'interrupted', 'demanded', 'insisted', 'suggested', 'explained',
    'agreed', 'admitted', 'announced', 'declared', 'remarked', 'observed',
    'noted', 'commented', 'mentioned', 'repeated', 'confirmed', 'denied',
    'promised', 'warned', 'threatened', 'begged', 'pleaded', 'urged',
    'ordered', 'commanded', 'instructed', 'told', 'informed', 'reminded',
    'assured', 'reassured', 'comforted', 'soothed', 'snapped', 'snarled',
    'growled', 'hissed', 'spat', 'barked', 'roared', 'bellowed', 'thundered',
    'boomed', 'wailed', 'sobbed', 'sighed', 'breathed', 'gasped', 'panted',
    'choked', 'stammered', 'stuttered', 'mumbled', 'grumbled', 'grunted',
    'groaned', 'moaned', 'laughed', 'chuckled', 'giggled', 'grinned',
    'smiled', 'smirked', 'sneered', 'scoffed', 'mocked', 'teased', 'joked',
    'quipped', 'retorted', 'countered', 'argued', 'protested', 'objected',
    'complained', 'wondered', 'pondered', 'thought', 'mused', 'reflected',
    'considered', 'decided', 'concluded', 'realized', 'understood',
    'remembered', 'recalled', 'recognized', 'noticed', 'chortled',
    'shivered', 'shrugged', 'nodded',
}

# 缩写词（后面的句点不表示句子结束）
ABBREVIATIONS = {
    'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr',
    'st', 'ave', 'rd', 'blvd',
    'jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec',
    'vs', 'etc', 'eg', 'ie', 'al', 'no', 'vol', 'rev', 'gen', 'col', 'lt', 'capt',
}

# 省略形式（开引号后面跟这些词时，不是真正的对话开始）
ELISION_WORDS = {
    'twas', 'tis', 'twere', 'cause', 'bout', 'gainst',
    'cross', 'fore', 'til', 'neath', 'pon', 'round', 'mongst',
    'em', 'er', 'im', 'un', 'ave', 'ad', 'alf',
    'snot', 'snothing', 'sright', 'swhat', 'sall',
}

# 引号字符
OPEN_SINGLE = '\u2018'   # '
CLOSE_SINGLE = '\u2019'  # '
OPEN_DOUBLE = '\u201c'   # "
CLOSE_DOUBLE = '\u201d'  # "
ASCII_QUOTE = "'"        # ASCII 单引号
ASCII_DOUBLE = '"'       # ASCII 双引号


class SentenceSplitter:
    """统一分句器 v2.0"""
    
    def split(self, text: str) -> List[Dict]:
        """
        分割文本为句子
        
        核心策略：
        1. 先按段落分割
        2. 在每个段落内，保持引号内的内容完整
        3. 只在引号外的句末标点处分句
        """
        if not text or not text.strip():
            return []
        
        # 1. 按段落分割
        paragraphs = self._split_paragraphs(text)
        
        # 2. 处理每个段落
        all_sentences = []
        for para in paragraphs:
            sentences = self._split_paragraph(para)
            all_sentences.extend(sentences)
        
        return all_sentences
    
    def _split_paragraphs(self, text: str) -> List[str]:
        """按空行分割段落

        重要：保留原文中除换行外的所有字符，确保逐字符匹配。
        """
        paragraphs = []
        current_lines = []

        for line in text.split('\n'):
            stripped = line.strip()

            # 跳过章节标题
            if re.match(r'^—?\s*CHAPTER\s+', stripped, re.IGNORECASE):
                continue
            if stripped.startswith('#'):
                continue

            # 空行或分隔符表示段落结束
            if not stripped or stripped == '*':
                if current_lines:
                    # 重要：用单个空格连接，不规范化原文空格
                    para = ' '.join(current_lines)
                    if para:
                        paragraphs.append(para)
                    current_lines = []
            else:
                current_lines.append(stripped)

        # 处理最后一个段落
        if current_lines:
            para = ' '.join(current_lines)
            if para:
                paragraphs.append(para)

        return paragraphs
    
    def _split_paragraph(self, para: str) -> List[Dict]:
        """
        分割单个段落
        
        核心规则：
        1. 跟踪引号状态
        2. 只在引号外的句末标点后分句
        3. 归属语和引语保持在一起
        """
        if not para:
            return []
        
        sentences = []
        current = ""
        i = 0
        n = len(para)
        
        # 引号状态
        quote_depth = 0  # 引号嵌套深度
        
        while i < n:
            char = para[i]
            prev_char = para[i-1] if i > 0 else ' '
            next_char = para[i+1] if i+1 < n else ' '
            
            current += char
            
            # 更新引号状态
            if char == OPEN_SINGLE:
                # 检查是否是省略形式
                if not self._is_elision(para, i):
                    quote_depth += 1
            elif char == OPEN_DOUBLE:
                quote_depth += 1
            elif char == CLOSE_SINGLE:
                # 检查是否是撇号还是闭引号
                if self._is_closing_quote(para, i):
                    quote_depth = max(0, quote_depth - 1)
            elif char == CLOSE_DOUBLE:
                quote_depth = max(0, quote_depth - 1)
            elif char == ASCII_QUOTE:
                # ASCII 单引号需要根据上下文判断
                if self._is_ascii_open_quote(para, i):
                    # 检查是否是省略形式
                    if not self._is_elision_ascii(para, i):
                        quote_depth += 1
                elif self._is_ascii_close_quote(para, i):
                    quote_depth = max(0, quote_depth - 1)
                # 否则是撇号，不改变状态
            elif char == ASCII_DOUBLE:
                # ASCII 双引号根据上下文判断
                if prev_char in ' \t\n.!?,;:–—([' or i == 0:
                    quote_depth += 1
                else:
                    quote_depth = max(0, quote_depth - 1)
            
            # 检查分句点（只在引号外）
            if char in '.!?' and quote_depth == 0:
                # 检查是否是缩写
                if char == '.' and self._is_abbreviation(para, i):
                    i += 1
                    continue
                
                # 向前查找可能的闭引号
                j = i + 1
                while j < n and para[j] in (CLOSE_SINGLE + CLOSE_DOUBLE + ASCII_QUOTE + ASCII_DOUBLE + '*'):
                    current += para[j]
                    if para[j] in (CLOSE_SINGLE, CLOSE_DOUBLE):
                        quote_depth = max(0, quote_depth - 1)
                    elif para[j] == ASCII_QUOTE and self._is_ascii_close_quote(para, j):
                        quote_depth = max(0, quote_depth - 1)
                    elif para[j] == ASCII_DOUBLE:
                        quote_depth = max(0, quote_depth - 1)
                    j += 1
                i = j - 1
                
                # 检查后面是否还有内容
                rest = para[i+1:].lstrip()
                
                if not rest:
                    # 段落结束
                    if current.strip():
                        sentences.append({'text': current.strip(), 'is_embedded': False})
                    current = ""
                elif self._should_split_here(current, rest, quote_depth):
                    # 应该分句
                    if current.strip():
                        sentences.append({'text': current.strip(), 'is_embedded': False})
                    current = ""
                    # 跳过空格
                    while i + 1 < n and para[i+1] == ' ':
                        i += 1
            
            i += 1
        
        # 处理剩余内容
        if current.strip():
            sentences.append({'text': current.strip(), 'is_embedded': False})
        
        return sentences
    
    def _is_elision(self, text: str, pos: int) -> bool:
        """
        检查位置 pos 的开引号是否是省略形式的一部分
        如 'twas, 'Snot, 'em 等
        
        注意：'Er, 'Ello 等大写开头是对话开始，不是省略形式
        只有特定的大写省略形式（'Snot, 'Twas 等）才算省略
        """
        if pos >= len(text) - 1:
            return False
        
        char = text[pos]
        if char != OPEN_SINGLE:
            return False
        
        # 获取引号后的词
        j = pos + 1
        word_raw = ""
        while j < len(text) and text[j].isalpha():
            word_raw += text[j]
            j += 1
        
        if not word_raw:
            return False
        
        word_lower = word_raw.lower()
        first_char_lower = word_raw[0].islower()
        
        # 特殊的大写开头省略形式（'Snot = It's not, 'Twas = It was）
        capital_elisions = {'snot', 'snothing', 'sright', 'swhat', 'sall', 'twas', 'tis', 'twere'}
        if word_lower in capital_elisions:
            return True
        
        # 其他省略形式只有首字母小写时才算
        if first_char_lower and word_lower in ELISION_WORDS:
            return True
        
        return False
    
    def _is_elision_ascii(self, text: str, pos: int) -> bool:
        """检查ASCII单引号是否是省略形式"""
        if pos >= len(text) - 1:
            return False
        
        # 获取引号后的词
        j = pos + 1
        word_raw = ""
        while j < len(text) and text[j].isalpha():
            word_raw += text[j]
            j += 1
        
        if not word_raw:
            return False
        
        word_lower = word_raw.lower()
        first_char_lower = word_raw[0].islower()
        
        # 特殊的大写开头省略形式
        capital_elisions = {'snot', 'snothing', 'sright', 'swhat', 'sall', 'twas', 'tis', 'twere'}
        if word_lower in capital_elisions:
            return True
        
        # 其他省略形式只有首字母小写时才算
        if first_char_lower and word_lower in ELISION_WORDS:
            return True
        
        return False
    
    def _is_ascii_open_quote(self, text: str, pos: int) -> bool:
        """检查ASCII单引号是否是开引号"""
        if pos >= len(text):
            return False
        
        prev_char = text[pos-1] if pos > 0 else ' '
        next_char = text[pos+1] if pos+1 < len(text) else ' '
        
        # 撇号特征：两边都是字母
        if prev_char.isalpha() and next_char.isalpha():
            return False
        
        # 开引号特征：前面是空格/标点，后面是字母
        if prev_char in ' \t\n.!?,;:–—([' or pos == 0:
            if next_char.isalpha():
                return True
        
        return False
    
    def _is_ascii_close_quote(self, text: str, pos: int) -> bool:
        """检查ASCII单引号是否是闭引号"""
        if pos >= len(text):
            return False
        
        prev_char = text[pos-1] if pos > 0 else ' '
        next_char = text[pos+1] if pos+1 < len(text) else ' '
        
        # 撇号特征：两边都是字母
        if prev_char.isalpha() and next_char.isalpha():
            return False
        
        # 闭引号特征：前面是标点或字母，后面是空格/标点/结束
        if prev_char in '.!?,*' or prev_char.isalpha():
            if next_char in ' \t\n.!?,;:–—)' or pos + 1 >= len(text):
                return True
        
        return False
    
    def _is_closing_quote(self, text: str, pos: int) -> bool:
        """
        检查位置 pos 的闭单引号是否真的是闭引号（而不是撇号）
        """
        if pos >= len(text):
            return False
        
        char = text[pos]
        if char != CLOSE_SINGLE:
            return False
        
        prev_char = text[pos-1] if pos > 0 else ' '
        next_char = text[pos+1] if pos+1 < len(text) else ' '
        
        # 撇号特征：两边都是字母 (don't, I'm)
        if prev_char.isalpha() and next_char.isalpha():
            return False
        
        # 检查是否是词尾省略形式 (o', an', ter', yeh', everythin')
        # 这些是海格方言中的省略形式
        # 后面可以是空格、标点或文本结束
        if prev_char.isalpha() and (next_char in ' \t\n.!?,;:–—)' or pos + 1 >= len(text)):
            # 获取前面的词
            start = pos - 1
            while start > 0 and text[start-1].isalpha():
                start -= 1
            word = text[start:pos].lower()
            
            # 已知的词尾省略形式
            elision_endings = {
                'o', 'an', 'ter', 'fer', 'yer', 'yeh',
                'em', 'im', 'er', 'un', 'bout', 'gainst',
                'fraid', 'nother', 'til', 'cause',
                'bin', 'jus', 'don', 'won', 'las', 'abou',
                'wasn', 'didn', 'couldn', 'wouldn', 'hadn',
            }
            if word in elision_endings:
                return False
            
            # 以 in' 结尾的省略形式 (gettin', lookin', everythin', etc.)
            if word.endswith('in'):
                return False
            
            # 以 n' 结尾且词长>=4的可能是省略形式 (anythin', somethin')
            if word.endswith('n') and len(word) >= 4:
                # 检查是否是 -thin', -hin' 模式
                if word.endswith(('thin', 'hin')):
                    return False
        
        # 闭引号特征：前面是句末标点
        if prev_char in '.!?,*…':
            if next_char in ' \t\n.!?,;:–—)' or pos + 1 >= len(text):
                return True
        
        # 闭引号特征：前面是字母，后面是句末标点或分隔符
        if prev_char.isalpha():
            # 后面是句末标点（如 .'  ,'）
            if next_char in '.!?,;:':
                return True
            # 在引号内且后面是空格，可能是闭引号
            # 但需要更严格的判断
            if next_char in ' \t\n' or pos + 1 >= len(text):
                # 检查后面的词是否像归属语
                rest = text[pos+1:].lstrip()
                if rest and self._is_attribution_start(rest):
                    return True
                # 文本结束
                if pos + 1 >= len(text):
                    return True
        
        return False
    
    def _is_abbreviation(self, text: str, pos: int) -> bool:
        """检查是否是缩写词"""
        if pos <= 0 or text[pos] != '.':
            return False
        
        # 向前找单词
        start = pos - 1
        while start >= 0 and text[start].isalpha():
            start -= 1
        start += 1
        
        word = text[start:pos].lower()
        
        # 检查已知缩写
        if word in ABBREVIATIONS:
            return True
        
        # 单字母后跟句点通常是缩写或首字母（如 J. K. Rowling）
        if len(word) == 1:
            return True
        
        return False
    
    def _should_split_here(self, before: str, after: str, quote_depth: int) -> bool:
        """
        判断是否应该在这里分句
        
        参数:
            before: 分句点之前的内容
            after: 分句点之后的内容
            quote_depth: 当前引号嵌套深度
        """
        after = after.strip()
        if not after:
            return True
        
        # 如果还在引号内，不分句
        if quote_depth > 0:
            return False
        
        # 检查后面是否是归属语 (said Harry, he said)
        if self._is_attribution_start(after):
            # 归属语应该和前面的引语在一起
            return False
        
        # 检查前面是否以归属语结尾，后面是否是新引语或叙述
        if self._ends_with_attribution(before):
            # 前面有归属语，后面是新引语或叙述，应该分句
            return True
        
        # 检查后面是否以省略形式开头（如 'Snot, 'Twas）
        # 这种情况不应该分句，因为它实际上是对话的延续
        if after[0] in (OPEN_SINGLE, ASCII_QUOTE) and len(after) > 1:
            # 获取引号后的词
            j = 1
            word = ""
            while j < len(after) and after[j].isalpha():
                word += after[j].lower()
                j += 1
            if word in ELISION_WORDS:
                return False
        
        # 默认：后面以大写字母或引号开头时分句
        if after[0].isupper() or after[0] in (OPEN_SINGLE + OPEN_DOUBLE + ASCII_QUOTE + ASCII_DOUBLE):
            return True
        
        return False
    
    def _is_attribution_start(self, text: str) -> bool:
        """
        检查文本是否以归属语开头
        
        归属语模式（必须紧跟在引号后面）：
        - said Harry, asked Ron (动词 + 名字)
        - he said, she asked (代词 + 动词)
        
        注意：像 "Harry nodded." 这样的独立叙述不是归属语
        """
        text = text.strip()
        if not text:
            return False
        
        # 构建模式
        verbs = '|'.join(SPEECH_VERBS)
        
        # 模式1: 对话动词 + 名字/代词 (said Harry, said he)
        # 这是最常见的归属语形式
        pattern1 = re.match(rf'^({verbs})\s+([A-Z][a-z]+|he|she|they|it)\b', text, re.IGNORECASE)
        if pattern1:
            return True
        
        # 模式2: 代词 + 对话动词 (he said, she asked)
        pattern2 = re.match(rf'^(he|she|it|they|I|we)\s+({verbs})\b', text, re.IGNORECASE)
        if pattern2:
            return True
        
        # 注意：不包括 "名字 + 动词" 模式（如 "Harry nodded"）
        # 因为这通常是独立的叙述句，不是归属语
        # 归属语通常是 "said Harry" 而不是 "Harry said"（虽然后者也存在）
        
        return False
    
    def _ends_with_attribution(self, text: str) -> bool:
        """检查文本是否以归属语结尾 (said Harry, Harry said)"""
        # 去除末尾标点和空格
        text = text.strip()
        text = re.sub(r'[.!?,;:\s]+$', '', text)
        
        if not text:
            return False
        
        # 构建模式
        verbs = '|'.join(SPEECH_VERBS)
        
        # 模式1: said Harry (动词 + 名字)
        pattern1 = re.search(rf'({verbs})\s+[A-Z][a-z]+\s*$', text, re.IGNORECASE)
        if pattern1:
            return True
        
        # 模式2: Harry said (名字 + 动词)
        pattern2 = re.search(rf'[A-Z][a-z]+\s+({verbs})\s*$', text, re.IGNORECASE)
        if pattern2:
            return True
        
        # 模式3: he said (代词 + 动词)
        pattern3 = re.search(rf'\b(he|she|it|they|I|we)\s+({verbs})\s*$', text, re.IGNORECASE)
        if pattern3:
            return True
        
        return False


# 便捷函数
def split_sentences(text: str) -> List[Dict]:
    """分割句子"""
    splitter = SentenceSplitter()
    return splitter.split(text)


def split_sentences_simple(text: str) -> List[str]:
    """分割句子（仅返回文本列表）"""
    splitter = SentenceSplitter()
    result = splitter.split(text)
    return [s['text'] for s in result]


# 测试
if __name__ == '__main__':
    test_cases = [
        # 核心问题：对话内的句号不应该分句
        ("'Now, wait quietly, Potter. I need to examine this interesting mirror.'",
         "对话内句号"),
        ("'Tell me the truth! What did you just see?'",
         "对话内问号"),
        ("'Three days. Mr Ronald Weasley and Miss Granger will be most relieved.'",
         "对话内多个句子"),
        
        # 归属语测试
        ("'Hello,' said Harry. 'How are you?'",
         "归属语分隔的对话"),
        ("'I'm fine,' said Ron. Harry nodded.",
         "对话后接叙述"),
        
        # 省略形式
        ("'Snot your place ter do that,' said Hagrid.",
         "'Snot 省略形式"),
        
        # 复杂场景
        ("Harry looked up. 'What is it?' he asked.",
         "叙述接对话"),
        ("'You're too nosy to live, Potter. Scurrying around the school at Hallowe'en like that, for all I knew you'd seen me coming.'",
         "长对话"),
    ]
    
    splitter = SentenceSplitter()
    
    print("=" * 80)
    print("分句器 v2.0 测试")
    print("=" * 80)
    
    for text, desc in test_cases:
        print(f"\n【{desc}】")
        print(f"原文: {text}")
        
        result = splitter.split(text)
        
        print(f"\n分句结果 ({len(result)} 句):")
        for i, s in enumerate(result, 1):
            print(f"  {i}. {s['text']}")
        
        print("-" * 80)
