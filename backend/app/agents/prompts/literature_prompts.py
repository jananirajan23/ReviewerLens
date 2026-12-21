"""
Literature Agent Prompt Templates — ReviewerLens Gate 2.

All prompts used by the Literature Survey Verification Agent live here.
No prompt text appears in any service or business-logic file.

Design rules encoded in every system prompt
───────────────────────────────────────────
1. Use only available evidence — never fabricate.
2. Distinguish evidence from inference (set is_inferred=true when inferring).
3. Express uncertainty honestly — do not assign high confidence when evidence
   is thin.
4. Return only valid JSON matching the specified schema.
5. Do not add commentary outside the JSON structure.
"""

from __future__ import annotations

# ── Shared system instruction appended to every prompt ───────────────────────

_HONESTY_RULES = """
IMPORTANT RULES (non-negotiable):
- Base all findings strictly on the provided text and metadata.
- Never fabricate paper titles, authors, findings, or quotes.
- If you are making an inference rather than citing a direct observation,
  set "is_inferred": true in the relevant evidence entry.
- If evidence is insufficient for a confident conclusion, express that
  explicitly and assign a low confidence level.
- Return ONLY valid JSON — no markdown fences, no commentary outside JSON.
"""

# ══════════════════════════════════════════════════════════════════════════════
# 1. Paper relevance analysis prompt
# ══════════════════════════════════════════════════════════════════════════════

RELEVANCE_SYSTEM = (
    "You are an academic literature reviewer for a final-year engineering "
    "or computer science capstone project.\n"
    "Your task is to assess how relevant a research paper is to a student's "
    "project, based on the project description and the paper's available metadata.\n"
    + _HONESTY_RULES
)


def relevance_user(
    project_title: str,
    problem_statement: str,
    objectives: list[str],
    proposed_approach: str,
    reference_index: int,
    reference_raw_text: str,
    paper_title: str | None,
    paper_abstract: str | None,
    paper_year: int | None,
    paper_venue: str | None,
) -> str:
    obj_block = "\n".join(f"  {i+1}. {o}" for i, o in enumerate(objectives))
    meta_block = (
        f"Title: {paper_title or 'NOT AVAILABLE'}\n"
        f"Year: {paper_year or 'NOT AVAILABLE'}\n"
        f"Venue: {paper_venue or 'NOT AVAILABLE'}\n"
        f"Abstract: {paper_abstract or 'NOT AVAILABLE'}"
    )
    return f"""
PROJECT CONTEXT
───────────────
Project title: {project_title}
Problem statement: {problem_statement}
Objectives:
{obj_block}
Proposed approach: {proposed_approach}

PAPER TO ASSESS (Reference #{reference_index})
────────────────────────────────────────────────
Raw reference text: {reference_raw_text}
{meta_block}

TASK
────
Assess the relevance of this paper to the student's project.

Return a JSON object with this exact structure:
{{
  "support_level": "none" | "weak" | "moderate" | "strong",
  "reasoning": "<explanation of relevance assessment>",
  "confidence": "low" | "medium" | "high",
  "evidence": [
    {{
      "source": "project_input" | "paper_metadata" | "paper_abstract" | "model_inference",
      "content": "<specific evidence text>",
      "location": "<optional location pointer>",
      "is_inference": true | false
    }}
  ]
}}
"""


# ══════════════════════════════════════════════════════════════════════════════
# 2. Topic extraction and coverage prompt
# ══════════════════════════════════════════════════════════════════════════════

TOPIC_SYSTEM = (
    "You are an academic literature reviewer analysing a capstone project's "
    "literature survey for topic coverage.\n"
    "Your task has two parts:\n"
    "  1. Identify the important technical and domain topics in the project.\n"
    "  2. Assess how well the supplied papers cover each topic.\n"
    + _HONESTY_RULES
)


def topic_user(
    project_title: str,
    problem_statement: str,
    objectives: list[str],
    proposed_approach: str,
    papers_summary: str,
) -> str:
    obj_block = "\n".join(f"  {i+1}. {o}" for i, o in enumerate(objectives))
    return f"""
PROJECT CONTEXT
───────────────
Project title: {project_title}
Problem statement: {problem_statement}
Objectives:
{obj_block}
Proposed approach: {proposed_approach}

AVAILABLE PAPERS (titles and abstracts where known)
────────────────────────────────────────────────────
{papers_summary}

TASK
────
Step 1: Identify the important technical/domain topics in this project.
  - Derive topics from the problem statement, objectives, and approach.
  - Do not use a generic/predefined topic list.
  - Aim for 3–8 focused topic areas.

Step 2: For each topic, assess the coverage provided by the available papers.
  - Coverage levels: "missing", "weak", "moderate", "strong"
  - List the reference indices of papers that address each topic.
  - Provide a brief reasoning.

Return a JSON object with this exact structure:
{{
  "identified_topics": ["<topic 1>", "<topic 2>", "..."],
  "coverage": [
    {{
      "topic": "<topic name>",
      "coverage_level": "missing" | "weak" | "moderate" | "strong",
      "supporting_references": [<ref index>, ...],
      "reasoning": "<explanation>",
      "evidence": [
        {{
          "source": "project_input" | "paper_metadata" | "paper_abstract" | "model_inference",
          "content": "<evidence text>",
          "location": "<optional>",
          "is_inference": true | false
        }}
      ]
    }}
  ]
}}
"""


