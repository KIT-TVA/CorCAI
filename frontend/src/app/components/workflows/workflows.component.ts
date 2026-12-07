import { DatePipe, TitleCasePipe } from "@angular/common";
import { HttpClient } from "@angular/common/http";
import { Component, DestroyRef, OnInit, inject, signal } from "@angular/core";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { Button } from "@openng/optimus-ui/button";
import { environment } from "../../../environments/environment";
import { ProjectService } from "../../services/project/project.service";

interface WorkflowSummary {
  id: string;
  name?: string;
  formulaId: string;
  phase: string;
  version: number;
  updatedAt: number;
  preCondition: string;
  postCondition: string;
  operationStatus?: string;
  proofStatuses?: string[];
}

@Component({
  selector: "app-workflows",
  standalone: true,
  imports: [Button, DatePipe, TitleCasePipe],
  templateUrl: "./workflows.component.html",
})
export class WorkflowsComponent implements OnInit {
  private readonly http = inject(HttpClient);
  private readonly project = inject(ProjectService);
  private readonly destroyRef = inject(DestroyRef);
  readonly workflows = signal<WorkflowSummary[]>([]);
  readonly loading = signal(false);
  readonly failed = signal(false);

  ngOnInit(): void {
    this.refresh();
  }

  refresh(): void {
    if (this.loading()) return;
    this.loading.set(true);
    this.failed.set(false);
    const projectId = this.project.projectId;
    this.http.get<WorkflowSummary[]>(environment.apiUrl + "/editor/orchestrator/workflows", {
      params: projectId ? { projectId } : {},
    }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: workflows => {
        this.workflows.set(workflows);
        this.loading.set(false);
      },
      error: () => {
        this.failed.set(true);
        this.loading.set(false);
      },
    });
  }
}
