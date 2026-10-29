"""Context budgets never truncate an allegedly complete source."""
from modules.portfolio_preprocessing import estimate

MAX_CONTEXT_ESTIMATED_TOKENS=60_000


class PortfolioContextTooLarge(ValueError):
    pass


def ensure_context_budget(*texts):
    if sum(estimate(t or "") for t in texts)>MAX_CONTEXT_ESTIMATED_TOKENS:
        raise PortfolioContextTooLarge("Full portfolio context exceeds the configured input budget; split or use an evaluated scoped retrieval policy.")
