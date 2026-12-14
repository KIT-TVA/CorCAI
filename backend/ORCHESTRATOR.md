# Backend orchestrator

The Python orchestrator owns workflow snapshots, proposal approval, verification scheduling, agent contexts, chat commands, and history. Micronaut exposes the editor API and starts one Python process on the first workflow request. The process communicates over private standard input and output. Python also edits refinement trees, validates agent responses, loads project resources, and builds and executes proof obligations. It calls the editor’s shared CbC parser, semantic checker, and KeY libraries through JPype.

Local development requires Python 3.10 or later on the backend PATH. Install JPype in that interpreter with `python3 -m pip install -r requirements.txt` from the backend directory. Both backend Docker images include the interpreter and dependency. The Python package ships inside the backend application. The workflow engine lives in [src/main/python/orchestrator](src/main/python/orchestrator).

The workflow gateway and the editor repair panel both use `POST /agents/repair`. Micronaut validates the HTTP request and connects a Python repair worker to the existing model provider. Python builds the prompt, validates single-field edits with the shared parser, runs isolated KeY pre-checks and ranks the proposals. Each workflow alternative has its own approval and preview. Other generation roles still report `AGENT_UNAVAILABLE`.

For the editor command `/orchestrator verify`, Python plans a child-first search over failed steps and their parents. The browser maps that plan to the open diagram and checks candidates on detached copies using the editor’s full verification endpoint. The repair panel offers the first edit that proves the diagram. The toolbar Verify button runs the usual proof job.

## Scope and persistence

A workflow imports a formula into an **isolated, authoritative backend snapshot**. `formulaId` is a caller-provided label; it does not open or update an editor file. Workflow changes are not automatically synchronized with the Angular editor or an S3 diagram file. `projectId`, when provided, identifies the existing project resources used during verification.

Existing Java snapshot files and diagram bindings can be used directly in the same storage directory. Each workflow, its history, proposals, proof results, and undo checkpoints are committed together through an atomic local-file replacement. This store supports one backend process per directory, not multiple application replicas. Use a persistent local volume for the configured directory. A running operation interrupted by a server restart becomes a failed operation when its workflow is read and can be retried explicitly.

The formula version increases after application or undo. Node identifiers are paths bound to that version: `root`, `root/first`, `root/second`, `root/branches/0`, and `root/body`. Fetch the node list after a tree change. Imported proof flags are cleared; client-supplied `isProven` values are not proof evidence.

## Workflow behavior

1. Import the specification and request a strategy, refinement, explanation, or diagnosis.
2. The context builder projects only the fields allowed for that agent role. No agent receives the mutable formula or unrestricted chat history.
3. Validate the response's role, required fields, candidate ranks, concrete operations, and proof references. Build previews on detached formula copies.
4. Wait for approval of the exact proposal revision and formula version. Editing a proposal creates a new pending revision and does not approve it.
5. Apply the complete proposal to a copy, check the protected specification and tree invariants, and atomically persist the result. Other pending proposals become stale.
6. Invalidate the complete formula conservatively and run KeY. A new refinement below an existing rule requires its local obligations to be proven. Unfinished children remain unverified even when their parent's local rule checks succeed.
7. An orchestrator chat verify command triggers diagnosis and a repair request on an open proof. Approval and direct workflow verification report the proof result without starting agents. A repair still requires separate explicit approval. Tool errors and timeouts remain visible and support explicit retry.

Root preconditions, root postconditions, global conditions, and renamings cannot be changed by proposals. Conditions inherited by children are derived by the tree service. Changes include assignment, composition, selection, repetition, skip, and narrow repairs to expressions or refinement conditions. Auxiliary declarations are restricted to new local variables.

Undo restores the checkpoint before the selected change, including the formula and its verification states, and also undoes dependent later changes. It creates a new formula version and records the action in history. This intentionally rolls back the later exploration rather than attempting to merge old and new subtrees.

## HTTP API

All paths below are relative to `/editor/orchestrator/workflows`.

