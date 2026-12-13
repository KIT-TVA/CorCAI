import { Injectable } from '@angular/core';
import type { RepairSearch } from "../../types/proof-result";
import { ICBCFormula } from "../../types/CBCFormula";
import { Subject } from 'rxjs';

export interface EditorVerifyRequest {
  reply: (message: string) => void;
  onStarted: () => (result: ICBCFormula) => void;
}

/**
 * Service for sharing editor state and interacting with the editor from other components or services.
 */
@Injectable({
  providedIn: 'root'
})
export class EditorService {

  private _reload = new Subject<void>()

  public activeDiagramUrn?: string;
  readonly repairRequested = new Subject<RepairSearch>();
  readonly verifyRequested = new Subject<EditorVerifyRequest>();

  private _currentFileName : string = ""

  
  public get reload() {
    return this._reload
  }

  public set currentFileName(currentFileName : string) {
    this._currentFileName= currentFileName
  }

  public get currentFileName() : string {
    return this._currentFileName
  }
}
