import { provideHttpClient } from "@angular/common/http";
import { HttpTestingController, provideHttpClientTesting } from "@angular/common/http/testing";
import { fakeAsync, TestBed, tick } from "@angular/core/testing";
import { Condition } from "../../../types/condition/condition";
import { LocalCBCFormula } from "../../../types/CBCFormula";
import { RootStatement } from "../../../types/statements/root-statement";
import { Statement } from "../../../types/statements/simple-statement";
import { EditorService } from "../../editor/editor.service";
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

  it("uses the toolbar action for a plain verify command", () => {
    const requested = jasmine.createSpy();
    TestBed.inject(EditorService).verifyRequested.subscribe(requested);
    service.sendHistory([new AiMessage(0, "/orchestrator verify")], "OPENAI", "test");
    expect(requested).toHaveBeenCalledTimes(1);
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