| Method and path | Purpose |
| --- | --- |
| `GET /?projectId=…` | List workflow summaries for the selected project. Local development also includes workflows without a project. |
| `POST /` | Import a formula and create a workflow. |
| `GET /{workflowId}` | Read formula, phase, operation progress, proposals, proof results, and history. |
| `GET /{workflowId}/nodes` | List node paths and their inherited contracts. |
| `GET /{workflowId}/verification` | Read the operation ID, formula version, pending flag and diagram node states in preorder. |
| `POST /{workflowId}/requests` | Start a typed agent request. |
| `PUT /{workflowId}/proposals/{proposalId}` | Edit a pending proposal and compute a new preview. |
| `POST /{workflowId}/proposals/{proposalId}/approve` | Apply the exact reviewed revision, then start verification. |
| `POST /{workflowId}/proposals/{proposalId}/reject` | Reject without changing the tree. |
| `POST /{workflowId}/verify` | Verify or retry with different settings. |
| `POST /{workflowId}/changes/{changeId}/undo` | Restore a checkpoint and undo dependent later changes. |
| `POST /{workflowId}/operations/{operationId}/cancel` | Cancel the identified operation. |
| `GET /{workflowId}/history?nodeId=root` | Read all history, or events linked to one exact node. |

Agent requests, approvals, and verification return `202` with the current workflow and operation ID. Poll `GET /{workflowId}` for progress and completion. A stale formula/proposal revision or concurrent running operation is rejected; reload before retrying. The current HTTP API does not push progress updates.

Create a workflow with `POST /editor/orchestrator/workflows`:

```json
{
  "projectId": null,
  "formulaId": "increment-example",
  "formula": {
    "name": "Increment",
    "statement": {
      "name": "root",
      "type": "STATEMENT",
      "programStatement": "",
      "preCondition": {"condition": "i == 0"},
      "postCondition": {"condition": "i == 1"},
      "isProven": false
    },
    "javaVariables": [{"name": "int i", "kind": "LOCAL"}],
    "globalConditions": [],
    "renamings": [],
    "isProven": false
  }
}
```

Use the returned workflow ID to request a refinement:

```json
{
  "role": "PROPOSER",
  "targetNodeId": "root",
  "message": "Suggest two assignments that establish the postcondition",
  "expectedVersion": 0,
  "timeoutSeconds": 120
}
```

Other roles are `STRATEGIST`, `DIAGNOSER`, `REPAIRER`, and `EXPLAINER`. `timeoutSeconds` is optional. Use `REPAIRER` on a statement, composition, selection or repetition. A request can include `provider` and `model` together. With neither supplied, the repairer uses the configured workflow default.

After a real gateway provides a proposal, approve its current ID and revision using:

```json
{"expectedVersion": 0, "proposalRevision": 1}
```

Reject or undo with `{"expectedVersion": 1}`, using the actual current version. An edit uses `expectedVersion`, `proposalRevision`, `changes`, and `explanation`; copy the proposal's concrete change schema, edit its parameters, then approve the resulting new revision.

Retry verification with an optional longer limit or method expansion:

```json
{
  "expectedVersion": 1,
  "options": {"timeoutSeconds": 600, "inlining": true}
}
```

Proof statuses are `UNVERIFIED`, `VERIFIED`, `OPEN`, `TIMEOUT`, `TOOL_ERROR`, and `CANCELLED`. Each obligation records its node, whether it gates further refinement, proof details, and open goals. `VERIFIED` means KeY closed the obligation; agent preliminary checks never set this status.

## Existing chat

Plain `/orchestrator verify` in the editor chat invokes the toolbar’s **Verify** action, including the save prompt, predicate export, busy indicator and console. When that job returns a failed KeY obligation on a repairable step and the diagram still matches, the editor searches failed steps in child-before-parent order. It asks the selected model for local edits and checks each candidate on a detached full diagram with the project resources. For a sequence starting with a simple assignment, the search also tests the unchanged entry condition together with the assigned value when both are independent of the variable’s previous value. The first single edit that proves the diagram is offered for approval. The toolbar button alone runs editor verification without AI.

