import os
from contextlib import contextmanager

import dspy


FAST_MODEL_NAME = "openai/gpt-4o-mini"
REASONING_MODEL_NAME = "openai/gpt-5.6-luna"

_fast_lm = None
_reasoning_lm = None
_portfolio_starter_lm = None


def _build_lm(model_name: str, **overrides):
    kwargs = {
        "api_key": os.getenv("OPENAI_API_KEY"),
        "model_type": "responses",
    }
    return dspy.LM(model_name, **kwargs, **overrides)


def fast_lm():
    global _fast_lm
    if _fast_lm is None:
        _fast_lm = _build_lm(FAST_MODEL_NAME)
    return _fast_lm


def reasoning_lm():
    global _reasoning_lm
    if _reasoning_lm is None:
        _reasoning_lm = _build_lm(REASONING_MODEL_NAME)
    return _reasoning_lm


def portfolio_starter_lm():
    """Scope portfolio model selection without changing keyword/interview models."""
    global _portfolio_starter_lm
    if _portfolio_starter_lm is None:
        model = os.getenv("PORTFOLIO_STARTER_MODEL", REASONING_MODEL_NAME)
        _portfolio_starter_lm = _build_lm(model, num_retries=0)
    return _portfolio_starter_lm


def configure_default_lm():
    dspy.configure(lm=fast_lm())


@contextmanager
def _use_lm(lm):
    context = getattr(dspy, "context", None)
    if context is None:
        yield
        return

    with context(lm=lm):
        yield


def use_fast_lm():
    return _use_lm(fast_lm())


def use_reasoning_lm():
    return _use_lm(reasoning_lm())


def use_portfolio_starter_lm():
    return _use_lm(portfolio_starter_lm())
