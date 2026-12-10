"""Validate benchmark content without imposing an undocumented line layout."""
import re
from typing import Counter

from .cases import Case
from .model import OPERATIONS, disorder, regime


def readable(text: str) -> str:
    """The shared C runner preserves bytes as latin-1. Benchmark prose may use
    UTF-8 superscripts or square-root symbols, unlike the ASCII instruction
    stream."""
    try:
        return text.encode('latin-1').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def errors(text: str, case: Case, counts: Counter[str]) -> list[str]:
    """Return what the --bench output gets wrong for a case."""
    text = readable(text)
    problems = []
    percentages = re.findall(r'(?<![\d.,])(\d+[.,]\d{2})\s*%', text)
    exact = disorder(case.values) * 100
    expected = float(exact)
    # The subject asks for two decimals only: rounding or truncating the
    # exact value are both accepted (maintainer, 2026-12-10).
    truncated = int(exact * 100) / 100
    if not any(abs(float(value.replace(',', '.')) - expected) <= 0.00501
               or abs(float(value.replace(',', '.')) - truncated) < 1e-9
               for value in percentages):
        problem = f'initial disorder must be {expected:.2f}% (two decimals)'
        if percentages:
            problem += f'; printed {percentages[0]}%'
        problems.append(problem)
    normalized = text.lower().replace('²', '^2').replace('√', 'sqrt')
    normalized = re.sub(r'[\s*·]', '', normalized)
    family = (
        regime(case.values)
        if case.strategy in ('default', 'adaptive')
        else case.strategy
    )
    patterns = {'simple': r'o\(n\^?2\)',
                'medium': r'o\(n(?:sqrt\(?n\)?|\^1[.,]5)\)',
                'complex': r'o\(nlog\(?n\)?\)'}
    if not re.search(patterns[family], normalized):
        problems.append(
            f'expected the {family} complexity class for this selection'
        )
    names = {family}
    if case.strategy in ('default', 'adaptive'):
        names.add('adaptive')
    named = any(re.search(r'\b' + name + r'\b', text, re.I) for name in names)
    # Custom algorithms may have their own name, rather than the flag's name.
    labelled = re.search(
        r'''(?:strategy|algorithm)["']?\s*[:=]\s*([^\n]+)''', text, re.I
    )
    if labelled:
        value = re.sub(r'O\([^\n]*', '', labelled[1], flags=re.I).strip(
            " \"'()"
        )
        named = named or bool(value)
    if not named:
        problems.append('selected strategy name is missing')
    totals = re.findall(
        r'\b(?:total(?:[\s_-]+(?:number[\s_-]+of[\s_-]+)?(?:operations?|ops))?'
        r'''|(?:operations?|ops)(?:\s+(?:count|total))?)["']?'''
        r'''\s*(?:[:=]\s*)?(\d+)\b''',
        text,
        re.I,
    )
    if not totals or any(
        int(value) != sum(counts.values()) for value in totals
    ):
        problems.append(
            f'total operations must match stdout ({sum(counts.values())})'
        )
    for operation in OPERATIONS:
        values = re.findall(
            r'\b' + operation + r'''\b["']?\s*(?:[:=]\s*)?(\d+)\b''',
            text,
            re.I,
        )
        if not values or any(
            int(value) != counts[operation] for value in values
        ):
            problems.append(f'{operation} count must be {counts[operation]}')
    return problems
