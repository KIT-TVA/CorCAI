import { Component, OnDestroy, OnInit, inject, signal } from "@angular/core";
import { HttpErrorResponse } from "@angular/common/http";
import { FormsModule } from "@angular/forms";
import { Subscription } from "rxjs";
import {
  DialogService,
  DynamicDialogConfig,
  DynamicDialogRef,
} from "@openng/optimus-ui/dynamicdialog";
import { Button } from "@openng/optimus-ui/button";
import { Tag } from "@openng/optimus-ui/tag";
import { Message } from "@openng/optimus-ui/message";
import { Textarea } from "@openng/optimus-ui/textarea";
import { ProgressSpinner } from "@openng/optimus-ui/progressspinner";
import { EditorService } from "../../services/editor/editor.service";
import { RepairService } from "../../services/agents/repair.service";
import { AbstractStatementNode } from "../../types/statements/nodes/abstract-statement-node";
import {
  describeField,
  PreCheckStatus,
  RejectedProposal,
  RepairProposal,
} from "../../types/repair";
import { formatOpenGoal, RepairSearch } from "../../types/proof-result";

type Phase = "loading" | "proposals" | "error" | "verifying" | "done";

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
  private readonly editor = inject(EditorService);
  private readonly data = inject(DynamicDialogConfig).data;
  protected readonly search: RepairSearch | undefined = this.data.search;
  private node: AbstractStatementNode = this.data.node;
  protected readonly progress = signal("");

  protected readonly phase = signal<Phase>("loading");
  protected readonly proposals = signal<ProposalView[]>([]);
  protected readonly rejected = signal<RejectedProposal[]>([]);
  protected readonly notice = signal<string | null>(null);
  protected readonly errorText = signal<string>("");
  protected readonly elapsedSeconds = signal(0);
  protected readonly modelLabel = this.repairService.modelLabel;

  private request?: Subscription;
  private timer?: ReturnType<typeof setInterval>;

  ngOnInit(): void {
    this.askRepairer();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
    this.stopTimer();
  }

  protected askRepairer(): void {
    this.phase.set("loading");
    this.notice.set(null);
    this.startTimer();
    if (this.search) {
      this.proposals.set([]);
      this.request = this.repairService.findVerifiedRepair(this.search, message => this.progress.set(message)).subscribe({
        next: ({target, proposal}) => {
          this.node = target.node;
          this.proposals.set([{proposal, editing: false, editedValue: proposal.newValue}]);
          this.notice.set(`KeY verified the whole diagram with this change to "${this.node.statement.name}".`);
        },
        complete: () => {
          this.stopTimer();
          if (!this.proposals().length) this.notice.set("None of the proposed single changes proved the whole diagram.");
          this.phase.set("proposals");
        },
        error: error => {
          this.stopTimer();
          this.errorText.set(error instanceof HttpErrorResponse ? errorMessage(error) : error.message);
          this.phase.set("error");
        },
      });
      return;
    }
    this.request = this.repairService.requestRepair(this.node).subscribe({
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
        this.phase.set("proposals");
      },
      error: (error: HttpErrorResponse) => {
        this.stopTimer();
        this.errorText.set(errorMessage(error));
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
    if (this.search && !this.search.isCurrent()) {
      this.notice.set("The diagram changed. Run verification again before applying a repair.");
      return;
    }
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
    if (this.search) {
      this.editor.verifyRequested.next({reply: message => this.notice.set(message), onStarted: () => () => this.phase.set("done")});
      this.proposals.set([]);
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

/** Short, user-facing error text; never raw provider errors (N12). */
function errorMessage(error: HttpErrorResponse): string {
  if (error.status === 429) {
    return "Too many AI requests. Please wait a minute and try again.";
  }
  if (error.status === 0) {
    return "The WebCorC server cannot be reached. Your diagram is unchanged.";
  }
  const message = error.error?.message;
  return typeof message === "string" && message
    ? message
    : "The Repairer is currently unavailable. Your diagram is unchanged.";
}

export function openRepairPanel(dialog: DialogService, node: AbstractStatementNode, search?: RepairSearch) {
  return dialog.open(RepairPanelComponent, {
    header: search ? "Verified repair search" : `Repair suggestions for "${node.statement.name}"`,
    modal: false,
    closable: true,
    draggable: true,
    width: "44rem",
    data: {node, search},
  });
}
