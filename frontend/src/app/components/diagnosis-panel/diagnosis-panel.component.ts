import { Component, OnDestroy, OnInit, inject, signal } from "@angular/core";
import { HttpErrorResponse } from "@angular/common/http";
import { Subscription } from "rxjs";
import {
  DialogService,
  DynamicDialogConfig,
  DynamicDialogRef,
} from "@openng/optimus-ui/dynamicdialog";
import { Button } from "@openng/optimus-ui/button";
import { Tag } from "@openng/optimus-ui/tag";
import { Message } from "@openng/optimus-ui/message";
import { ProgressSpinner } from "@openng/optimus-ui/progressspinner";
import { DiagnosisService } from "../../services/agents/diagnosis.service";
import { RepairService } from "../../services/agents/repair.service";
import { agentErrorMessage } from "../../services/agents/agent-error";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import {
  CATEGORY_LABELS,
  describeCulprit,
  Diagnosis,
} from "../../types/diagnosis";
import { describeObligation, formatOpenGoal } from "../../types/proof-result";
import { RepairPanelComponent } from "../repair-panel/repair-panel.component";
import {
  describeSpecificationChange,
  SpecificationChange,
  specificationChangeTitle,
} from "../../types/specification-change";

type Phase = "loading" | "result" | "error";

/** A failed check as reported by KeY (shown in KeY style, separate from the AI diagnosis, N30). */
interface KeyFact {
  check: string;
  unproven: string[];
}

/**
 * Shows the Diagnoser's explanation of why a step failed (F011, F013-like explanation of a failure).
 * It changes nothing; the user can continue with "Suggest a repair" (Diagnose → Repair).
 */
@Component({
  selector: "app-diagnosis-panel",
  imports: [Button, Tag, Message, ProgressSpinner],
  templateUrl: "./diagnosis-panel.component.html",
  styleUrl: "../repair-panel/repair-panel.component.css",
})
export class DiagnosisPanelComponent implements OnInit, OnDestroy {
  private readonly diagnosisService = inject(DiagnosisService);
  private readonly repairService = inject(RepairService);
  private readonly dialogService = inject(DialogService);
  private readonly ref = inject(DynamicDialogRef);
  private readonly node: AbstractStatementNode = inject(DynamicDialogConfig).data.node;

  protected readonly phase = signal<Phase>("loading");
  protected readonly diagnosis = signal<Diagnosis | null>(null);
  protected readonly message = signal<string | null>(null);
  protected readonly aiGenerated = signal(true);
  protected readonly errorText = signal("");
  protected readonly elapsedSeconds = signal(0);
  protected readonly modelLabel = this.repairService.modelLabel;
  protected readonly keyFacts: KeyFact[] = this.collectKeyFacts();
  /** Set when the step fails only because its pre/postcondition changed since it was last proven. */
  protected readonly specChange = this.repairService.specificationChange(this.node);

  private request?: Subscription;
  private timer?: ReturnType<typeof setInterval>;

  ngOnInit(): void {
    this.askDiagnoser();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
    this.stopTimer();
  }

  protected askDiagnoser(): void {
    this.phase.set("loading");
    this.startTimer();
    this.request = this.diagnosisService.requestDiagnosis(this.node).subscribe({
      next: (response) => {
        this.stopTimer();
        this.diagnosis.set(response.diagnosis);
        this.message.set(response.message);
        this.aiGenerated.set(response.aiGenerated);
        this.phase.set("result");
      },
      error: (error: HttpErrorResponse) => {
        this.stopTimer();
        this.errorText.set(agentErrorMessage(error, "Diagnoser"));
        this.phase.set("error");
      },
    });
  }

  /** Stops waiting for the answer (F019). */
  protected cancel(): void {
    this.request?.unsubscribe();
    this.stopTimer();
    this.ref.close();
  }

  protected close(): void {
    this.ref.close();
  }

  /**
   * A code repair makes sense only for real or unclear errors in the step itself,
   * not when the pre/postcondition is the problem (a code change cannot fix that).
   */
  protected canSuggestRepair(diagnosis: Diagnosis): boolean {
    return (
      this.repairService.canRepair(this.node) &&
      !this.specChange &&
      !this.blamesSpecification(diagnosis) &&
      (diagnosis.category === "ERROR_IN_STEP" || diagnosis.category === "UNCLEAR")
    );
  }

  /** The AI names the pre- or postcondition as the culprit. */
  protected blamesSpecification(diagnosis: Diagnosis): boolean {
    return diagnosis.culprit === "PRECONDITION" || diagnosis.culprit === "POSTCONDITION";
  }

  protected specChangeTitle(change: SpecificationChange): string {
    return specificationChangeTitle(change);
  }

  protected specChangeText(change: SpecificationChange): string {
    return describeSpecificationChange(change);
  }

  /** Diagnose → Repair: opens the Repairer with this diagnosis as extra input. */
  protected suggestRepair(diagnosis: Diagnosis): void {
    this.ref.close();
    this.dialogService.open(RepairPanelComponent, {
      header: `Repair suggestions for "${this.node.statement.name}"`,
      modal: false,
      closable: true,
      draggable: true,
      width: "44rem",
      data: { node: this.node, diagnosis },
    });
  }

  protected categoryBadge(diagnosis: Diagnosis) {
    return CATEGORY_LABELS[diagnosis.category];
  }

  protected culpritLabel(diagnosis: Diagnosis): string {
    return describeCulprit(diagnosis.culprit, diagnosis.culpritIndex);
  }

  private collectKeyFacts(): KeyFact[] {
    return (this.node.statement.proofResults ?? [])
      .filter((result) => result.status !== "PROVEN")
      .map((result) => ({
        check:
          result.status === "ERROR"
            ? `KeY could not check that ${describeObligation(result.obligation)}.`
            : `KeY could not prove that ${describeObligation(result.obligation)}.`,
        unproven: result.openGoals.map(formatOpenGoal),
      }));
  }

  private startTimer(): void {
    this.stopTimer();
    this.elapsedSeconds.set(0);
    this.timer = setInterval(() => this.elapsedSeconds.update((s) => s + 1), 1000);
  }

  private stopTimer(): void {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = undefined;
    }
  }
}
