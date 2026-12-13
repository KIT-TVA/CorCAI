import { HttpClient, HttpErrorResponse } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { BehaviorSubject, Observable, catchError, concatMap, defer, filter, from, map, of, take, throwError } from "rxjs";
import { environment } from "../../../environments/environment";
import { FailedRepairTarget, RepairSearch, collectProofResults } from "../../types/proof-result";
import { RootStatementNode } from "../../types/statements/nodes/root-statement-node";
import { CbcFormulaMapperService } from "../project/mapper/cbc-formula-mapper.service";
import { ICondition } from "../../types/condition/condition";
import {
  RepairableField,
  RepairProposal,
  RepairRequest,
  RepairResponse,
  RepairStatementType,
} from "../../types/repair";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import { CompositionStatementNode } from "../../types/statements/nodes/composition-statement-node";
import { RepetitionStatementNode } from "../../types/statements/nodes/repetition-statement-node";
import { SelectionStatementNode } from "../../types/statements/nodes/selection-statement-node";
import { SimpleStatementNode } from "../../types/statements/nodes/simple-statement-node";
import { AiChatService } from "../ai-chat/ai-chat.service";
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

/**
 * Connects a refinement step in the editor with the Repairer agent.
 * Proposals are only applied after the user accepted them (F02, F03).
 */
@Injectable({
  providedIn: "root",
})
export class RepairService {
  private readonly mapper = inject(CbcFormulaMapperService);
  private readonly http = inject(HttpClient);
  private readonly treeService = inject(TreeService);
  private readonly aiChatService = inject(AiChatService);
  private readonly networkJobService = inject(NetworkJobService);
  private readonly projectService = inject(ProjectService);

  private static readonly repairPath = "/agents/repair";

  /** A failed step of a supported type can be repaired. */
  public canRepair(node: AbstractStatementNode): boolean {
    return (
      node.statement.nodeState === "failed" &&
      REPAIRABLE_TYPES.includes(node.statement.type as RepairStatementType)
    );
  }

  /** Label of the AI model that will be asked (the one selected in the AI chat). */
  public get modelLabel(): string {
    return this.aiChatService.selectedProvider.label;
  }

  public requestRepair(node: AbstractStatementNode): Observable<RepairResponse> {
    return this.http.post<RepairResponse>(
      environment.apiUrl + RepairService.repairPath,
      this.buildRequest(node),
    );
  }

  findVerifiedRepair(search: RepairSearch, progress: (message: string) => void) {
    return from(search.targets).pipe(
      concatMap(target => defer(() => {
        if (!search.isCurrent()) return throwError(() => new Error("The diagram changed. Verify again to search this version."));
        progress(`Asking the Repairer about "${target.node.statement.name}"…`);
        const request = this.buildRequest(target.node);
        request.proofResults = collectProofResults(target.verified).map(entry => entry.result)
          .filter(result => result.status === "FAILED").slice(0, 10);
        const context = JSON.stringify(target.verified, (key, value) =>
          ["position", "proofResults", "id", "nodeState"].includes(key) ? undefined : value);
        const guidance = target.node instanceof CompositionStatementNode
          ? "Compare each intermediate conjunct with the entry contract and the first child's effects, including predicate arguments."
          : "Consider the failed step's implementation and contracts.";
        request.guidance = (guidance + " " + context).slice(0, 2000);
        const assignmentCandidate = this.assignmentIntermediate(target);
        return this.http.post<RepairResponse>(environment.apiUrl + RepairService.repairPath, request).pipe(
          concatMap(response => {
            if (!assignmentCandidate) return from(response.proposals);
            const alternatives = response.proposals.filter(p => normalize(p.newValue) !== normalize(assignmentCandidate.newValue));
            return from([assignmentCandidate, ...alternatives]);
          }),
          concatMap(proposal => defer(() => {
            if (!search.isCurrent()) throw new Error("The diagram changed. Verify again to search this version.");
            progress(`Checking "${target.node.statement.name}" in the full diagram with KeY…`);
            return this.checkCandidate(target, proposal).pipe(
              filter(proven => proven === true),
              map(() => ({target, proposal})),
            );
          })),
        );
      })),
      take(1),
    );
  }

