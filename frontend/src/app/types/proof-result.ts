import type { AbstractStatementNode } from "./statements/nodes/abstract-statement-node";
import type { IAbstractStatementImpl } from "./statements/abstract-statement";

/**
 * Detailed KeY results sent by the backend for each statement (field "proofResults").
 * Mirrors edu.kit.cbc.common.corc.proof.ProofResult in the backend.
 */
export type ProofStatus = "PROVEN" | "FAILED" | "ERROR";

export type ProofObligation =
  | "STATEMENT_CORRECTNESS"
  | "PRE_IMPLIES_POST"
  | "PRE_IMPLIES_GUARDS"
  | "VARIANT_TERMINATION"
  | "PRE_IMPLIES_INVARIANT"
  | "INVARIANT_AND_NOT_GUARD_IMPLIES_POST";

export interface IProofResult {
  obligation: ProofObligation | null;
  status: ProofStatus;
  openGoals: string[];
  totalOpenGoals: number;
  errorMessage: string | null;
}

/** A proof result together with the name of the statement it belongs to. */
export interface StatementProofResult {
  statementName: string;
  result: IProofResult;
}

const OBLIGATION_DESCRIPTIONS: Record<ProofObligation, string> = {
  STATEMENT_CORRECTNESS: "the statement establishes the postcondition",
  PRE_IMPLIES_POST: "the precondition implies the postcondition",
  PRE_IMPLIES_GUARDS: "the precondition implies at least one guard",
  VARIANT_TERMINATION: "the variant decreases, so the loop terminates",
  PRE_IMPLIES_INVARIANT: "the precondition implies the invariant",
  INVARIANT_AND_NOT_GUARD_IMPLIES_POST:
    "the invariant and the negated guard imply the postcondition",
};

/** Plain-language description of what a check was trying to prove. */
export function describeObligation(obligation: ProofObligation | null): string {
  return obligation ? OBLIGATION_DESCRIPTIONS[obligation] : "this check";
}

/**
 * Collects the proof results of every statement in a verification response.
 * Walks the raw JSON so it works for all statement types without knowing their child fields.
 */
export function collectProofResults(formula: unknown): StatementProofResult[] {
  const collected: StatementProofResult[] = [];
  const visit = (value: unknown) => {
    if (Array.isArray(value)) {
      value.forEach(visit);
      return;
    }
    if (!value || typeof value !== "object") {
      return;
    }
    const node = value as Record<string, unknown>;
    if (Array.isArray(node["proofResults"])) {
      const statementName =
        typeof node["name"] === "string" && node["name"] ? node["name"] : "unnamed";
      (node["proofResults"] as IProofResult[]).forEach((result) =>
        collected.push({ statementName, result }),
      );
    }
    Object.values(node).forEach(visit);
  };
  visit(formula);
  return collected;
}

/**
 * Turns one KeY open goal ("assumptions ==> claims") into a readable sentence.
 * Technical facts such as wellFormed(heap) are left out.
 */
export function formatOpenGoal(openGoal: string): string {
  const separator = openGoal.indexOf("==>");
  if (separator < 0) {
    return `Unproven: ${openGoal.trim()}`;
  }
  const assumptions = splitTopLevel(openGoal.slice(0, separator)).filter(
    (part) => !/^wellFormed\(\w+\)$/.test(part),
  );
  const claims = splitTopLevel(openGoal.slice(separator + 3));

  if (claims.length === 0 && assumptions.length > 0) {
    return `Unproven case: ${assumptions.join(" and ")}`;
  }
  if (claims.length > 0 && assumptions.length > 0) {
    return `Unproven: ${claims.join(" or ")}, assuming ${assumptions.join(" and ")}`;
  }
  if (claims.length > 0) {
    return `Unproven: ${claims.join(" or ")}`;
  }
  return `Unproven: ${openGoal.trim()}`;
}

/** Splits a sequent side at commas that are not inside brackets. */
function splitTopLevel(text: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let current = "";
  for (const char of text) {
    if ("([{".includes(char)) {
      depth++;
    } else if (")]}".includes(char)) {
      depth--;
    }
    if (char === "," && depth === 0) {
      parts.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  parts.push(current);
  return parts.map((part) => part.replace(/\s+/g, " ").trim()).filter((part) => part.length > 0);
}

export interface RepairPlanStep {
  path: number[];
  type: IAbstractStatementImpl["type"];
  guidance: string;
  proofResults: IProofResult[];
}

export interface FailedRepairTarget extends RepairPlanStep {
  node: AbstractStatementNode;
}

export interface RepairSearch {
  targets: FailedRepairTarget[];
  isCurrent: () => boolean;
}

/** Bind the Python repair plan to the matching nodes in the current editor. */
export function bindRepairTargets(plan: RepairPlanStep[], root: AbstractStatementNode | undefined): FailedRepairTarget[] {
  return plan.flatMap(step => {
    let node = root;
    for (const index of step.path) node = node?.children[index];
    return node && node.statement.type === step.type ? [{...step, node}] : [];
  });
}
