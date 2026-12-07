/**
 * Types of the Diagnoser agent (POST /agents/diagnose).
 * Mirror edu.kit.cbc.agents.diagnoser.* in the backend.
 */
export type FailureCategory =
  | "ERROR_IN_STEP"
  | "PROVER_LIMITATION"
  | "TOOL_ERROR"
  | "UNCLEAR";

export type Culprit =
  | "PROGRAM_STATEMENT"
  | "INTERMEDIATE_CONDITION"
  | "GUARD"
  | "LOOP_GUARD"
  | "INVARIANT"
  | "VARIANT"
  | "PRECONDITION"
  | "POSTCONDITION"
  | "UNKNOWN";

export type Confidence = "HIGH" | "MEDIUM" | "LOW";

export interface Diagnosis {
  summary: string;
  category: FailureCategory;
  culprit: Culprit;
  culpritIndex: number | null;
  explanation: string;
  example: string | null;
  nextStep: string | null;
  confidence: Confidence;
}

export interface DiagnosisResponse {
  statementName: string;
  diagnosis: Diagnosis | null;
  message: string | null;
  /** false if WebCorC derived the diagnosis from KeY's result without an LLM. */
  aiGenerated: boolean;
}

export const CATEGORY_LABELS: Record<
  FailureCategory,
  { label: string; severity: "danger" | "warn" | "secondary" | "info" }
> = {
  ERROR_IN_STEP: { label: "Real error in this step", severity: "danger" },
  PROVER_LIMITATION: { label: "Probably a KeY limitation", severity: "warn" },
  TOOL_ERROR: { label: "KeY could not run", severity: "warn" },
  UNCLEAR: { label: "Cause unclear", severity: "secondary" },
};

/** Human-readable name of the culprit, e.g. "Guard 2" or "Postcondition". */
export function describeCulprit(culprit: Culprit, index: number | null): string {
  switch (culprit) {
    case "PROGRAM_STATEMENT":
      return "Statement";
    case "INTERMEDIATE_CONDITION":
      return "Intermediate condition";
    case "GUARD":
      return index === null ? "A guard" : `Guard ${index + 1}`;
    case "LOOP_GUARD":
      return "Loop guard";
    case "INVARIANT":
      return "Invariant";
    case "VARIANT":
      return "Variant";
    case "PRECONDITION":
      return "Precondition";
    case "POSTCONDITION":
      return "Postcondition";
    case "UNKNOWN":
      return "Not clear";
  }
}

/** Plain text of a diagnosis, handed to the Repairer as data (Diagnose → Repair). */
export function diagnosisAsText(diagnosis: Diagnosis): string {
  return [
    diagnosis.summary,
    diagnosis.explanation,
    diagnosis.example ? `Example: ${diagnosis.example}` : "",
    `Most likely wrong: ${describeCulprit(diagnosis.culprit, diagnosis.culpritIndex)}.`,
  ]
    .filter((part) => part)
    .join(" ");
}
