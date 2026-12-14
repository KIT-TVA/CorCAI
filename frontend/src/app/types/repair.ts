import { IJavaVariable } from "./JavaVariable";
import { IProofResult } from "./proof-result";
import { LLMProviderType } from "../services/ai-chat/ai-message";

/**
 * Types of the Repairer agent (POST /agents/repair).
 * Wire contract shared with the Python repair agent.
 */
export type RepairableField =
  | "PROGRAM_STATEMENT"
  | "INTERMEDIATE_CONDITION"
  | "GUARD"
  | "LOOP_GUARD"
  | "INVARIANT"
  | "VARIANT";

export type RepairStatementType =
  | "STATEMENT"
  | "COMPOSITION"
  | "SELECTION"
  | "REPETITION"
  | "SKIP";

export interface RepairRequest {
  provider: LLMProviderType;
  model: string;
  statementName: string;
  statementType: RepairStatementType;
  preCondition: string;
  postCondition: string;
  programStatement?: string;
  intermediateCondition?: string;
  guards?: string[];
  loopGuard?: string;
  invariant?: string;
  variant?: string;
  javaVariables: IJavaVariable[];
  globalConditions: string[];
  proofResults: IProofResult[];
  guidance?: string;
  firstAssignment?: string;
}

/** KeY's verdict on a proposal before approval. A real KeY result, not AI output. */
export type PreCheckStatus = "PROVEN" | "NOT_CHECKED" | "ERROR" | "FAILED";

export interface KeyPreCheck {
  status: PreCheckStatus;
  results: IProofResult[];
  note: string;
}

export interface RepairProposal {
  source?: "assignment";
  field: RepairableField;
  index: number | null;
  oldValue: string | null;
  newValue: string;
  reason: string;
  keyPreCheck: KeyPreCheck | null;
}

export interface RejectedProposal {
  field: string | null;
  newValue: string | null;
  reason: string;
}

export interface RepairResponse {
  statementName: string;
  proposals: RepairProposal[];
  rejected: RejectedProposal[];
  message: string | null;
  aiGenerated: boolean;
}

/** Human-readable name of a field, e.g. "Guard 2" or "Invariant". */
export function describeField(field: RepairableField, index: number | null): string {
  switch (field) {
    case "PROGRAM_STATEMENT":
      return "Statement";
    case "INTERMEDIATE_CONDITION":
      return "Intermediate condition";
    case "GUARD":
      return `Guard ${(index ?? 0) + 1}`;
    case "LOOP_GUARD":
      return "Loop guard";
    case "INVARIANT":
      return "Invariant";
    case "VARIANT":
      return "Variant";
  }
}
