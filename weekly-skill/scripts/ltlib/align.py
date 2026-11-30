"""Sentence alignment inside one paragraph pair.

A dynamic programme in the manner of Gale and Church (1993) pairs the sentences of a source paragraph
with the sentences of its translation. Lengths decide most of it; numbers, citation markers and words
left in the source language act as anchors that pull matching sentences together. A translator may
merge two sentences or split one, so beads of 1-1, 1-2, 2-1, 2-2, 1-3 and 3-1 are allowed, and an
omitted or added sentence shows up as a 1-0 or 0-1 bead.
"""
import math
import re

BEADS = (
    (1, 1, 0.0),
    (1, 2, 2.3), (2, 1, 2.3),
    (2, 2, 4.2),
    (1, 3, 3.6), (3, 1, 3.6),
    (1, 0, 5.6), (0, 1, 5.6),
)
_ANCHOR_RE = re.compile(r"\d+(?:\.\d+)?|[A-Za-z][A-Za-z0-9\-]{2,}")
_VARIANCE = 9.0


def _length(text):
    return max(1, len(re.sub(r"\s+", "", text)))


def _anchors(text, keep_words):
    found = set()
    for token in _ANCHOR_RE.findall(text):
        if token[0].isdigit():
            found.add(token)
        elif keep_words:
            found.add(token.lower())
    return found


def _length_cost(src_len, tgt_len, ratio):
    if src_len == 0 and tgt_len == 0:
        return 0.0
    mean = (src_len + tgt_len / ratio) / 2.0
    delta = (tgt_len - src_len * ratio) / math.sqrt(max(1.0, mean) * _VARIANCE * ratio * ratio)
    tail = 1.0 - 0.5 * (1.0 + math.erf(abs(delta) / math.sqrt(2.0)))
    return -math.log(max(2.0 * tail, 1e-12))


def align(source_sentences, target_sentences):
    """Align two lists of sentences.

    Returns {"beads": [{"src": [1], "tgt": [1, 2]}, ...], "confidence": "high" | "medium" | "low"}.
    Sentence numbers start at 1.
    """
    n = len(source_sentences)
    m = len(target_sentences)
    if n == 0 or m == 0:
        return {"beads": [{"src": list(range(1, n + 1)), "tgt": list(range(1, m + 1))}] if (n or m) else [],
                "confidence": "low"}
    src_len = [_length(s) for s in source_sentences]
    tgt_len = [_length(s) for s in target_sentences]
    ratio = float(sum(tgt_len)) / float(sum(src_len))
    ratio = min(max(ratio, 0.05), 20.0)
    # Words in Latin letters inside the translation are names, abbreviations or identifiers that
    # were kept; they anchor a target sentence to the source sentence that holds the same word.
    target_words = set()
    for sentence in target_sentences:
        target_words |= _anchors(sentence, True)
    src_anchor = []
    for sentence in source_sentences:
        anchors = _anchors(sentence, True)
        src_anchor.append({a for a in anchors if a[0].isdigit() or a in target_words})
    tgt_anchor = [_anchors(s, True) for s in target_sentences]
    infinity = float("inf")
    cost = [[infinity] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if cost[i][j] == infinity:
                continue
            for di, dj, penalty in BEADS:
                ni, nj = i + di, j + dj
                if ni > n or nj > m:
                    continue
                s_len = sum(src_len[i:ni])
                t_len = sum(tgt_len[j:nj])
                step = _length_cost(s_len, t_len, ratio) + penalty
                if di and dj:
                    s_anchor = set().union(*src_anchor[i:ni])
                    t_anchor = set().union(*tgt_anchor[j:nj])
                    shared = len(s_anchor & t_anchor)
                    lost = len(s_anchor - t_anchor)
                    step -= min(4.0, 0.9 * shared)
                    step += min(3.0, 0.6 * lost)
                total = cost[i][j] + step
                if total < cost[ni][nj]:
                    cost[ni][nj] = total
                    back[ni][nj] = (i, j)
    beads = []
    i, j = n, m
    while (i, j) != (0, 0) and back[i][j] is not None:
        pi, pj = back[i][j]
        beads.append({"src": list(range(pi + 1, i + 1)), "tgt": list(range(pj + 1, j + 1))})
        i, j = pi, pj
    beads.reverse()
    if not beads:
        beads = [{"src": list(range(1, n + 1)), "tgt": list(range(1, m + 1))}]
    if any(not bead["src"] or not bead["tgt"] for bead in beads):
        confidence = "low"
    elif all(len(bead["src"]) == 1 and len(bead["tgt"]) == 1 for bead in beads):
        confidence = "high"
    else:
        confidence = "medium"
    return {"beads": beads, "confidence": confidence}
