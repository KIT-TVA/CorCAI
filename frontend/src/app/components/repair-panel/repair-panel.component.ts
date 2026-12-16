import { Component, OnDestroy, OnInit, inject, signal } from "@angular/core";
import { HttpErrorResponse } from "@angular/common/http";
import { FormsModule } from "@angular/forms";
import { Subscription } from "rxjs";
import {
  DynamicDialogConfig,
  DynamicDialogRef,
} from "@openng/optimus-ui/dynamicdialog";
import { Button } from "@openng/optimus-ui/button";
import { Tag } from "@openng/optimus-ui/tag";
import { Message } from "@openng/optimus-ui/message";
import { Textarea } from "@openng/optimus-ui/textarea";
import { ProgressSpinner } from "@openng/optimus-ui/progressspinner";
import { RepairService } from "../../services/agents/repair.service";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import {
  describeField,
  PreCheckStatus,
  RejectedProposal,
  RepairProposal,
} from "../../types/repair";
import { formatOpenGoal } from "../../types/proof-result";
import { Diagnosis, diagnosisAsText } from "../../types/diagnosis";
import { agentErrorMessage } from "../../services/agents/agent-error";
import {
  describeSpecificationChange,
  SpecificationChange,
  specificationChangeTitle,
} from "../../types/specification-change";

type Phase = "specChange" | "loading" | "proposals" | "error" | "verifying" | "done";

/** Shown proposal with its edit state. */
interface ProposalView {
  proposal: RepairProposal;
  editing: boolean;
  editedValue: string;
}

/** Badge text and colour for KeY's pre-check (KeY style, kept separate from AI content, N30). */
const KEY_BADGES: Record<
  PreCheckStatus,
  { label: string; severity: "success" | "danger" | "warn" | "secondary"; icon: string }
> = {
  PROVEN: { label: "KeY: proven", severity: "success", icon: "pi pi-verified" },
  FAILED: { label: "KeY: still fails", severity: "danger", icon: "pi pi-times" },
  NOT_CHECKED: { label: "KeY: not checked yet", severity: "secondary", icon: "pi pi-question-circle" },
  ERROR: { label: "KeY: could not check", severity: "warn", icon: "pi pi-exclamation-triangle" },
};

/**
 * Shows the Repairer's proposals for one failed step and lets the user accept, edit or reject them
 * (F02, F012, F022, F023). Nothing changes in the diagram unless the user clicks "Accept".
 */
@Component({
  selector: "app-repair-panel",
  imports: [FormsModule, Button, Tag, Message, Textarea, ProgressSpinner],
  templateUrl: "./repair-panel.component.html",
  styleUrl: "./repair-panel.component.css",
})
export class RepairPanelComponent implements OnInit, OnDestroy {
  private readonly repairService = inject(RepairService);
  private readonly ref = inject(DynamicDialogRef);
  private readonly data = inject(DynamicDialogConfig).data as {
    node: AbstractStatementNode;
    diagnosis?: Diagnosis;
  };
  private readonly node: AbstractStatementNode = this.data.node;
  /** Diagnosis this repair is based on (Diagnose → Repair), if any. */
  protected readonly diagnosis: Diagnosis | undefined = this.data.diagnosis;

  protected readonly phase = signal<Phase>("loading");
  protected readonly proposals = signal<ProposalView[]>([]);
  protected readonly rejected = signal<RejectedProposal[]>([]);
  protected readonly notice = signal<string | null>(null);
  protected readonly errorText = signal<string>("");
  protected readonly elapsedSeconds = signal(0);
  protected readonly modelLabel = this.repairService.modelLabel;
  /** Set when the step fails only because its pre/postcondition changed since it was last proven. */
  protected readonly specChange = this.repairService.specificationChange(this.node);
  /** The AI's note that the pre/postcondition, not the step, is the problem. */
  protected readonly specificationProblem = signal<string | null>(null);

  private request?: Subscription;
  private timer?: ReturnType<typeof setInterval>;

  ngOnInit(): void {
    if (this.specChange) {
      // A code repair cannot fix a changed pre/postcondition: tell the user clearly instead of asking the AI.
      this.phase.set("specChange");
      return;
    }
    this.askRepairer();
  }

  protected specChangeTitle(change: SpecificationChange): string {
    return specificationChangeTitle(change);
  }

  protected specChangeText(change: SpecificationChange): string {
    return describeSpecificationChange(change);
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
    this.stopTimer();
  }

  protected askRepairer(): void {
    this.phase.set("loading");
    this.notice.set(null);
    this.startTimer();
    const diagnosisText = this.diagnosis ? diagnosisAsText(this.diagnosis) : undefined;
    this.request = this.repairService.requestRepair(this.node, diagnosisText).subscribe({
      next: (response) => {
        this.stopTimer();
        this.proposals.set(
          response.proposals.map((proposal) => ({
            proposal,
            editing: false,
            editedValue: proposal.newValue,
          })),
        );
        this.rejected.set(response.rejected);
        this.notice.set(response.message);
        this.specificationProblem.set(response.specificationProblem);
        this.phase.set("proposals");
      },
      error: (error: HttpErrorResponse) => {
        this.stopTimer();
        this.errorText.set(agentErrorMessage(error, "Repairer"));
        this.phase.set("error");
      },
    });
  }

  /** Stops waiting for the answer (F019). The diagram stays unchanged. */
  protected cancel(): void {
    this.request?.unsubscribe();
    this.stopTimer();
    this.ref.close();
  }

  protected close(): void {
    this.ref.close();
  }

  protected accept(view: ProposalView): void {
    const value = view.editing ? view.editedValue.trim() : view.proposal.newValue;
    if (!value) {
      return;
    }
    const result = this.repairService.applyProposal(this.node, view.proposal, value);
    if (result === "changed-meanwhile") {
      this.notice.set(
        "This field was changed after the proposal was made, so it was not applied. Ask again for fresh proposals.",
      );
      return;
    }
    if (result === "unknown-field") {
      this.notice.set("This proposal does not fit the step any more and was not applied.");
      return;
    }
    this.phase.set("verifying");
    this.repairService.verify(this.node, () => this.phase.set("done"));
  }

  protected toggleEdit(view: ProposalView): void {
    view.editing = !view.editing;
    view.editedValue = view.proposal.newValue;
    this.proposals.update((all) => [...all]);
  }

  protected reject(view: ProposalView): void {
    this.proposals.update((all) => all.filter((v) => v !== view));
  }

  protected fieldLabel(proposal: RepairProposal): string {
    return describeField(proposal.field, proposal.index);
  }

  protected keyBadge(proposal: RepairProposal) {
    return KEY_BADGES[proposal.keyPreCheck?.status ?? "NOT_CHECKED"];
  }

  /** Readable unproven cases of a proposal that KeY rejected. */
  protected unprovenCases(proposal: RepairProposal): string[] {
    return (proposal.keyPreCheck?.results ?? [])
      .flatMap((r) => r.openGoals)
      .map(formatOpenGoal);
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
