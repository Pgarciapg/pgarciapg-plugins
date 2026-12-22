"""Replace common secrets and contact details in text with placeholders.

This catches common patterns only. It cannot recognize a person's name, a company,
a street address or an unusual secret format. Pass those as hidden terms.
"""

from collections import Counter
import re


SECRETS = (
    # Private key blocks, including one that was cut off before its END line.
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
    re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"),
    re.compile(r"(?<![A-Za-z0-9_])(?:sk|pk|rk|pat|ghp|gho|ghu|ghs|ghr|github_pat|glpat|hf|npm|shpat|xox[abeprs])"
               r"[-_](?=[\w-]*\d)[\w-]{10,}"),
    re.compile(r"\bA(?:KIA|SIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bAIza[\w-]{30,}"),
)
AUTH = re.compile(r"\b(Bearer|Basic)\s+[\w.~+/=-]{16,}", re.I)
URL_LOGIN = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^\s/:@]*:[^\s/@]+@", re.I)
ASSIGNED = re.compile(
    r"""([\w-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\w-]*["']?\s*[:=]\s*)"""
    r"""("[^"\n]{4,}"|'[^'\n]{4,}'|(?!\d+\b)(?![\["'(])[^\s,;&"'(){}<>]{8,}(?![^\s,;&"')}<>]))""", re.I,
)
EMAIL = re.compile(r"\b[\w.%+-]+@[A-Z0-9-]+(?:\.[A-Z0-9-]+)*\.[A-Z]{2,}\b", re.I)
CARD = re.compile(r"(?<![\w-])\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?![\w-])")
US_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
# A separator or a leading + is required, so plain ID numbers survive.
PHONE = re.compile(
    r"(?<![\w.+-])(?:(?:\+?\d{1,3}[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}"
    r"|\+\d{8,15}|\+\d{1,3}(?:[ .-]\(?\d{2,4}\)?){2,5})(?![\w-])"
)


def redact(text, hidden=()):
    """Return the cleaned text and a Counter of what was replaced."""
    counts = Counter()

    def swap(kind, pattern, value, keep=False):
        def replacement(match):
            counts[kind] += 1
            return (match[1] if keep else "") + f"[{kind}]"
        return pattern.sub(replacement, value)

    for term in sorted(filter(None, (term.strip() for term in hidden)), key=len, reverse=True):
        text = swap("hidden", re.compile(re.escape(term), re.I), text)
    for pattern in SECRETS:
        text = swap("secret", pattern, text)
    text = AUTH.sub(lambda match: counts.update(secret=1) or f"{match[1]} [secret]", text)
    text = URL_LOGIN.sub(lambda match: counts.update(secret=1) or f"{match[1]}[secret]@", text)
    text = swap("secret", ASSIGNED, text, keep=True)
    text = swap("email", EMAIL, text)
    text = swap("card", CARD, text)
    text = swap("id", US_SSN, text)
    text = swap("phone", PHONE, text)
    return text, counts
