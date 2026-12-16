import { IAbstractStatement } from "./statements/abstract-statement";
import { IStatement } from "./statements/simple-statement";
import { ICompositionStatement } from "./statements/composition-statement";
import { ISelectionStatement } from "./statements/selection-statement";
import { IRepetitionStatement } from "./statements/repetition-statement";

/**
 * A step's conditions and own parts at the moment KeY last proved it.
 * Used to tell the user clearly when a step fails only because its pre- or postcondition was changed afterwards.
 */
export interface StepSnapshot {
  pre: string;
  post: string;
  /** The step's own parts (code, guards, loop parts, intermediate condition) as one comparable text. */
  body: string;
}

/** A change of the pre- and/or postcondition while the step's own parts stayed the same. */
export interface SpecificationChange {
  preChanged: boolean;
  postChanged: boolean;
  oldPre: string;
  newPre: string;
  oldPost: string;
  newPost: string;
}

/** Takes a snapshot of a (finalized) statement. */
export function snapshotOf(statement: IAbstractStatement): StepSnapshot {
  return {
    pre: statement.preCondition?.condition ?? "",
    post: statement.postCondition?.condition ?? "",
    body: bodyOf(statement),
  };
}

/**
 * Detects the situation "this step was proven before; since then only its pre- or postcondition changed and now it fails".
 * Returns null if the step was never proven, its own parts changed too, or nothing changed.
 */
export function detectSpecificationChange(
  statement: IAbstractStatement,
): SpecificationChange | null {
  const before = statement.lastProven;
  if (!before) {
    return null;
  }
  const now = snapshotOf(statement);
  if (normalize(before.body) !== normalize(now.body)) {
    return null;
  }
  const preChanged = normalize(before.pre) !== normalize(now.pre);
  const postChanged = normalize(before.post) !== normalize(now.post);
  if (!preChanged && !postChanged) {
    return null;
  }
  return {
    preChanged,
    postChanged,
    oldPre: before.pre,
    newPre: now.pre,
    oldPost: before.post,
    newPost: now.post,
  };
}

/** True if KeY failed one of the step's own checks (not only a child step). */
export function hasOwnFailedCheck(statement: IAbstractStatement): boolean {
  return (statement.proofResults ?? []).some((r) => r.status === "FAILED");
}

/** Short title, e.g. "Postcondition not reached". */
export function specificationChangeTitle(change: SpecificationChange): string {
  if (change.preChanged && change.postChanged) {
    return "Precondition and postcondition were changed";
  }
  return change.postChanged ? "Postcondition not reached" : "Precondition not sufficient";
}

/** Plain explanation for console and cards. */
export function describeSpecificationChange(change: SpecificationChange): string {
  const parts: string[] = [];
  if (change.postChanged) {
    parts.push(`the postcondition was changed from "${change.oldPost}" to "${change.newPost}"`);
  }
  if (change.preChanged) {
    parts.push(`the precondition was changed from "${change.oldPre}" to "${change.newPre}"`);
  }
  const what =
    change.postChanged && !change.preChanged
      ? "The unchanged step does not reach the new postcondition."
      : change.preChanged && !change.postChanged
        ? "From the new precondition, the unchanged step does not reach the postcondition."
        : "The unchanged step does not lead from the new precondition to the new postcondition.";
  return (
    `This step was proven before. Since then ${parts.join(" and ")}, while the step itself stayed the same. ` +
    `${what} A code repair cannot fix this. If the change was a mistake, change it back.`
  );
}

function bodyOf(statement: IAbstractStatement): string {
  switch (statement.type) {
    case "STATEMENT":
      return (statement as IStatement).programStatement ?? "";
    case "COMPOSITION":
      return (statement as ICompositionStatement).intermediateCondition?.condition ?? "";
    case "SELECTION":
      return ((statement as ISelectionStatement).guards ?? [])
        .map((g) => g?.condition ?? "")
        .join(" | ");
    case "REPETITION": {
      const loop = statement as IRepetitionStatement;
      return [loop.guard, loop.invariant, loop.variant]
        .map((c) => c?.condition ?? "")
        .join(" | ");
    }
    default:
      return "";
  }
}

function normalize(text: string): string {
  return (text ?? "").replace(/\s+/g, "");
}
