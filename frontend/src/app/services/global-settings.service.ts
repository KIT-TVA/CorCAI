import { Injectable, signal } from "@angular/core";
import { ResetVariant } from "../types/ResetVariant";

@Injectable({
  providedIn: "root",
})
export class GlobalSettingsService {
  public conditionsAlwaysOpen: boolean = true;
  public showMiniMap: boolean = false;
  private readonly verifying = signal(false);

  get isVerifying(): boolean {
    return this.verifying();
  }

  set isVerifying(value: boolean) {
    this.verifying.set(value);
  }
  public autosave: boolean = false;

  private _resetVariant = signal<ResetVariant>(ResetVariant.ReingoldTilford);
  readonly resetVariant = this._resetVariant.asReadonly();

  setResetVariant(variant: ResetVariant) {
    this._resetVariant.set(variant);
  }
}