Commands with an explicit timeout or workflow ID use the workflow verifier.

Its verification and status responses can include a `verification` reference alongside `text`. The open editor follows that operation and displays its result on the matching diagram. In the editor chat, type a command while the diagram is open:

```text
/orchestrator verify
/orchestrator status
/orchestrator agent strategist
/orchestrator agent proposer root Suggest two assignments
/orchestrator agent repairer root
/orchestrator explain root/first
```

For diagram-bound workflow commands, the chat sends the open diagram’s current contents, including unsaved edits. A workflow verification or agent request starts a workflow on demand. Status reads the workflow. Requests default to the root and automatically use the workflow version. Agent names are `strategist`, `proposer`, `explainer`, `diagnoser`, and `repairer`. A chat repair request uses the model selected in the editor. After verification leaves an obligation open, the built-in diagnoser summarizes the KeY evidence and the repairer uses the selected chat model or the configured default.

The binding uses the project (or local workspace), file path, and imported formula. Repeated commands on the same input reuse its workflow. A different diagram or changed input has its own workflow. Unassigned local workspaces use browser session storage. Verification flags and canvas positions do not define the binding.

Existing commands addressing a specific stored workflow also remain available:

```text
/orchestrator help
/orchestrator <workflowId> status
/orchestrator <workflowId> strategy root <version> [message]
/orchestrator <workflowId> refine <nodeId> <version> [message]
/orchestrator <workflowId> alternatives <nodeId> <version> [message]
/orchestrator <workflowId> explain <nodeId> <version> [message]
/orchestrator <workflowId> diagnose <nodeId> <version> [message]
/orchestrator <workflowId> repair <nodeId> <version> [message]
/orchestrator <workflowId> approve <proposalId> <version> <proposalRevision>
/orchestrator <workflowId> reject <proposalId> <version>
/orchestrator <workflowId> verify <version> [timeoutSeconds]
/orchestrator <workflowId> undo <changeId> <version>
/orchestrator <workflowId> cancel <operationId>
```

Select a non-root target by typing its node path. Status shows concrete proposal operations and parameters, the exact approval command, phase/progress, accepted responses, and proof statuses. Poll with `status`; no automatic refresh or visual editor preview has been added.

Commands are parsed deterministically. Earlier transcript messages and assistant messages cannot trigger approval. Approval requires the complete ID/version/revision command; an ordinary "yes" is not approval. Existing chat synthesis outside these commands remains the legacy frontend behavior and does not become an orchestrator-managed change.

## Adding agents later

Pass an asynchronous Python callable as the `agent` argument when constructing `Workflows` in `orchestrator/__main__.py`. It receives a detached JSON-compatible context dictionary and returns a JSON-compatible response dictionary. Dispatch on `context["agentType"]`. If a provider returns raw JSON, use `validation.parse(context, response_text)`. The callable should propagate asyncio cancellation and set a network timeout for remote calls.

| Role | Input | Output |
| --- | --- | --- |
| Strategist | Root specification, globals, declarations, current request | Algorithm, planned rule outline, required variables, explanation |
| Proposer | Specification, selected node, relevant ancestors, accepted strategy, current request | Ranked concrete candidates, preliminary checks, invariant heuristics |
| Diagnoser | Affected node, deterministic proof evidence, current request | Findings that distinguish expression/condition problems from prover limitations |
| Repairer | Affected node, declarations, globals, local proof results, current request and available diagnosis | Ranked single-field repair alternatives and explanations |
| Explainer | Selected node, ancestors, deterministic proof evidence, current request | Proposed reasoning, references to actually verified obligations, unresolved findings |

The input and output share the uppercase role discriminator `agentType`. The Python validator checks response fields, ranks, concrete operations, and references to proof evidence before the workflow accepts the response.

