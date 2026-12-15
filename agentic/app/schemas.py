"""Typed request and response schemas for the first agent workflow."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Provider(StrEnum):
    OPENAI = "OPENAI"
    ANTHROPIC = "ANTHROPIC"
    XAI = "XAI"
    GOOGLE = "GOOGLE"
    KIT_AI_TOOLBOX = "KIT_AI_TOOLBOX"


class RefinementRule(StrEnum):
    ASSIGNMENT = "assignment"
    SEQUENCE = "sequence"
    SELECTION = "selection"
    REPETITION = "repetition"
    SKIP = "skip"


class OutlineNodeType(StrEnum):
    STATEMENT = "STATEMENT"
    COMPOSITION = "COMPOSITION"
    SELECTION = "SELECTION"
    REPETITION = "REPETITION"
    SKIP = "SKIP"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Variable(StrictModel):
    declaration: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=30)


class ApprovedSpecification(StrictModel):
    precondition: str = Field(min_length=1, max_length=8000)
    postcondition: str = Field(min_length=1, max_length=8000)
    variables: list[Variable] = Field(max_length=100)
    global_conditions: list[str] = Field(max_length=100)


class StrategyRequest(StrictModel):
    specification: ApprovedSpecification
    user_feedback: str | None = Field(default=None, max_length=2000)


class ModelSelection(StrictModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)


class StrategistInvocationRequest(StrictModel):
    agent_input: StrategyRequest
    model_selection: ModelSelection


class StrategyAlternative(StrictModel):
    algorithm: str = Field(min_length=1, max_length=300)
    rationale: str = Field(min_length=1, max_length=300)


class OutlineNode(StrictModel):
    """A proposed tree shape, using WebCorC statement types without proof state."""

    type: OutlineNodeType
    abstract_statement: str | None = Field(default=None, max_length=300, alias="abstractStatement")
    first_statement: OutlineNode | None = Field(default=None, alias="firstStatement")
    second_statement: OutlineNode | None = Field(default=None, alias="secondStatement")
    commands: list[OutlineNode] = Field(default_factory=list, max_length=5)
    loop_statement: OutlineNode | None = Field(default=None, alias="loopStatement")

    @model_validator(mode="after")
    def validate_tree_shape(self) -> "OutlineNode":
        has_composition_children = (
            self.first_statement is not None or self.second_statement is not None
        )
        has_children = (
            has_composition_children or bool(self.commands) or self.loop_statement is not None
        )

        if self.type == OutlineNodeType.STATEMENT:
            if not self.abstract_statement or has_children:
                raise ValueError("STATEMENT nodes require an abstract_statement and no children.")
        elif self.type == OutlineNodeType.COMPOSITION:
            if self.first_statement is None or self.second_statement is None:
                raise ValueError("COMPOSITION nodes require first_statement and second_statement.")
            if self.abstract_statement is not None or self.commands or self.loop_statement is not None:
                raise ValueError("COMPOSITION nodes may only contain their two ordered statements.")
        elif self.type == OutlineNodeType.SELECTION:
            if len(self.commands) < 2:
                raise ValueError("SELECTION nodes require at least two branch commands.")
            if self.abstract_statement is not None or has_composition_children or self.loop_statement is not None:
                raise ValueError("SELECTION nodes may only contain branch commands.")
        elif self.type == OutlineNodeType.REPETITION:
            if self.loop_statement is None:
                raise ValueError("REPETITION nodes require a loop_statement.")
            if self.abstract_statement is not None or has_composition_children or self.commands:
                raise ValueError("REPETITION nodes may only contain a loop_statement.")
        elif self.type == OutlineNodeType.SKIP and (self.abstract_statement is not None or has_children):
            raise ValueError("SKIP nodes cannot contain statement text or children.")

        return self


class StrategyPlan(StrictModel):
    algorithm: str = Field(min_length=1, max_length=300)
    rationale: str = Field(min_length=1, max_length=500)
    alternatives: list[StrategyAlternative] = Field(max_length=3)
    outline: OutlineNode
    auxiliary_variables: list[str] = Field(max_length=30)
    restrictions: list[str] = Field(max_length=5)


class StrategyResponse(StrictModel):
    plan: StrategyPlan
