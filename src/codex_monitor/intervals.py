"""Time span arithmetic shared by usage reports and ETW coverage."""


def union(spans, window=None):
    merged = []
    for a, b in sorted((a, b) for a, b in spans if a is not None and b is not None and b > a):
        if window:
            a, b = max(a, window[0]), min(b, window[1])
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return sum(b - a for a, b in merged)