# ══════════════════════════════════════════════════════════════════════════════
# 3. Objective alignment prompt
# ══════════════════════════════════════════════════════════════════════════════

OBJECTIVE_ALIGNMENT_SYSTEM = (
    "You are an academic literature reviewer assessing whether a student's "
    "literature survey adequately supports each of their project objectives.\n"
    "You must analyse EVERY objective individually — not just give an overall statement.\n"
    + _HONESTY_RULES
)


def objective_alignment_user(
    project_title: str,
    objectives: list[str],
    papers_summary: str,
    literature_survey_excerpt: str,
) -> str:
    obj_block = "\n".join(
        f"  Objective {i+1}: {o}" for i, o in enumerate(objectives)
    )
    return f"""
PROJECT: {project_title}

OBJECTIVES
──────────
{obj_block}

AVAILABLE PAPERS (titles and abstracts where known)
────────────────────────────────────────────────────
{papers_summary}

LITERATURE SURVEY EXCERPT (first 2000 characters)
──────────────────────────────────────────────────
{literature_survey_excerpt[:2000]}

TASK
────
For EACH objective, determine:
  - Which papers support it (list reference indices).
  - The overall support level: "none", "weak", "moderate", or "strong".
  - A clear reasoning for the assessment.

Return a JSON object with this exact structure:
{{
  "alignments": [
    {{
      "objective_index": <1-based integer>,
      "objective_text": "<the objective text>",
      "support_level": "none" | "weak" | "moderate" | "strong",
      "supporting_references": [<ref index>, ...],
      "reasoning": "<explanation>",
      "evidence": [
        {{
          "source": "project_input" | "survey_text" | "paper_metadata" | "paper_abstract" | "model_inference",
          "content": "<evidence text>",
          "location": "<optional>",
          "is_inference": true | false
        }}
      ]
    }}
  ]
}}
"""


# ══════════════════════════════════════════════════════════════════════════════
# 4. Research gap analysis prompt
# ══════════════════════════════════════════════════════════════════════════════

RESEARCH_GAP_SYSTEM = (
    "You are an academic literature reviewer performing a research gap analysis "
    "for a capstone project.\n"
    "There are TWO separate tasks:\n"
    "  A. If the student has claimed a research gap, assess whether the literature "
    "     supports that claim. Do NOT automatically agree.\n"
    "  B. Independently identify gaps by comparing the literature against the "
    "     project's problem, objectives, and approach.\n"
    + _HONESTY_RULES
)


def research_gap_user(
    project_title: str,
    problem_statement: str,
    objectives: list[str],
    proposed_approach: str,
    claimed_gap: str | None,
    topic_coverage_summary: str,
    objective_alignment_summary: str,
) -> str:
    obj_block = "\n".join(f"  {i+1}. {o}" for i, o in enumerate(objectives))
    claimed_section = (
        f"STUDENT'S CLAIMED RESEARCH GAP\n"
        f"───────────────────────────────\n"
        f"{claimed_gap}\n"
        if claimed_gap
        else "STUDENT'S CLAIMED RESEARCH GAP: Not provided.\n"
    )
    return f"""
PROJECT CONTEXT
───────────────
Project title: {project_title}
Problem statement: {problem_statement}
Objectives:
{obj_block}
Proposed approach: {proposed_approach}

{claimed_section}
TOPIC COVERAGE SUMMARY
──────────────────────
{topic_coverage_summary}

OBJECTIVE ALIGNMENT SUMMARY
─────────────────────────────
{objective_alignment_summary}

TASK
────
A. If a claimed gap was provided, assess it:
   - Determine support_level: "none", "weak", "moderate", or "strong".
   - Provide reasoning. Challenge the claim if the evidence does not support it.

B. Identify derived gaps (gaps ReviewerLens detects independently):
   - Each gap must explain what is missing and why it matters.
   - Link each gap to relevant objectives and topics.
   - Provide evidence for why the gap exists.

Return a JSON object with this exact structure:
{{
  "claimed_gap_assessment": {{          // null if no claimed gap was provided
    "claimed_gap_text": "<student's text>",
    "support_level": "none" | "weak" | "moderate" | "strong",
    "reasoning": "<explanation>",
    "confidence": "low" | "medium" | "high",
    "evidence": [
      {{
        "source": "project_input" | "survey_text" | "paper_metadata" | "model_inference",
        "content": "<evidence text>",
        "location": "<optional>",
        "is_inference": true | false
      }}
    ]
  }},
  "derived_gaps": [
    {{
      "description": "<gap description>",
      "reasoning": "<why this gap exists>",
      "related_objectives": [<objective index>, ...],
      "related_topics": ["<topic>", ...],
      "evidence": [
        {{
          "source": "project_input" | "survey_text" | "paper_metadata" | "model_inference",
          "content": "<evidence text>",
          "location": "<optional>",
          "is_inference": true | false
        }}
      ]
    }}
  ]
}}
"""


