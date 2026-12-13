import {
  HttpClient,
  HttpErrorResponse,
  HttpParams,
} from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { ICBCFormula, LocalCBCFormula } from "../../../types/CBCFormula";
import { environment } from "../../../../environments/environment";
import { catchError, first, finalize, map, Observable, of, switchMap, tap } from "rxjs";
import { VerificationService } from "../verification/verification.service";
import { ConsoleLogGroup } from "../../console/log";
import { ConsoleService } from "../../console/console.service";
import { ProjectService } from "../../project/project.service";
import { CbcFormulaMapperService } from "../../project/mapper/cbc-formula-mapper.service";
import { WebSocketService } from "./websocket";
import { ApiDiagramFile } from "../../project/types/api-elements";
import { AbstractStatementNode } from "../../../types/statements/nodes/abstract-statement-node";
import { TreeService } from "../tree.service";

/**
 * The Service to send the editor contents over the network to the backend for verification or code generation.
 * @see AppComponent
 * @see EditorComponent
 */
@Injectable({
  providedIn: "root",
})
export class NetworkJobService {
  private readonly http = inject(HttpClient);
  private readonly mapper = inject(CbcFormulaMapperService);
  private readonly verificationService = inject(VerificationService);
  private readonly consoleService = inject(ConsoleService);
  private readonly projectService = inject(ProjectService);
  private readonly treeService = inject(TreeService);

  private static readonly verifyPath = "/editor/verify";
  private static readonly verifyWebSocketPath = "/ws/verify/";
  private static readonly verifyResultPath = "/editor/jobs/";
  private static readonly generatePath = "/editor/javaGen";

  /** Inserted by Angular inject() migration for backwards compatibility */
  constructor(...args: unknown[]);

  constructor() {}

  private verificationResult(
    uuid: string,
    apply: (group: ConsoleLogGroup, formula: LocalCBCFormula) => Promise<void>,
    onVerified?: (result: ICBCFormula) => void,
  ) {
    const group = this.verificationService.beginVerificationLog();
    const ws = new WebSocketService(environment.apiUrl + NetworkJobService.verifyWebSocketPath + uuid);
    return ws.messages$.pipe(
      tap(message => this.verificationService.verifyInfo(group, message)),
      first(message => message === "verification complete"),
      finalize(() => ws.disconnect()),
      switchMap(() => this.http.get<ICBCFormula>(environment.apiUrl + NetworkJobService.verifyResultPath + uuid)),
      tap(result => this.verificationService.reportProofResults(group, result)),
      switchMap(async result => {
        await apply(group, this.mapper.importFormula(result));
        onVerified?.(result);
      }),
      catchError(error => {
        this.consoleService.setGroupStatus(group, "FAIL");
        throw error;
      }),
    );
  }

  /**
   * Verify the given arguments via the backend with key
   * @param root The root refinement to verify
   * @param projectId The id of the project, is used to give backend more context in form of the helper.key in the project
   * @param urn urn of the file being verified, used to update the file in the project with the verification result
   */
  public verify(
    root: LocalCBCFormula | undefined,
    projectId: string | undefined,
    urn: string,
    onVerified?: (result: ICBCFormula) => void,
  ) {
    let params = new HttpParams();

    if (projectId) {
      params = params.set("projectId", projectId);
    }

    this.http
      .post<string>(
        environment.apiUrl + NetworkJobService.verifyPath,
        root
          ? new ApiDiagramFile("", this.mapper.exportFormula(root), "file")
              .content
          : undefined,
        {
          params: params,
        },
      )
      .pipe(
        switchMap(uuid => this.verificationResult(uuid, (group, formula) =>
          this.verificationService.next(group, formula, urn), onVerified)),
        tap(() => this.projectService.downloadWorkspace()),
        finalize(() => {
          this.consoleService.finishLoading();
          this.verificationService.abort(urn);
        }),
      )
      .subscribe({
        error: error => {
          if (error instanceof HttpErrorResponse) {
            this.consoleService.addErrorResponse(error, "Diagram verification failed");
          } else {
            this.consoleService.addStringError("Could not complete the verification job.", "Diagram verification");
          }
        },
      });
  }

  /**
   * Verify a single statement and its subtree via the backend
   * @param formula The temporary formula containing the statement to verify
   * @param statementNode The statement node being verified
   * @param projectId The id of the project
   * @param urn urn of the file being verified
   * @param onComplete Callback to execute when verification completes (success or error)
   */
  public verifyStatement(
    formula: LocalCBCFormula,
    statementNode: AbstractStatementNode,
    projectId: string | undefined,
    urn: string,
    onComplete: () => void,
  ) {
    let params = new HttpParams();

    if (projectId) {
      params = params.set("projectId", projectId);
    }

    this.http
      .post<string>(
        environment.apiUrl + NetworkJobService.verifyPath,
        formula
          ? new ApiDiagramFile("", this.mapper.exportFormula(formula), "file")
              .content
          : undefined,
        {
          params: params,
        },
      )
      .pipe(
        switchMap(uuid => this.verificationResult(uuid, (group, verified) =>
          this.verificationService.nextStatement(group, verified, statementNode))),
        finalize(onComplete),
      )
      .subscribe({
        error: error => {
          statementNode.statement.isProven = false;
          statementNode.statement.nodeState = "failed";
          statementNode.statement.proofResults = [];
          this.treeService.refreshNodes();
          this.consoleService.finishLoading();
          const action = `Verification failed for statement "${statementNode.statement.name}"`;
          if (error instanceof HttpErrorResponse) {
            this.consoleService.addErrorResponse(error, action);
          } else {
            this.consoleService.addStringError("Could not complete the verification job.", action);
          }
        },
      });
  }

  /**
   * Use the backend to generate code based on the refinements
   * @param root The root refinement used to generate the code
   * @param projectId The id of the project, is used to give backend more context in form of the helper.key in the project
   */
  public generateCode(
    root: LocalCBCFormula | undefined,
    projectId?: string | undefined,
  ) {
    let params = new HttpParams();

    if (projectId) {
      params = params.set("projectId", projectId);
    }

    this.http
      .post(
        environment.apiUrl + NetworkJobService.generatePath,
        root ? this.mapper.exportFormula(root) : undefined,
        {
          params: params,
          responseType: "text" as const,
        },
      )
      .pipe(map((string) => string))
      .pipe(
        catchError((error: HttpErrorResponse): Observable<string> => {
          this.consoleService.addErrorResponse(
            error,
            "Java code generation failed",
          );
          return of();
        }),
      )
      .subscribe((code) => {
        const blob = new Blob([code], { type: "text/plain" });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = root?.name + ".java";
        a.click();
        window.URL.revokeObjectURL(url);
      });
  }
}