Proposer candidates use consecutive ranks beginning at 1 and must contain distinct changes. Formatting-only differences in expressions do not create a distinct candidate. Fewer than two candidates requires `fewerCandidatesReason`. Each candidate contains `changes`, `explanation`, `preliminaryChecks`, and `invariantHeuristics`. Selection candidates require a `GUARD_COVERAGE` assessment; loop candidates require `VARIANT_LOWER_BOUND`, `VARIANT_DECREASE`, and an explicit invariant heuristic. Preliminary statuses are `PASSED`, `POSSIBLE_VIOLATION`, or `UNRESOLVED` and remain separate from KeY evidence.

Each `TreeChange` has `targetNodeId`, `operation`, `parameters`, and `auxiliaryVariables`. Parameters unrelated to the operation must be absent or null:

| Operation | Parameters |
| --- | --- |
| `CREATE_ASSIGNMENT`, `REPAIR_EXPRESSION` | `expression` |
| `CREATE_COMPOSITION`, `REPAIR_INTERMEDIATE_CONDITION` | `intermediateCondition` |
| `CREATE_SELECTION` | `guards` |
| `CREATE_REPETITION` | `guard`, `invariant`, `variant` |
| `CREATE_SKIP` | Empty parameters object |
| `REPAIR_BRANCH_GUARD` | `branchIndex`, `guard` |
| `REPAIR_LOOP_GUARD` | `guard` |
| `REPAIR_INVARIANT` | `invariant` |
| `REPAIR_VARIANT` | `variant` |

All changes must target the node selected by the request. Agents cannot alter root/global specifications, declare approval, supply proof flags, or issue arbitrary patches. Proposer outputs contain creation operations; repairer outputs contain only repairs and cannot add variables.

## Configuration and KeY execution

Micronaut passes these deployment settings to Python.

```yaml
orchestrator:
  python-executable: python3
  storage-directory: data/orchestrator
  repair-provider: KIT_TOOLBOX
  repair-model: alias.medium-local
  agent-timeout-seconds: 120
  verification-timeout-seconds: 300
  verification:
    worker-classpath: ""
```

Timeouts must be between 1 and 3600 seconds. Per-request settings override defaults. Retry an agent request with a new `timeoutSeconds`, or retry verification with new `options`.

KeY runs in a supervised Python child process with its own JVM. The orchestrator terminates the child on cancellation or timeout. An empty `worker-classpath` inherits the running JVM classpath. Packaged deployments must ensure that classpath resolves the application and KeY dependencies, or set it explicitly. Temporary proof files are cleaned up after execution; the workflow retains structured outcomes, generated proof text, and open goals. It does not archive completed `.proof` files into the legacy project proof directory.

The adapter uses existing KeY generation with explicit local obligations for composition, selection, and loops. A locally checked refinement and a completely proven subtree are deliberately separate. Nonempty renamings and project Java source files currently produce `TOOL_ERROR` because those paths have not been validated in the reused proof generator. Unsupported model forms are rejected rather than treated as proved.

## Requirements still needing frontend or agent work

The backend implements workflow routing, typed contexts and output validation, pending proposals, explicit approval, atomic application, specification protection, conservative proof invalidation, KeY results, history, checkpoint undo, cancellation, configurable timeouts, retries, editable proposals, and pollable progress. The existing chat can access these through explicit commands.

Graphical ghost nodes/diffs, approval buttons, automatic application of workflow tree edits, and automatic progress indicators are deferred beyond the read-only workflow browser. The `preview` formula and structured statuses are available for that integration. Strategy generation, new refinements and natural-language explanations still require agent implementations.

## Running the compatibility tests

From the `backend` directory, build the shared Java libraries, then run the Python compatibility suite with the packaged application on the classpath.

```sh
python3 -m pip install -r requirements.txt
./mvnw -Dmicronaut.test.resources.enabled=false -DskipTests package
CLASSPATH=target/webcorc-backend-3.0.jar PYTHONPATH=src/main/python python3 -m unittest discover -s src/test/python
```
