import { HttpClient } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { Observable } from "rxjs";
import { environment } from "../../../environments/environment";
import { DiagnosisResponse } from "../../types/diagnosis";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import { RepairService } from "./repair.service";

/** Step types the Diagnoser accepts (ROOT is only a wrapper of the real top step). */
const DIAGNOSABLE_TYPES = ["STATEMENT", "COMPOSITION", "SELECTION", "REPETITION", "SKIP"];

/**
 * Connects a failed refinement step with the Diagnoser agent (F011).
 * A diagnosis only explains; it never changes the diagram.
 */
@Injectable({
  providedIn: "root",
})
export class DiagnosisService {
  private readonly http = inject(HttpClient);
  private readonly repairService = inject(RepairService);

  private static readonly diagnosePath = "/agents/diagnose";

  public canDiagnose(node: AbstractStatementNode): boolean {
    return (
      node.statement.nodeState === "failed" &&
      DIAGNOSABLE_TYPES.includes(node.statement.type)
    );
  }

  public requestDiagnosis(node: AbstractStatementNode): Observable<DiagnosisResponse> {
    return this.http.post<DiagnosisResponse>(
      environment.apiUrl + DiagnosisService.diagnosePath,
      this.repairService.buildRequest(node),
    );
  }
}
