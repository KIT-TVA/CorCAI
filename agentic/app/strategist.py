"""Stateless Strategist agent implementation."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from fastapi import HTTPException

from .schemas import OutlineNodeType, RefinementRule, StrategistInvocationRequest, StrategyPlan, StrategyResponse

SYSTEM_PROMPT = """You are the WebCorC Strategist. Propose a high-level algorithm and refinement-tree outline for the supplied approved CbC specification.
Return only a concise JSON object matching the requested schema. Give the recommended algorithm its name, a one-sentence rationale, and up to three short alternatives when useful.
Represent the outline as one recursive WebCorC-shaped tree. Use these exact node types: STATEMENT, COMPOSITION, SELECTION, REPETITION, SKIP. STATEMENT is an abstract leaf; COMPOSITION is the sequence/composition rule and has ordered firstStatement and secondStatement children; SELECTION has ordered commands for its branches; REPETITION has a loopStatement child; SKIP is a leaf. Put a short abstract intent only in STATEMENT.abstractStatement. Include only needed auxiliary variables and material restrictions.
Include only the fields belonging to each node type. STATEMENT has type and abstractStatement; COMPOSITION has type, firstStatement and secondStatement; SELECTION has type and commands; REPETITION has type and loopStatement; SKIP has only type. Omit all other fields, including null or empty fields.
Use the outline examples as structural guidance. Choose the algorithm and tree for the supplied specification independently.
Do not copy the WebCorC diagram object. Do not include names, IDs, positions, preconditions, postconditions, intermediate conditions, guards, loop guards, invariants, variants, proof flags, or program code. Do not fill concrete rule parameters: assignment expressions, sequence intermediate conditions, selection guards, and loop conditions belong to the Proposer. Do not modify or reinterpret the specification, and do not claim that a plan is verified.
If user_feedback is supplied for a redirected run, treat it as the user's new direction and regenerate a plan from the approved specification. No prior proposal or chat history is supplied.
"""

# Abstract outlines derived from requests/linear_search.json and requests/max_element.json.
OUTLINE_EXAMPLES = [
    {
        "algorithm": "Linear search",
        "outline": {
            "type": "COMPOSITION",
            "firstStatement": {"type": "STATEMENT", "abstractStatement": "Initialize the search index."},
            "secondStatement": {
                "type": "REPETITION",
                "loopStatement": {"type": "STATEMENT", "abstractStatement": "Move the search index backward."},
            },
        },
    },
    {
        "algorithm": "Maximum element",
        "outline": {
            "type": "COMPOSITION",
            "firstStatement": {
                "type": "COMPOSITION",
                "firstStatement": {"type": "STATEMENT", "abstractStatement": "Initialize the maximum index."},
                "secondStatement": {"type": "STATEMENT", "abstractStatement": "Initialize the scan index."},
            },
            "secondStatement": {
                "type": "REPETITION",
                "loopStatement": {
                    "type": "COMPOSITION",
                    "firstStatement": {
                        "type": "SELECTION",
                        "commands": [
                            {"type": "STATEMENT", "abstractStatement": "Update the maximum index."},
                            {"type": "SKIP"},
                        ],
                    },
                    "secondStatement": {"type": "STATEMENT", "abstractStatement": "Advance the scan index."},
                },
            },
        },
    },
]


class StrategistAgent:
    """Runs one isolated Strategist invocation and validates its typed result."""

    def run(self, invocation: StrategistInvocationRequest) -> StrategyResponse:
        return StrategyResponse(
            plan=self._parse_plan(self._call_model(invocation)),
        )

    def _call_model(self, invocation: StrategistInvocationRequest) -> str:
        gateway = os.environ.get("WEBCORC_LLM_GATEWAY_URL", "").strip()
        if not gateway:
            raise HTTPException(status_code=503, detail="Strategist model gateway is not configured.")
        payload = {
            "provider": invocation.model_selection.provider.value,
            "model": invocation.model_selection.model,
            "input": [
                {"role": "user", "content": SYSTEM_PROMPT + "\n\n" + json.dumps({
                    "approved_specification": invocation.agent_input.specification.model_dump(),
                    **(
                        {"user_feedback": invocation.agent_input.user_feedback}
                        if invocation.agent_input.user_feedback
                        else {}
                    ),
                    "available_refinement_rules": [rule.value for rule in RefinementRule],
                    "webcorc_outline_node_types": [node_type.value for node_type in OutlineNodeType],
                    "outline_examples": OUTLINE_EXAMPLES,
                    "required_output_shape": {
                        "algorithm": "string", "rationale": "string",
                        "alternatives": [{"algorithm": "string", "rationale": "short string"}],
                        "outline": "one recursive node following the field rules and examples above",
                        "auxiliary_variables": ["string"], "restrictions": ["short string"],
                    },
                }, ensure_ascii=False)},
            ],
        }
        gateway_request = urllib.request.Request(
            gateway,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(gateway_request, timeout=180) as response:
                result = json.loads(response.read().decode("utf-8"))
                text = result.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise HTTPException(status_code=502, detail="The selected model returned an empty response.")
                return text
        except urllib.error.HTTPError as error:
            raise HTTPException(status_code=502, detail="The selected model request failed.") from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise HTTPException(status_code=503, detail="The selected model could not be reached.") from error

    @staticmethod
    def _parse_plan(text: str) -> StrategyPlan:
        candidate = text.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", candidate, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            candidate = fenced.group(1)
        try:
            return StrategyPlan.model_validate_json(candidate)
        except Exception as error:
            raise HTTPException(
                status_code=502,
                detail="The Strategist response did not match its required schema.",
            ) from error
