import { Component, EventEmitter, Input, Output } from "@angular/core";
import { StrategistEntry, StrategyOutlineNode } from "../../../../services/ai-chat/agents/strategist/strategist.types";

interface OutlineRow {
  node: StrategyOutlineNode;
  depth: number;
  relation: string;
  key: string;
  hasNextSibling: boolean;
  ancestorHasNextSibling: boolean[];
}

@Component({
  selector: "app-strategy-proposal-card",
  standalone: true,
  templateUrl: "./strategy-proposal-card.component.html",
  styleUrl: "./strategy-proposal-card.component.css",
})
export class StrategyProposalCardComponent {
  @Input({ required: true }) entry!: StrategistEntry;
  @Output() accept = new EventEmitter<void>();
  @Output() redirect = new EventEmitter<string>();

  public isRedirecting = false;
  public feedback = "";
  public isProposalFullscreen = false;
  public isOutlineFullscreen = false;

  public ruleExplanation(type: StrategyOutlineNode["type"]): string {
    switch (type) {
      case "COMPOSITION": return "Executes the first statement, then the second.";
      case "SELECTION": return "Chooses and executes one branch according to its condition.";
      case "REPETITION": return "Repeats its body while the loop condition holds.";
      case "STATEMENT": return "Refines this part of the program with a statement.";
      case "SKIP": return "Leaves the program state unchanged.";
    }
  }

  public onFeedbackInput(event: Event): void {
    this.feedback = (event.target as HTMLTextAreaElement).value;
  }

  public submitRedirect(): void {
    const feedback = this.feedback.trim();
    if (!feedback) return;
    this.redirect.emit(feedback);
    this.isRedirecting = false;
    this.feedback = "";
  }

  public cancelRedirect(): void {
    this.isRedirecting = false;
    this.feedback = "";
  }

  public outlineRows(root: StrategyOutlineNode): OutlineRow[] {
    const rows: OutlineRow[] = [];
    const visit = (
      node: StrategyOutlineNode,
      depth: number,
      relation: string,
      key: string,
      hasNextSibling: boolean,
      ancestorHasNextSibling: boolean[],
    ) => {
      rows.push({ node, depth, relation, key, hasNextSibling, ancestorHasNextSibling });
      const visitChildren = (children: StrategyOutlineNode[], labels: string[], childPath: string) => {
        children.forEach((child, index) => visit(
          child,
          depth + 1,
          labels[index],
          `${key}.${childPath}${index + 1}`,
          index < children.length - 1,
          [...ancestorHasNextSibling, hasNextSibling],
        ));
      };
      switch (node.type) {
        case "COMPOSITION":
          visitChildren([node.firstStatement, node.secondStatement], ["first", "second"], "child");
          break;
        case "SELECTION":
          visitChildren(node.commands, node.commands.map((_, index) => `branch ${index + 1}`), "branch");
          break;
        case "REPETITION":
          visit(node.loopStatement, depth + 1, "loop body", `${key}.loop`, false, [...ancestorHasNextSibling, hasNextSibling]);
          break;
        case "STATEMENT":
        case "SKIP":
          break;
      }
    };
    visit(root, 0, "root", "root", false, []);
    return rows;
  }

  public outlineGuide(row: OutlineRow): string {
    if (row.depth === 0) return "";
    const continuation = row.ancestorHasNextSibling.map((hasNext) => hasNext ? "│  " : "   ").join("");
    return `${continuation}${row.hasNextSibling ? "├─ " : "└─ "}`;
  }

}
