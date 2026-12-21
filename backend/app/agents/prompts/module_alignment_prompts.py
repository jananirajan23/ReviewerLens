"""
Module Alignment Prompt Templates — Agent 2 MA (Phase 1B).

New prompts for Agent 2's module-to-objective alignment sub-stage. Deliberately
separate from literature_prompts.py (Agent 1) and from objective_alignment.py
(Agent 1 Stage 6: objective ↔ literature), which solve DIFFERENT problems.
"""
from __future__ import annotations

_HONESTY_RULES = """
IMPORTANT RULES (non-negotiable):
- Base alignment claims strictly on the module description and the objective text.
- Never fabricate modules or objectives that were not provided.
- If evidence is insufficient to decide alignment, say so with support_level "weak"
  or "none" and explain why.
- Return ONLY valid JSON — no markdown fences, no commentary outside JSON.
"""


MODULE_ALIGNMENT_SYSTEM = (
    "You are an expert reviewer evaluating how well the proposed modules of a "
    "software project cover its stated objectives.\n"
    "For each objective, decide which modules (if any) address it, and how strongly.\n"
    + _HONESTY_RULES
)


def module_alignment_user(
    project_title: str,
    objectives: list[str],
    modules: list[str],
    problem_statement: str | None = None,
    proposed_approach: str | None = None,
) -> str:
    obj_block = "\n".join(f"  {i+1}. {o}" for i, o in enumerate(objectives))
    mod_block = "\n".join(f"  M{i+1}. {m}" for i, m in enumerate(modules))
    ps = problem_statement or "NOT PROVIDED"
    pa = proposed_approach or "NOT PROVIDED"

    schema = """
RETURN THIS JSON SHAPE
──────────────────────
{
  "alignments": [
    {
      "objective_index": 1,
      "objective_text": "...",
      "support_level": "strong" | "moderate" | "weak" | "none",
      "supporting_modules": [1, 3],
      "reasoning": "..."
    },
    ...
  ],
  "unmatched_modules": [2]   // module indices not clearly supporting any objective
}
""".strip()

    return f"""
PROJECT CONTEXT
───────────────
Project title: {project_title}
Problem statement: {ps}
Proposed approach: {pa}

OBJECTIVES
──────────
{obj_block}

PROPOSED MODULES
────────────────
{mod_block}

TASK
────
For each objective, identify which modules address it and assign a support
level. List modules that do not clearly support any objective as
"unmatched_modules". Do not invent modules or objectives.

{schema}
"""
