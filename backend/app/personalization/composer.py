"""Edition shape per reading budget, and how many slots each section gets. Pure functions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class BudgetCfg:
    total: int  # stories in the edition (including the main story)
    summary_sentences: int  # standard summary length
    main_sentences: int
    quick: bool  # include a QUICK_READS section
    changed_max: int


BUDGETS: dict[int, BudgetCfg] = {
    2: BudgetCfg(total=6, summary_sentences=1, main_sentences=1, quick=False, changed_max=1),
    5: BudgetCfg(total=9, summary_sentences=2, main_sentences=3, quick=True, changed_max=1),
    10: BudgetCfg(total=12, summary_sentences=2, main_sentences=4, quick=True, changed_max=2),
    20: BudgetCfg(total=21, summary_sentences=4, main_sentences=6, quick=True, changed_max=3),
}
VALID_BUDGETS = tuple(BUDGETS)


@dataclass(frozen=True)
class Allocation:
    strongest: int
    other: int
    important: int
    bubble: int
    changed: int


def allocate(cfg: BudgetCfg, changed_found: int, strongest: float, other: float, important: float, bubble: float) -> Allocation:
    """Split the non-main slots using the configurable mix (e.g. 40/25/20/15)."""
    n = cfg.total - 1  # the main story takes one slot
    total_mix = (strongest + other + important + bubble) or 1.0
    changed = min(changed_found, cfg.changed_max, max(n - 2, 0))
    bubble_n = max(1, int(n * bubble / total_mix))
    rest = max(n - changed - bubble_n, 0)
    core = (strongest + other + important) or 1.0
    s_n = round(rest * strongest / core)
    o_n = round(rest * other / core)
    i_n = max(rest - s_n - o_n, 0)
    if not cfg.quick:  # no quick-reads section at this budget: fold into interests
        o_n, i_n = o_n + i_n, 0
    return Allocation(s_n, o_n, i_n, bubble_n, changed)
