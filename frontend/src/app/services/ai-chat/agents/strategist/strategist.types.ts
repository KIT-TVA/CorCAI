import type { LLMProviderType } from "../../ai-message";

export interface StrategistInput {
  specification: {
    precondition: string;
    postcondition: string;
    variables: { declaration: string; kind: string }[];
    global_conditions: string[];
  };
  user_feedback?: string;
}

export interface ModelSelection {
  provider: LLMProviderType;
  model: string;
}

export interface StrategistInvocationRequest {
  agent_input: StrategistInput;
  model_selection: ModelSelection;
}

export type StrategyOutlineNode =
  | { type: "STATEMENT"; abstractStatement: string }
  | {
      type: "COMPOSITION";
      firstStatement: StrategyOutlineNode;
      secondStatement: StrategyOutlineNode;
    }
  | { type: "SELECTION"; commands: StrategyOutlineNode[] }
  | { type: "REPETITION"; loopStatement: StrategyOutlineNode }
  | { type: "SKIP" };

export interface StrategyPlan {
  algorithm: string;
  rationale: string;
  alternatives: { algorithm: string; rationale: string }[];
  outline: StrategyOutlineNode;
  auxiliary_variables: string[];
  restrictions: string[];
}

export interface StrategistResponse {
  plan: StrategyPlan;
}

export type StrategyRunStatus = "pending" | "complete" | "error";

export interface StrategistEntry {
  kind: "strategist";
  id: string;
  status: StrategyRunStatus;
  providerLabel: string;
  decision?: "accepted" | "redirected";
  redirectFeedback?: string;
  plan?: StrategyPlan;
  error?: string;
}
