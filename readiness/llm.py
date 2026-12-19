"""LLM factory: stronger model for the coordinator, cheaper model for sub-agents."""

from __future__ import annotations

from typing import Literal

from langchain_openai import ChatOpenAI

from readiness import config


def get_llm(role: Literal["coordinator", "agent"] = "agent") -> ChatOpenAI:
    model = config.COORDINATOR_MODEL if role == "coordinator" else config.AGENT_MODEL
    if not model:
        raise RuntimeError(f"Set {'COORDINATOR_MODEL' if role == 'coordinator' else 'AGENT_MODEL'} in .env")
    return ChatOpenAI(model=model)
