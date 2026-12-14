import { HttpClient, HttpErrorResponse } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { ConsoleService } from "../../console/console.service";
import { catchError, exhaustMap, finalize, Observable, of, retry, Subject, takeWhile, timer } from "rxjs";
import {
  AiMessage,
  LLMMessage,
  LLMProviderType,
  LLMRequest,
  LLMResponse,
  WorkflowVerificationRef,
} from "../ai-message";
import { EditorService } from "../../editor/editor.service";
import { TreeService } from "../../tree/tree.service";
import { CbcFormulaMapperService } from "../../project/mapper/cbc-formula-mapper.service";
import { ProjectService } from "../../project/project.service";
import { ProjectStorageService } from "../../project/storage/project-storage.service";
import { Statement } from "../../../types/statements/simple-statement";
import { environment } from "../../../../environments/environment";
import { VerificationService } from "../../tree/verification/verification.service";
import { IAbstractStatement } from "../../../types/statements/abstract-statement";

import { bindRepairTargets, RepairPlanStep } from "../../../types/proof-result";

interface DiagramProof {
  version: number;
  operationId: string;
  pending: boolean;
  nodeStates: IAbstractStatement["nodeState"][];
}

/**
 * Service for sending the message in the ai chat to the backend to get an answer from an LLM.
 * Supports multiple providers via the provider/model parameters.
 */
@Injectable({
  providedIn: "root",
})
export class AiChatNetworkService {
  private http = inject(HttpClient);
  private consoleService = inject(ConsoleService);

  private readonly editor = inject(EditorService);
  private readonly tree = inject(TreeService);
  private readonly mapper = inject(CbcFormulaMapperService);
  private readonly project = inject(ProjectService);
  private readonly verification = inject(VerificationService);
  private readonly watchedOperations = new Set<string>();
  private readonly storage = inject(ProjectStorageService);

  private static readonly path = "/editor/askquestion";
  private _answer = new Subject<string>();
  private _error = new Subject<string>();

  /** Inserted by Angular inject() migration for backwards compatibility */
  constructor(...args: unknown[]);

  public constructor() {}

  /**
   * Send the history to the backend to get a response from the selected LLM.
   * @param messages The messages to include in the context for the answer.
   * @param provider The LLM provider to use.
   * @param model The specific model name.
   */
  public sendHistory(
    messages: AiMessage[],
    provider: LLMProviderType,
    model: string,
  ): void {
    const context: LLMMessage[] = [];

    for (const message of messages) {
      context.push(message.export());
    }

    const request: LLMRequest = {
      model: model,
      provider: provider,
      input: context,
    };

    const last = context.at(-1);
    if (last?.role === "user" && /^\/orchestrator\s+verify$/.test(last.content.trim())) {
      if (!this.editor.activeDiagramUrn || this.editor.activeDiagramUrn !== this.tree.urn) {
        this._answer.next("Open a diagram in the editor before verifying.");
        return;
      }
      this.editor.verifyRequested.next({
        reply: message => this._answer.next(message),
        onStarted: () => {
          const diagram = this.activeDiagram();
          const submitted = diagram && this.snapshot(diagram);
          return verified => {
            if (verified.isProven || !diagram) return;
            const current = this.activeDiagram();
            if (!current || this.snapshot(current) !== submitted) {
              this._answer.next("The diagram changed during verification. Run verify again for repair suggestions.");
              return;
            }
            const root = this.tree.rootStatement;
            const isCurrent = () => {
              const open = this.activeDiagram();
              return this.tree.rootStatement === root && !!open && this.snapshot(open) === submitted;
            };
            this.http.post<RepairPlanStep[]>(environment.apiUrl + "/editor/orchestrator/repair-plan",
              {statement: verified.statement}).subscribe({
              next: plan => {
                if (!isCurrent()) return;
                const targets = bindRepairTargets(plan, root?.childStatementNode);
                if (targets.length) {
                  this._answer.next("Checking repairs for failed steps and their parents. KeY will verify each candidate on a copy.");
                  this.editor.repairRequested.next({targets, isCurrent});
                } else {
                  this._answer.next("KeY returned no failed obligation on a repairable step. See the verification console for details.");
                }
              },
              error: () => this._error.next("Could not retrieve the repair plan. Run verify again."),
            });
          };
        },
      });
      return;
    }
    if (last?.role === "user" && /^\/orchestrator(?:\s|$)/.test(last.content.trim())) {
      request.input = [last];
      request.diagram = this.activeDiagram();
    }

    this.post(request);
  }

  private post(request: LLMRequest): void {
    const snapshot = request.diagram && this.snapshot(request.diagram);
    this.http
      .post<LLMResponse>(
        environment.apiUrl + AiChatNetworkService.path,
        request,
      )
      .pipe(
        catchError((error: HttpErrorResponse): Observable<LLMResponse> => {
          this.consoleService.addErrorResponse(error, "Asking LLM question");
          this._error.next("Model Error");
          return of({ text: "" });
        }),
      )
      .subscribe((response) => {
        if (response.verification && request.diagram && snapshot) {
          this.followVerification(response.verification, request.diagram, snapshot);
        }
        if (response?.text) {
          this._answer.next(response.text);
        }
      });
  }

  private activeDiagram(): LLMRequest["diagram"] {
    const path = this.editor.activeDiagramUrn;
    const local = this.tree.rootFormula;
    if (!path || this.tree.urn !== path || !local?.statement) return undefined;
    this.tree.finalizeStatements();
    const formula = this.mapper.exportFormula(local);
    if (!local.statement.statement) {
      formula.statement = new Statement(local.statement.name, local.statement.preCondition, local.statement.postCondition);
    }
    const projectId = this.project.projectId;
    return {projectId, path, formula, localWorkspace: projectId ? undefined : this.storage.getLocalWorkflowScope()};
  }

  private snapshot(diagram: NonNullable<LLMRequest["diagram"]>): string {
    // Layout and previous verification flags do not change a proof obligation.
    const presentation = new Set(["position", "id", "nodeState", "proofResults", "isProven", "isPreProven", "isPostProven", "isVariantProven"]);
    return JSON.stringify([diagram, this.project.getPredicates()], (key, value) => presentation.has(key) ? undefined : value);
  }

  private followVerification(ref: WorkflowVerificationRef, diagram: NonNullable<LLMRequest["diagram"]>, snapshot: string) {
    if (this.watchedOperations.has(ref.operationId)) return;
    this.watchedOperations.add(ref.operationId);
    const url = environment.apiUrl + "/editor/orchestrator/workflows/" + encodeURIComponent(ref.workflowId) + "/verification";
    timer(0, 1000).pipe(
      takeWhile(() => this.editor.activeDiagramUrn === diagram.path && this.project.projectId === diagram.projectId),
      exhaustMap(() => this.http.get<DiagramProof>(url).pipe(retry({count: 2, delay: 1000}))),
      takeWhile(proof => proof.version === ref.version && proof.operationId === ref.operationId),
      takeWhile(proof => proof.pending, true),
      finalize(() => this.watchedOperations.delete(ref.operationId)),
    ).subscribe({
      next: proof => {
        if (proof.pending || !proof.nodeStates.length) return;
        const current = this.activeDiagram();
        const local = this.tree.rootFormula;
        if (current && local && this.snapshot(current) === snapshot) {
          this.verification.applyNodeStates(local, current.path, proof.nodeStates);
        }
      },
      error: error => this.consoleService.addErrorResponse(error, "Loading diagram verification results"),
    });
  }

  public get answer(): Subject<string> {
    return this._answer;
  }

  public get error(): Subject<string> {
    return this._error;
  }
}
