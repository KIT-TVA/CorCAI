import { HttpClient } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { BehaviorSubject, Observable } from "rxjs";
import { environment } from "../../../environments/environment";
import { ICondition } from "../../types/condition/condition";
import {
  RepairableField,
  RepairProposal,
  StepRequest,
  RepairResponse,
  RepairStatementType,
} from "../../types/repair";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import { CompositionStatementNode } from "../../types/statements/nodes/composition-statement-node";
import { RepetitionStatementNode } from "../../types/statements/nodes/repetition-statement-node";
import { SelectionStatementNode } from "../../types/statements/nodes/selection-statement-node";
import { SimpleStatementNode } from "../../types/statements/nodes/simple-statement-node";
import { LLM_PROVIDERS, LLMProviderOption } from "../ai-chat/ai-chat.service";
import {
  detectSpecificationChange,
  hasOwnFailedCheck,
  SpecificationChange,
} from "../../types/specification-change";
import { ProjectService } from "../project/project.service";
import { NetworkJobService } from "../tree/network/network-job.service";
import { TreeService } from "../tree/tree.service";

/** Step types the Repairer can work on (ROOT and SKIP have nothing an agent may change). */
const REPAIRABLE_TYPES: RepairStatementType[] = [
  "STATEMENT",
  "COMPOSITION",
  "SELECTION",
  "REPETITION",
];

export type ApplyResult = "applied" | "changed-meanwhile" | "unknown-field";

/** Default model of the agents: KIT Claude Sonnet (falls back to the first model if the list changes). */
export const AGENT_DEFAULT_PROVIDER: LLMProviderOption =
  LLM_PROVIDERS.find((p) => p.provider === "KIT" && p.model.includes("claude")) ??
  LLM_PROVIDERS[0];

/**
 * Connects a refinement step in the editor with the Repairer agent.
 * Proposals are only applied after the user accepted them (F02, F03).
 */
@Injectable({
  providedIn: "root",
})
export class RepairService {
  private readonly http = inject(HttpClient);
  private readonly treeService = inject(TreeService);
  private readonly networkJobService = inject(NetworkJobService);
  private readonly projectService = inject(ProjectService);

  private static readonly repairPath = "/agents/repair";

  /**
   * Model used by the agents (Diagnoser, Repairer). Independent of the AI chat's model:
   * small models gave wrong diagnoses in tests, so the agents default to KIT Claude Sonnet.
   */
  public agentProvider: LLMProviderOption = AGENT_DEFAULT_PROVIDER;

  /** A failed step of a supported type can be repaired. */
  public canRepair(node: AbstractStatementNode): boolean {
    return (
      node.statement.nodeState === "failed" &&
      REPAIRABLE_TYPES.includes(node.statement.type as RepairStatementType)
    );
  }

  /** Label of the AI model the agents ask. */
  public get modelLabel(): string {
    return this.agentProvider.label;
  }

  /**
   * Asks the Repairer for proposals.
   * @param diagnosis optional Diagnoser result, so the proposals target the diagnosed problem
   */
  public requestRepair(
    node: AbstractStatementNode,
    diagnosis?: string,
  ): Observable<RepairResponse> {
    const request = this.buildRequest(node);
    if (diagnosis) {
      request.diagnosis = diagnosis;
    }
    return this.http.post<RepairResponse>(
      environment.apiUrl + RepairService.repairPath,
      request,
    );
  }

  /**
   * Detects "this step was proven before, now only its pre/postcondition changed and it fails".
   * In that case a code repair cannot help, and the user should be told clearly.
   */
  public specificationChange(node: AbstractStatementNode): SpecificationChange | null {
    node.finalize();
    return hasOwnFailedCheck(node.statement)
      ? detectSpecificationChange(node.statement)
      : null;
  }

  /** Collects everything an agent needs about one step from the editor. */
  public buildRequest(node: AbstractStatementNode): StepRequest {
    const provider = this.agentProvider;
    const request: StepRequest = {
      provider: provider.provider,
      model: provider.model,
      statementName: node.statement.name,
      statementType: node.statement.type as RepairStatementType,
      preCondition: node.precondition.getValue().condition,
      postCondition: node.postcondition.getValue().condition,
      javaVariables: (this.treeService.rootFormula?.javaVariables ?? []).map(
        (v) => ({ name: v.name, kind: v.kind }),
      ),
      globalConditions: this.treeService.conditions.map((c) => c.condition),
      proofResults: node.statement.proofResults ?? [],
      projectId: this.projectService.projectId,
    };
    if (node instanceof SimpleStatementNode) {
      request.programStatement = node.programStatement.getValue().condition;
    } else if (node instanceof CompositionStatementNode) {
      request.intermediateCondition =
        node.intermediateCondition.getValue().condition;
    } else if (node instanceof SelectionStatementNode) {
      request.guards = node.guards.map((g) => g.getValue().condition);
    } else if (node instanceof RepetitionStatementNode) {
      request.loopGuard = node.guard.getValue().condition;
      request.invariant = node.invariant.getValue().condition;
      request.variant = node.variant.getValue().condition;
    }
    return request;
  }

  /**
   * Writes an accepted proposal into the step.
   * Refuses if the field was edited after the proposal was made, so a stale suggestion never overwrites user work.
   * @param newValue the value to write; differs from proposal.newValue if the user edited it
   */
  public applyProposal(
    node: AbstractStatementNode,
    proposal: RepairProposal,
    newValue: string,
  ): ApplyResult {
    const target = this.fieldSubject(node, proposal.field, proposal.index);
    if (!target) {
      return "unknown-field";
    }
    const current = target.getValue();
    if (normalize(current.condition) !== normalize(proposal.oldValue ?? "")) {
      return "changed-meanwhile";
    }
    // Change the existing object, like manual edits do, so steps sharing this condition see the change too.
    current.condition = newValue;
    target.next(current);

    node.statement.proofResults = [];
    this.treeService.markSubtreeUnverified(node);
    return "applied";
  }

  /** Verifies the step with KeY, the same way as its "verify" button (F09). */
  public verify(node: AbstractStatementNode, onComplete: () => void): void {
    this.treeService.finalizeStatements();
    this.networkJobService.verifyStatement(
      this.treeService.createTempFormulaFromNode(node),
      node,
      this.projectService.projectId,
      this.treeService.urn,
      onComplete,
    );
  }

  private fieldSubject(
    node: AbstractStatementNode,
    field: RepairableField,
    index: number | null,
  ): BehaviorSubject<ICondition> | undefined {
    if (field === "PROGRAM_STATEMENT" && node instanceof SimpleStatementNode) {
      return node.programStatement;
    }
    if (field === "INTERMEDIATE_CONDITION" && node instanceof CompositionStatementNode) {
      return node.intermediateCondition;
    }
    if (field === "GUARD" && node instanceof SelectionStatementNode && index !== null) {
      return node.guards[index];
    }
    if (node instanceof RepetitionStatementNode) {
      switch (field) {
        case "LOOP_GUARD":
          return node.guard;
        case "INVARIANT":
          return node.invariant;
        case "VARIANT":
          return node.variant;
      }
    }
    return undefined;
  }
}

function normalize(text: string): string {
  return (text ?? "").replace(/\s+/g, "");
}