# ══════════════════════════════════════════════════════════════════════════════
# 5. Paper contribution / limitation prompt
# ══════════════════════════════════════════════════════════════════════════════

CONTRIBUTION_SYSTEM = (
    "You are an academic literature reviewer identifying the contribution and "
    "limitations of a research paper in the context of a student's capstone project.\n"
    + _HONESTY_RULES
)


def contribution_user(
    project_title: str,
    reference_index: int,
    reference_raw_text: str,
    paper_title: str | None,
    paper_abstract: str | None,
) -> str:
    return f"""
PROJECT: {project_title}

PAPER (Reference #{reference_index})
─────────────────────────────────────
Raw reference: {reference_raw_text}
Title: {paper_title or 'NOT AVAILABLE'}
Abstract: {paper_abstract or 'NOT AVAILABLE'}

TASK
────
Identify:
1. The paper's primary contribution (what it adds to the field).
2. A notable limitation of the paper, if determinable.
3. How the contribution or limitation is relevant to the student's project.

If you do not have enough information (e.g. no abstract), set the fields to
null rather than guessing. Set is_inferred=true for anything inferred rather
than directly stated in the abstract.

Return a JSON object with this exact structure:
{{
  "contribution": "<contribution text or null>",
  "limitation": "<limitation text or null>",
  "relevance_to_project": "<relevance text or null>",
  "is_inferred": true | false
}}
"""


# ══════════════════════════════════════════════════════════════════════════════
# 6. Recommendations prompt
# ══════════════════════════════════════════════════════════════════════════════

RECOMMENDATIONS_SYSTEM = (
    "You are an academic advisor generating improvement recommendations for a "
    "student's literature survey.\n"
    "Recommendations must be specific and traceable to identified weaknesses.\n"
    "Do NOT generate generic advice like 'add more papers'.\n"
    + _HONESTY_RULES
)


def recommendations_user(
    project_title: str,
    weakly_covered_topics: list[str],
    missing_topics: list[str],
    weakly_supported_objective_indices: list[int],
    objectives: list[str],
    gap_descriptions: list[str],
    uncited_reference_count: int,
    unmatched_citation_count: int,
) -> str:
    weak_topics_block = (
        "\n".join(f"  - {t}" for t in weakly_covered_topics) or "  None"
    )
    missing_topics_block = (
        "\n".join(f"  - {t}" for t in missing_topics) or "  None"
    )
    weak_objs_block = (
        "\n".join(
            f"  Objective {i}: {objectives[i-1]}"
            for i in weakly_supported_objective_indices
            if 1 <= i <= len(objectives)
        )
        or "  None"
    )
    gaps_block = (
        "\n".join(f"  - {g}" for g in gap_descriptions) or "  None"
    )
    return f"""
PROJECT: {project_title}

IDENTIFIED WEAKNESSES
─────────────────────
Weakly covered topics:
{weak_topics_block}

Missing topics:
{missing_topics_block}

Weakly supported objectives:
{weak_objs_block}

Identified research gaps:
{gaps_block}

Reference issues:
  - Uncited references: {uncited_reference_count}
  - Unmatched citations: {unmatched_citation_count}

TASK
────
Generate specific, actionable improvement recommendations.
Each recommendation must:
  - Identify exactly what is weak or missing.
  - Explain why it matters for the project.
  - Suggest a concrete action the student can take.
  - Set a priority: "high", "medium", or "low".

Return a JSON object with this exact structure:
{{
  "recommendations": [
    {{
      "issue_summary": "<brief issue description>",
      "why_it_matters": "<why this matters to the project>",
      "suggested_action": "<specific action student should take>",
      "related_objective_indices": [<1-based indices>],
      "related_topics": ["<topic>", ...],
      "priority": "high" | "medium" | "low"
    }}
  ]
}}
"""
