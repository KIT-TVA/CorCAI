import { provideHttpClient } from "@angular/common/http";
import { HttpTestingController, provideHttpClientTesting } from "@angular/common/http/testing";
import { fakeAsync, TestBed, tick } from "@angular/core/testing";
import { Condition } from "../../../types/condition/condition";
import { CBCFormula, LocalCBCFormula } from "../../../types/CBCFormula";
import { CompositionStatement } from "../../../types/statements/composition-statement";
import { RepairService } from "../../agents/repair.service";
import { AiChatService } from "../ai-chat.service";
import { bindRepairTargets, RepairPlanStep } from "../../../types/proof-result";
import { RootStatement } from "../../../types/statements/root-statement";
import { Statement } from "../../../types/statements/simple-statement";
import { EditorService, EditorVerifyRequest } from "../../editor/editor.service";
import { ProjectService } from "../../project/project.service";
import { TreeService } from "../../tree/tree.service";
import { AiMessage } from "../ai-message";
import { AiChatNetworkService } from "./ai-chat-network.service";

describe("Workflow verification in the editor", () => {
  const path = "addition.diagram";
  let http: HttpTestingController;
  let tree: TreeService;
  let service: AiChatNetworkService;
  let project: {projectId: string; getPredicates: jasmine.Spy; syncLocalFileContent: jasmine.Spy};

  beforeEach(() => {
    project = {projectId: "example", getPredicates: jasmine.createSpy().and.returnValue([]),
      syncLocalFileContent: jasmine.createSpy()};
    TestBed.configureTestingModule({providers: [
      provideHttpClient(), provideHttpClientTesting(),
      {provide: ProjectService, useValue: project},
      {provide: AiChatService, useValue: {selectedProvider: {provider: "OPENAI", model: "test"}}},
    ]});
    http = TestBed.inject(HttpTestingController);
    tree = TestBed.inject(TreeService);
    service = TestBed.inject(AiChatNetworkService);
    const pre = new Condition("true");
    const post = new Condition("x == 1");
    tree.setFormula(new LocalCBCFormula("addition",
      new RootStatement("Root", pre, post, new Statement("Assign", pre, post, "x = 1;"))), path);
    TestBed.inject(EditorService).activeDiagramUrn = path;
  });

  afterEach(() => http.verify());

  function verifyFromChat() {
    let request!: EditorVerifyRequest;
    TestBed.inject(EditorService).verifyRequested.subscribe(value => request = value);
    service.sendHistory([new AiMessage(0, "/orchestrator verify")], "OPENAI", "test");
    http.expectNone(r => r.url.endsWith("/editor/askquestion"));
    return request.onStarted();
  }

  function failedFormula() {
    const formula = new CBCFormula();
    formula.statement = new Statement("Assign", new Condition("true"), new Condition("x == 1"), "x = 0;");
    formula.statement.proofResults = [{obligation: "STATEMENT_CORRECTNESS", status: "FAILED",
      totalOpenGoals: 1, openGoals: [" ==> 0 = 1"], errorMessage: null}];
    return formula;
  }

  const planStep = (path: number[], type: RepairPlanStep["type"]): RepairPlanStep =>
    ({path, type, guidance: "Review failed proof.", proofResults: []});

  it("requests a repair only after the editor returns a failed proof", () => {
    const open = jasmine.createSpy();
    TestBed.inject(EditorService).repairRequested.subscribe(open);
    const failed = failedFormula();
    verifyFromChat()(failed);
    http.expectOne(r => r.url.endsWith("/repair-plan")).flush([
      {...planStep([], "STATEMENT"), proofResults: failed.statement!.proofResults}
    ]);
    const node = tree.rootStatement!.childStatementNode!;
    expect(open).toHaveBeenCalledTimes(1);
    const search = open.calls.mostRecent().args[0];
    expect(search.targets.map((target: {node: unknown}) => target.node)).toEqual([node]);
    expect(search.targets[0].proofResults[0].openGoals).toContain(" ==> 0 = 1");
  });

  it("tries the failed parent when a child proposal leaves the full diagram open", () => {
    const pre = new Condition("true");
    const middle = new Condition("false");
    const post = new Condition("x == 1");
    const first = new Statement("Assign", pre, middle, "x = 1;");
    const second = new Statement("KeepX", middle, post, "x = x;");
    second.isProven = true;
    const sequence = new CompositionStatement("Sequence", pre, post, middle, first, second);
    tree.setFormula(new LocalCBCFormula("test", new RootStatement("Root", pre, post, sequence)), path);
    const targets = bindRepairTargets([planStep([0], "STATEMENT"), planStep([], "COMPOSITION")], tree.rootStatement!.childStatementNode);
    expect(targets.map(target => target.node.statement.name)).toEqual(["Assign", "Sequence"]);
    const found = jasmine.createSpy();
    TestBed.inject(RepairService).findVerifiedRepair({targets, isCurrent: () => true}, () => {}).subscribe(found);
    const repair = () => http.expectOne(r => r.url.endsWith("/agents/repair"));
    const preview = () => http.expectOne(r => r.url.endsWith("/editor/repair-preview"));
    repair().flush({proposals: [{field: "PROGRAM_STATEMENT", oldValue: "x = 1;", newValue: "x = 2;"}]});
    preview().flush(false);
    expect(found).not.toHaveBeenCalled();
    const parent = repair();
    expect(parent.request.body.statementName).toBe("Sequence");
    expect(parent.request.body.firstAssignment).toBe("x = 1;");
    parent.flush({proposals: [{field: "INTERMEDIATE_CONDITION", oldValue: "false", newValue: "x == (1)"},
      {field: "INTERMEDIATE_CONDITION", oldValue: "false", newValue: "x == 1"}]});
    // A derived condition is also checked; a failed check must still allow model alternatives.
    preview().flush(false);
    const check = preview();
    const copy = check.request.body.statement;
    expect(copy.firstStatement.programStatement).toBe("x = 1;");
    expect(copy.firstStatement.postCondition.condition).toBe("x == 1");
    expect(copy.secondStatement.preCondition.condition).toBe("x == 1");
    check.flush(true);
    expect(found.calls.mostRecent().args[0].target.node.statement.name).toBe("Sequence");
    expect(sequence.intermediateCondition.condition).toBe("false");
  });

  it("checks a preserved predicate and the assigned index when the model misses the range change", () => {
    const pre = new Condition("appears(A, x, 0, A.length)");
    const middle = new Condition("appears(A, x, 1, A.length) && i == A.length-1");
    const post = new Condition("A[i] == x");
    const init = new Statement("Init", pre, middle, "i = A.length-1;");
    const tail = new Statement("Tail", middle, post, "i = i;");
    tail.isProven = true;
    const sequence = new CompositionStatement("Comp", pre, post, middle, init, tail);
    tree.setFormula(new LocalCBCFormula("search", new RootStatement("Root", pre, post, sequence)), path);
    const targets = bindRepairTargets([planStep([0], "STATEMENT"), planStep([], "COMPOSITION")], tree.rootStatement!.childStatementNode);
    const found = jasmine.createSpy();
    TestBed.inject(RepairService).findVerifiedRepair({targets, isCurrent: () => true}, () => {}).subscribe(found);
    http.expectOne(r => r.url.endsWith("/agents/repair")).flush({proposals: []});
    const parent = http.expectOne(r => r.url.endsWith("/agents/repair"));
    expect(parent.request.body.firstAssignment).toBe("i = A.length-1;");
    const condition = "(appears(A, x, 0, A.length)) && i == (A.length-1)";
    parent.flush({proposals: [{field: "INTERMEDIATE_CONDITION", source: "assignment", oldValue: middle.condition,
      newValue: condition, index: null, keyPreCheck: null}]});
    const check = http.expectOne(r => r.url.endsWith("/editor/repair-preview"));
    expect(check.request.body.statement.intermediateCondition.condition).toBe(condition);
    expect(check.request.body.statement.firstStatement.postCondition.condition).toBe(condition);
    expect(check.request.body.statement.secondStatement.preCondition.condition).toBe(condition);
    expect(found).not.toHaveBeenCalled();
    check.flush(true);
    expect(found.calls.mostRecent().args[0].proposal.newValue).toBe(condition);
    expect(middle.condition).toContain("x, 1,");
  });

  it("finishes a proven editor job without starting repair", () => {
    const open = jasmine.createSpy();
    TestBed.inject(EditorService).repairRequested.subscribe(open);
    const result = new CBCFormula();
    result.isProven = true;
    verifyFromChat()(result);
    expect(open).not.toHaveBeenCalled();
    http.expectNone(r => r.url.endsWith("/editor/askquestion"));
  });

  it("discards repair evidence when the diagram was edited during verification", () => {
    const open = jasmine.createSpy();
    TestBed.inject(EditorService).repairRequested.subscribe(open);
    const finish = verifyFromChat();
    tree.rootStatement!.postcondition.next(new Condition("x == 2"));
    tree.finalizeStatements();
    // Update the actual diagram just as the editor's finalize subscription does.
    tree.rootFormula!.statement!.postCondition = new Condition("x == 2");
    finish(failedFormula());
    expect(open).not.toHaveBeenCalled();
    http.expectNone(r => r.url.endsWith("/editor/askquestion"));
  });

  function followWorkflowStatus() {
    service.sendHistory([new AiMessage(0, "/orchestrator status")], "OPENAI", "test");
    http.expectOne(r => r.url.endsWith("/editor/askquestion")).flush({
      text: "Running KeY", verification: {workflowId: "work", version: 0, operationId: "run"},
    });
    tick();
  }

  function progress(pending: boolean) {
    http.expectOne(r => r.url.endsWith("/workflows/work/verification")).flush({
      version: 0, operationId: "run", pending, nodeStates: pending ? [] : ["verified"],
    });
  }

  it("updates the live root and child when the agent proof closes", fakeAsync(() => {
    followWorkflowStatus();
    progress(true);
    expect(tree.rootStatement!.verificationState()).toBe("unverified");
    tick(1000);
    progress(false);
    expect(tree.rootStatement!.verificationState()).toBe("verified");
    expect(tree.rootStatement!.childStatementNode!.verificationState()).toBe("verified");
    expect(project.syncLocalFileContent).toHaveBeenCalledWith(path, tree.rootFormula);
  }));

  it("discards a proof for a contract edited during verification", fakeAsync(() => {
    followWorkflowStatus();
    tree.rootStatement!.postcondition.next(new Condition("x == 2"));
    progress(false);
    expect(tree.rootStatement!.verificationState()).toBe("unverified");
    expect(project.syncLocalFileContent).not.toHaveBeenCalled();
  }));
});
