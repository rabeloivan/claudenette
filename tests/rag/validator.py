"""Validity and recall of search results, as the subject's moulinette computes
them.

Measured on the provided moulinette (Ubuntu 22.04 amd64): width is last - first
and may reach 2000; more than k sources invalidates the file; a source is found
when its file_path is identical and IoU > 0.05 (strictly), with union = len_a +
len_b - inter. Where the moulinette crashes or coerces (unknown question_id,
first > last, missing fields, string indexes), Claudenette reports the output
as invalid instead.
"""
import json
from typing import Any, Collection, Optional, Sequence

MAX_WIDTH = 2000
THRESHOLD = 0.05


def _integer(value: Any) -> bool:
    """Whether a value is an int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def iou(a: Sequence[Any], b: Sequence[Any]) -> float:
    """Intersection over union of two (path, first, last) ranges."""
    if a[0] != b[0]:
        return 0.0
    inter = max(0, min(a[2], b[2]) - max(a[1], b[1]))
    union = (a[2] - a[1]) + (b[2] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _source_problems(where: str, source: Any,
                     corpus: Optional[Collection[str]]) -> list[str]:
    """Return what is wrong with one source of an answer."""
    if not isinstance(source, dict):
        return [f'{where}: a source is not an object']
    problems = []
    path = source.get('file_path')
    first: Any = source.get('first_character_index')
    last: Any = source.get('last_character_index')
    if not isinstance(path, str):
        problems.append(f'{where}: file_path missing or not text')
    elif corpus is not None and path not in corpus:
        problems.append(
            f'{where}: file_path {path!r} is not a corpus file (paths are '
            'compared verbatim: data/raw/vllm-0.10.1/...)'
        )
    if not _integer(first) or not _integer(last):
        problems.append(
            f'{where}: character indexes must be integers, got {first!r} and '
            f'{last!r}'
        )
    elif not 0 <= first <= last:
        problems.append(f'{where}: invalid range [{first}:{last}]')
    elif last - first > MAX_WIDTH:
        problems.append(
            f'{where}: {path}[{first}:{last}] is {last - first} characters'
            f' wide (at most {MAX_WIDTH})'
        )
    return problems


def problems(text: str, questions: Sequence[tuple[str, str]], k: int,
             corpus: Optional[Collection[str]] = None,
             answers: bool = False) -> list[str]:
    """Every reason the output is invalid (empty list when valid).

    questions: [(question_id, question)] of the dataset, in order.
    """
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [f'not valid JSON: {exc}']
    if not isinstance(data, dict):
        return ['the file is not a JSON object']
    found = []
    if not _integer(data.get('k')):
        found.append('"k" is missing or not an integer')
    results = data.get('search_results')
    if not isinstance(results, list):
        return found + ['"search_results" is missing or not a list']
    expected = [qid for qid, _ in questions]
    seen = []
    for index, result in enumerate(results):
        where = f'search_results[{index}]'
        if not isinstance(result, dict):
            found.append(f'{where} is not an object')
            continue
        qid = result.get('question_id')
        where = f'question {qid}' if isinstance(qid, str) else where
        if not isinstance(qid, str):
            found.append(f'{where}: question_id missing or not text')
        elif qid not in expected:
            found.append(f'{where}: not a question of the dataset')
        elif qid in seen:
            found.append(f'{where}: appears twice')
        else:
            seen.append(qid)
        if not isinstance(result.get('question'), str):
            found.append(f'{where}: question missing or not text')
        if answers:
            answer = result.get('answer')
            if not isinstance(answer, str) or not answer.strip():
                found.append(f'{where}: answer missing or empty')
        sources = result.get('retrieved_sources')
        if not isinstance(sources, list):
            found.append(f'{where}: retrieved_sources missing or not a list')
            continue
        if len(sources) > k:
            found.append(f'{where}: {len(sources)} sources, more than k = {k}')
        for source in sources:
            found += _source_problems(where, source, corpus)
    missing = [qid for qid in expected if qid not in seen]
    if missing:
        found.append(
            f'{len(missing)} question(s) of the dataset missing, first '
            f'{missing[0]}'
        )
    if answers and seen != [qid for qid in expected if qid in seen]:
        found.append(
            'the questions are not in the order of the search results'
        )
    return found


def recall_at(text: str, truth: dict[str, list[Any]], at: int) -> float:
    """Mean recall@at over the answered dataset's questions.

    truth: {question_id: [(path, first, last)]}. The output must be valid.
    """
    data = json.loads(text)
    retrieved = {}
    for result in data['search_results']:
        retrieved[result['question_id']] = [
            (
                s['file_path'],
                s['first_character_index'],
                s['last_character_index'],
            )
            for s in result['retrieved_sources']
        ]
    values = []
    for qid, references in truth.items():
        top = retrieved.get(qid, [])[:at]
        if not references:
            continue
        hits = sum(any(iou(s, r) > THRESHOLD for s in top) for r in references)
        values.append(hits / len(references))
    return sum(values) / len(values) if values else 0.0


def load_truth(path: Any) -> dict[str, list[Any]]:
    """{question_id: [(path, first, last)]} of an AnsweredQuestions dataset."""
    with open(path, encoding='utf-8') as handle:
        data = json.load(handle)
    return {
        q['question_id']: [
            (
                s['file_path'],
                s['first_character_index'],
                s['last_character_index'],
            )
            for s in q['sources']
        ]
        for q in data['rag_questions']
    }


def load_questions(path: Any) -> list[tuple[str, str]]:
    """[(question_id, question)] of a dataset, in order."""
    with open(path, encoding='utf-8') as handle:
        data = json.load(handle)
    return [(q['question_id'], q['question']) for q in data['rag_questions']]
