# HUB COPY v1 of FAILSPAN tools/similar.py (FAILSPAN commit 46c8a77, sha256 38a212da53cf7daa4fbfd5d4d9cb00e87822fc4c7c7c70d0a52f83e18edcc09e).
# Do not edit here: change FAILSPAN first, recopy, raise the version. tests/drift.test.js fails on any drift. HUB-COPY-END
"""The bank-quality definition of "similar" questions: the same wording once every number is replaced.

Used by tools/check_bank.py (rule 7: at most 2 similar questions in the whole bank, never two with the same numbers,
and new questions checked against the bank and the archive) and by tools/export_bank.py (its "kind" test). Shared by
FAILSPAN, BridgeWorks and EcosSynthetica: copy this one file, unchanged, to keep the three games on the same rule.
tests/similar.test.py freezes its output for 20 sample questions, so an edit cannot change the rule unnoticed.

Two other look-alike tests exist on purpose, for other jobs. They are not this rule and must not replace it:
- spread() in js/game.js keeps look-alikes apart in a deck (nothing alike within 10 shown). It is a cheaper runtime
  test (English letters a-z only; the same first five words, or half of the words shared) and deliberately broader:
  it also spaces out questions that merely open the same way ("Match List I with List II", "Which of the following
  statements about ..."), which are different questions. Inside one class it catches every pair this rule calls
  similar; tests/similar.test.py checks that on the real bank.
- NEAR in tools/export_bank.py (word overlap >= 0.8 within a class and subject) is a stricter quality filter used
  when the bank is built: it also leaves out the same template with another word or substance (BF3 vs SF4), which
  this rule lets through because the wording differs.

Known blind spot: numbers are replaced, so a number that changes the concept still counts as similar. A sum of
squares ("What is 1^2 + 2^2 + ... + 10^2?", written with superscripts) and a sum of cubes are similar here; that is
how NIT row 3844 (a sum of cubes) was archived in commit 76b4714 next to the sum of squares kept at NIT row 3843.
"""
import re


# ---------------- the one definition of "similar" ----------------
# Shared by FAILSPAN, BridgeWorks and EcosSynthetica. It is exactly the rule of the script behind commit 76b4714:
# two questions are SIMILAR when their English text is the same once every number is replaced by '#' (case, extra
# spaces and trailing ? . : ! ignored; superscript/subscript digits count as digits; a number may be negative,
# have a decimal point or thousands commas, or be a fraction like 3/4; ½ ¼ ¾ ⅓ ⅔ ⅛ are numbers too).
# Their NUMBERS are the numbers in the text, in order; two similar questions with the same numbers are a repeat.
_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉", "01234567890123456789")
_NUM = re.compile(r"[-−]?\d+(?:[.,]\d+)*(?:\s*/\s*\d+)?|[½¼¾⅓⅔⅛]")


def similar_key(text):
    """(shape, numbers): questions with the same shape are similar; the same shape and numbers is a repeat."""
    t = text.translate(_SUP).lower()
    nums = tuple(n.replace("−", "-").replace(" ", "") for n in _NUM.findall(t))
    shape = re.sub(r"\s+", " ", _NUM.sub("#", t)).strip().rstrip("?.:!").strip()
    return shape, nums
