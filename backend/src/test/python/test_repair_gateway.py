import unittest
from unittest.mock import patch

from orchestrator import agents, validation
from orchestrator.repairer import gateway
from test_workflows import condition, formula


class RepairGatewayTest(unittest.IsolatedAsyncioTestCase):
    async def test_branch_index_and_model_reach_the_reviewed_alternative(self):
        diagram = formula()
        diagram["statement"].update(type="SELECTION", guards=[condition("x < 0"), condition("x > 0")],
                                    commands=[None, None])
        state = dict(formula=diagram, diagnosis="", verification=dict(obligations=[
            dict(nodePath="root", obligation="guard-coverage", status="OPEN", detail="open", openGoals=["x = 0 ==>"])]))
        context = agents.context(state, "REPAIRER", "root", "Cover zero")
        context["modelSelection"] = dict(provider="KIT", model="azure.gpt-5.5")
        proposal = dict(field="GUARD", index=1, newValue="x >= 0", reason="Cover zero",
                        keyPreCheck=dict(status="PROVEN", note="Guard coverage proved"))
        with patch("orchestrator.repairer.post_repair", return_value=dict(proposals=[proposal])) as post:
            output = await gateway(context, port=8080, provider="KIT_TOOLBOX", model="alias.medium-local", timeout=5)
        payload = post.call_args.args[1]
        self.assertEqual(("KIT", "azure.gpt-5.5"), (payload["provider"], payload["model"]))
        self.assertEqual(["x = 0 ==>"], payload["proofResults"][0]["openGoals"])
        validation.validate(context, output)
        change, = output["candidates"][0]["changes"]
        self.assertEqual(dict(operation="REPAIR_BRANCH_GUARD", targetNodeId="root",
                              parameters=dict(branchIndex=1, guard="x >= 0")), change)