  /** A first assignment can establish an equality while preserving facts from entry.
   * KeY checks both that implication and every downstream obligation before offering the edit.
   */
  private assignmentIntermediate(target: FailedRepairTarget): RepairProposal | undefined {
    const step = target.node;
    if (!(step instanceof CompositionStatementNode) || !(step.firstStatementNode instanceof SimpleStatementNode)) return;
    const source = step.firstStatementNode.programStatement.value.condition;
    const assignment = /^\s*([A-Za-z_$][\w$]*)\s*=(?!=)\s*([^;]+);\s*$/.exec(source);
    if (!assignment) return;
    const [, variable, expression] = assignment;
    const entry = step.precondition.value.condition.trim();
    const readsVariable = (text: string) => text.match(/[A-Za-z_$][\w$]*/g)?.includes(variable);
    if (readsVariable(entry) || readsVariable(expression)) return;
    const equality = `${variable} == (${expression.trim()})`;
    const newValue = entry === "true" ? equality : `(${entry}) && ${equality}`;
    const oldValue = step.intermediateCondition.value.condition;
    if (normalize(oldValue) === normalize(newValue)) return;
    return {field: "INTERMEDIATE_CONDITION", source: "assignment", index: null, oldValue, newValue, keyPreCheck: null,
      reason: `The first assignment establishes the value of ${variable} and preserves the entry condition.`};
  }

  private checkCandidate(target: FailedRepairTarget, proposal: RepairProposal): Observable<boolean> {
    const original = this.treeService.rootFormula!;
    const copy = this.mapper.importFormula(structuredClone(this.mapper.exportFormula(original)));
    const root = new RootStatementNode(copy.statement!, undefined);
    let step = root.childStatementNode;
    for (const index of target.path) step = step?.children[index];
    if (!step || this.changeField(step, proposal, proposal.newValue) !== "applied") return of(false);
    root.finalize();
    const params: Record<string, string> = {};
    if (this.projectService.projectId) params["projectId"] = this.projectService.projectId;
    return this.http.post<boolean>(environment.apiUrl + "/editor/repair-preview", this.mapper.exportFormula(copy), {params}).pipe(
      // A Java assignment expression can be invalid in a specification. Continue with the remaining candidates.
      catchError((error: HttpErrorResponse) => error.status === 400 ? of(false) : throwError(() => error)),
    );
  }

  /** Collects everything the Repairer needs about one step from the editor. */
  public buildRequest(node: AbstractStatementNode): RepairRequest {
    const provider = this.aiChatService.selectedProvider;
    const request: RepairRequest = {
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
    const result = this.changeField(node, proposal, newValue);
    if (result === "applied") {
      node.statement.proofResults = [];
      this.treeService.markSubtreeUnverified(node);
    }
    return result;
  }

  private changeField(node: AbstractStatementNode, proposal: RepairProposal, newValue: string): ApplyResult {
    const target = this.fieldSubject(node, proposal.field, proposal.index);
    if (!target) {
      return "unknown-field";
    }
    const current = target.getValue();
    if (normalize(current.condition) !== normalize(proposal.oldValue ?? "")) {
      return "changed-meanwhile";
    }
    // Change the existing object, like manual edits do, so steps sharing this condition see the change too.
    if (node instanceof CompositionStatementNode && proposal.field === "INTERMEDIATE_CONDITION") {
      const first = node.firstStatementNode;
      if (first && normalize(first.postcondition.value.condition) === normalize(current.condition)) {
        first.overridePostcondition(node.intermediateCondition);
      }
    }
    current.condition = newValue;
    target.next(current);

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
