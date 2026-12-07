import { Injectable, inject } from "@angular/core";
import { LocalCBCFormula } from "../../../types/CBCFormula";
import { ProjectService } from "../../project/project.service";
import { TreeService } from "../tree.service";
import { IRootStatement } from "../../../types/statements/root-statement";
import { ConsoleService } from "../../console/console.service";
import { IAbstractStatement } from "../../../types/statements/abstract-statement";
import { AbstractStatementNode } from "../../../types/statements/nodes/abstract-statement-node";
import { GlobalSettingsService } from "../../global-settings.service";
import { ConsoleInfoLine, ConsoleLogGroup } from "../../console/log";

import {
  collectProofResults,
  describeObligation,
  formatOpenGoal,
} from "../../../types/proof-result";

/**
 * Service to distribute the verification result from the http response to the tree service.
 * @see TreeService
 */
@Injectable({
  providedIn: "root",
})
export class VerificationService {
  private projectService = inject(ProjectService);
  private treeService = inject(TreeService);
  private consoleService = inject(ConsoleService);
  private globalSettingsService = inject(GlobalSettingsService);

  /** Inserted by Angular inject() migration for backwards compatibility */
  constructor(...args: unknown[]);

  constructor() {}

  public beginVerificationLog() {
    const group = this.consoleService.addGroup();
    this.consoleService.setGroupStatus(group, "RUNNING");
    return group;
  }

  public verifyInfo(group: ConsoleLogGroup, msg: string) {
    switch (msg) {
      case "verification started":
        this.consoleService.addLineToGroup(group, new ConsoleInfoLine("Verification started."));
        this.consoleService.beginLoading("verifying");
        break;
      case "verification initialized":
        this.consoleService.addLineToGroup(group, new ConsoleInfoLine("Verification initialized."));
        break;
      case "verification complete":
      default:
        this.consoleService.addLineToGroup(group, new ConsoleInfoLine(msg));
        break;
    }
  }

  /**
   * Adds a console line for every check KeY could not prove, so the user sees why verification failed.
   * @param group The console group of the current verification
   * @param rawFormula The verification result exactly as sent by the backend (before mapping)
   */
  public reportProofResults(group: ConsoleLogGroup, rawFormula: unknown) {
    for (const { statementName, result } of collectProofResults(rawFormula)) {
      const check = describeObligation(result.obligation);
      if (result.status === "FAILED") {
        this.consoleService.addLineToGroup(group,
          new ConsoleInfoLine(
            `"${statementName}": KeY could not prove that ${check}.`,
            "pi pi-times-circle",
          ),
        );
        for (const openGoal of result.openGoals) {
          this.consoleService.addLineToGroup(group,
            new ConsoleInfoLine(formatOpenGoal(openGoal), "pi pi-info-circle"),
          );
        }
        const hidden = result.totalOpenGoals - result.openGoals.length;
        if (hidden > 0) {
          this.consoleService.addLineToGroup(group,
            new ConsoleInfoLine(
              `... and ${hidden} more unproven case(s).`,
              "pi pi-info-circle",
            ),
          );
        }
      } else if (result.status === "ERROR") {
        this.consoleService.addLineToGroup(group,
          new ConsoleInfoLine(
            `"${statementName}": KeY could not check that ${check}. ${result.errorMessage ?? ""}`.trim(),
            "pi pi-exclamation-triangle",
          ),
        );
      }
    }
  }

  public async next(
    group: ConsoleLogGroup,
    formula: LocalCBCFormula,
    urn: string,
  ) {
    this.consoleService.finishLoading();
    if (formula.statement) {
      const current = await this.projectService.getFileContent(urn) as LocalCBCFormula;
      const verified = this.treeService.getStatementsFromFormula(formula).slice(1);
      this.applyNodeStates(current, urn, verified.map(node => node.isProven ? "verified" : "failed"), verified);
    }
    this.globalSettingsService.isVerifying = false;
    if (formula.isProven) {
      this.consoleService.addLineToGroup(
        group,
        new ConsoleInfoLine(
          `Verification successful: The formula "${formula.name}" is verified.`,
          "pi pi-check-circle",
        ),
      );
      this.consoleService.setGroupStatus(group, "SUCCESS");
    } else {
      this.consoleService.addLineToGroup(
        group,
        new ConsoleInfoLine(
          `Verification failed: The formula "${formula.name}" could not be (completely) verified.`,
          "pi pi-times-circle",
        ),
      );
      this.consoleService.setGroupStatus(group, "FAIL");
    }
  }

  /** Apply proof states in statement-tree preorder. The editor adds a visual root above the first statement. */
  public applyNodeStates(formula: LocalCBCFormula, urn: string, states: IAbstractStatement["nodeState"][], verified?: IAbstractStatement[]) {
    const [root, ...statements] = this.treeService.getStatementsFromFormula(formula);
    if (!root || !states.length || statements.length !== states.length) return;
    statements.forEach((node, index) => {
      node.proofResults = verified?.[index]?.proofResults ?? [];
      node.nodeState = states[index];
      node.isProven = states[index] === "verified";
    });
    root.nodeState = states[0];
    root.isProven = formula.isProven = states[0] === "verified";
    this.treeService.refreshNodes();
    this.projectService.syncLocalFileContent(urn, formula);
  }

  /**
   * Handle verification result for a single statement and its subtree
   * @param formula The formula returned from backend verification
   * @param statementNode The statement node that was verified
   * @param urn urn of the file being verified
   */
  public async nextStatement(
    group: ConsoleLogGroup,
    formula: LocalCBCFormula,
    statementNode: AbstractStatementNode,
  ) {
    this.consoleService.finishLoading();

    if (!formula.statement) {
      this.consoleService.addLineToGroup(
        group,
        new ConsoleInfoLine(
          `Verification failed: No statement in response for "${statementNode.statement.name}".`,
          "pi pi-times-circle",
        ),
      );
      this.consoleService.setGroupStatus(group, "FAIL");
      return;
    }

      const tempFormula = this.treeService.createTempFormulaFromNode(statementNode);
      const currentStatements =
          this.treeService.getStatementsFromFormula(tempFormula);
      const newStatements = this.treeService.getStatementsFromFormula(formula);

      currentStatements.forEach((stmt, i) => {
          const proven = newStatements[i]?.isProven ?? false;
          stmt.proofResults = newStatements[i]?.proofResults ?? [];
          stmt.isProven = proven;
          stmt.nodeState = proven ? "verified" : "failed";
      });

      if (
          formula.statement.type === "ROOT" &&
          (formula.statement as IRootStatement).statement?.isProven
      ) {
          currentStatements[0].isProven = true;
          currentStatements[0].nodeState = "verified";
          console.log("verify root")
      }

      this.treeService.refreshNodes();

    // Show success/failure message
    if (formula.isProven) {
      this.consoleService.addLineToGroup(
        group,
        new ConsoleInfoLine(
          `Verification successful: The statement "${statementNode.statement.name}" and its subtree are verified.`,
          "pi pi-check-circle",
        ),
      );
      this.consoleService.setGroupStatus(group, "SUCCESS");
    } else {
      this.consoleService.addLineToGroup(
        group,
        new ConsoleInfoLine(
          `Verification failed: The statement "${statementNode.statement.name}" or its subtree could not be (completely) verified.`,
          "pi pi-times-circle",
        ),
      );
      this.consoleService.setGroupStatus(group, "FAIL");
    }
  }

  abort(urn: string) {
    this.globalSettingsService.isVerifying = false;
  }
}
