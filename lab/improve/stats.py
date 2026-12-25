"""The arithmetic behind "better". Small enough to check by hand.

Old and new run on the SAME cases. So a case that both pass, or both fail, says
nothing about which one is better. Only the cases where they differ carry news:
`fixed` (old failed, new passes) and `broken` (old passed, new fails).
"""

from math import comb, sqrt

ALPHA = 0.05
Z = 1.959964  # 95% of a normal curve lies within this many standard deviations


def sign_test(fixed: int, broken: int) -> float:
    """Two-sided exact sign test. On pass/fail pairs this is the exact McNemar test.

    If the change did nothing, each differing case is a fair coin. How often
    would that coin land at least this unevenly, in either direction?
    """
    n = fixed + broken
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(fixed, broken) + 1)) / 2**n
    return min(1.0, 2 * tail)


def as_strangers(old_pass: int, new_pass: int, n: int) -> float:
    """The p-value if we forgot that both versions ran on the same cases. Two-sided, Fisher's exact test.

    Shown beside the paired one, to see what pairing buys. The differences
    between easy and hard cases count as noise here, and in pairs they cancel.
    """
    total = old_pass + new_pass
    ways = [comb(n, k) * comb(n, total - k) for k in range(max(0, total - n), min(n, total) + 1)]
    seen = comb(n, old_pass) * comb(n, new_pass)
    return sum(way for way in ways if way <= seen) / comb(2 * n, total) if n else 1.0


def paired_interval(fixed: int, broken: int, n: int) -> tuple[float, float]:
    """95% interval for (pass rate of new) - (pass rate of old), on n paired cases.

    Tango's score interval. The textbook interval has zero width when no case
    differs, as if 10 quiet cases proved that nothing can differ. This one stays
    honestly wide: about +-28 points for 10 cases, +-14 for 24.
    """
    if n == 0:
        return -1.0, 1.0

    def distance(delta: float) -> float:
        """How many standard deviations is what we saw away from a true difference of `delta`?"""
        b = -fixed - broken + (2 * n - fixed + broken) * delta
        c = -broken * delta * (1 - delta)
        q = (sqrt(max(0.0, b * b - 8 * n * c)) - b) / (4 * n)  # best guess of the share of broken cases, given delta
        spread = n * (2 * q + delta * (1 - delta))
        gap = fixed - broken - n * delta
        if spread <= 1e-15:
            return 0.0 if abs(gap) < 1e-9 else (float("inf") if gap > 0 else float("-inf"))
        return gap / sqrt(spread)

    def solve(target: float, low: float, high: float) -> float:
        # `distance` falls as delta grows, so halving the range finds the one place where it hits the target.
        for _ in range(60):
            middle = (low + high) / 2
            low, high = (middle, high) if distance(middle) > target else (low, middle)
        return (low + high) / 2

    seen = (fixed - broken) / n
    return solve(Z, -1.0, seen), solve(-Z, seen, 1.0)


def fewest_wins(broken: int = 0) -> int:
    """How many fixed cases would be enough, with this many broken ones?"""
    fixed = broken
    while sign_test(fixed, broken) >= ALPHA:
        fixed += 1
    return fixed


def cases_for(share: float, sure: float = 0.9) -> int:
    """How many failing cases does it take, if the change fixes this share of them each time it is judged?

    So many that at least the fewest wins come out, in `sure` of all tries, with none broken.
    """
    wins, n = fewest_wins(), fewest_wins()
    while sum(comb(n, k) * share**k * (1 - share) ** (n - k) for k in range(wins)) > 1 - sure:
        n += 1
    return n


PLAIN = (
    "Old and new run on the same cases, so only the cases where they differ carry news. If the change did nothing, "
    "each of those is a coin toss: fixed or broken. The p-value is how often a fair coin would be at least this "
    "one-sided. Below 0.05 we stop believing in the coin. That takes at least 6 fixed with none broken (1 in 32); "
    "5 to 0 is still 1 in 16. The interval says how big the difference may really be. If it includes zero, "
    "'no difference' is still a good explanation. Several trials of one case do not count as more cases: "
    "they only show whether the case is steady."
)
