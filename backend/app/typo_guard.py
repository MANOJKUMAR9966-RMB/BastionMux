import re

SENSITIVE_KEYWORDS = ("password", "passwd", "secret", "token", "apikey", "credential")

def _edit_distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    dp = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, dp[0] = dp[0], i
        for j, cb in enumerate(b, 1):
            cur = dp[j]
            cost = 0 if ca == cb else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[-1]

def normalize_typo_secrets(text: str) -> str:
    """Internally corrects typoed sensitive keywords (edit distance <= 2) before regex scanning."""
    def _fix_word(match: re.Match) -> str:
        word = match.group(0)
        low = word.lower()
        if len(low) < 5 or low in SENSITIVE_KEYWORDS:
            return word
        for kw in SENSITIVE_KEYWORDS:
            if _edit_distance(low, kw) <= 2:
                return kw
        return word

    return re.sub(r"[A-Za-z]{5,}", _fix_word, text)
