from __future__ import annotations

from pathlib import Path

import pytest

from nova.core.errors import ValidationError
from nova.workflows.definition import WorkflowDefinition
from nova.workflows.engine import evaluate_condition, interpolate


def definition(nodes, edges) -> dict:
    return {"nodes": nodes, "edges": edges}


def test_definition_validation() -> None:
    with pytest.raises(ValidationError):
        WorkflowDefinition.parse(definition([], []))
    with pytest.raises(ValidationError):
        WorkflowDefinition.parse(
            definition([{"id": "a", "type": "action.notify"}], [])
        )
    with pytest.raises(ValidationError):
        WorkflowDefinition.parse(
            definition(
                [{"id": "s", "type": "trigger.manual"}],
                [{"source": "s", "target": "ghost"}],
            )
        )
    with pytest.raises(ValidationError):
        WorkflowDefinition.parse(
            definition([{"id": "s", "type": "trigger.manual"}, {"id": "x", "type": "unknown"}], [])
        )


def test_interpolate_and_condition() -> None:
    variables = {"nodes": {"a": {"name": "NOVA", "count": 3}}, "input": "hello"}
    assert interpolate("Hi {{ nodes.a.name }}", variables) == "Hi NOVA"
    assert interpolate("{{nodes.a.missing}}!", variables) == "!"
    assert evaluate_condition("{{ nodes.a.count }} >= 2", variables) is True
    assert evaluate_condition("{{ nodes.a.name }} contains OV", variables) is True
    assert evaluate_condition("{{ input }} == 'nope'", variables) is False
    assert evaluate_condition("", variables) is False


async def test_workflow_runs_actions_and_conditions(services, tmp_path: Path) -> None:
    target = tmp_path / "workflow-output" / "result.txt"
    workflow = await services.workflows.create(
        {
            "name": "Write and decide",
            "definition": definition(
                [
                    {"id": "start", "type": "trigger.manual", "label": "Start"},
                    {
                        "id": "write",
                        "type": "action.file_write",
                        "config": {"path": str(target), "content": "created by workflow"},
                    },
                    {
                        "id": "check",
                        "type": "logic.condition",
                        "config": {"expression": "'{{nodes.write}}' contains result.txt"},
                    },
                    {"id": "yes", "type": "action.notify", "config": {"message": "written"}},
                    {"id": "no", "type": "action.notify", "config": {"message": "skipped"}},
                ],
                [
                    {"source": "start", "target": "write"},
                    {"source": "write", "target": "check"},
                    {"source": "check", "target": "yes", "when": "true"},
                    {"source": "check", "target": "no", "when": "false"},
                ],
            ),
        }
    )
    run = await services.workflows.run(workflow["id"])
    assert run["status"] == "succeeded", run
    assert target.read_text() == "created by workflow"
    nodes = [log["node_id"] for log in run["logs"]]
    assert "yes" in nodes and "no" not in nodes
    stored = await services.workflows.runs(workflow["id"])
    assert stored and stored[0]["status"] == "succeeded"


async def test_workflow_loop_runs_branch_per_item(services, tmp_path: Path) -> None:
    workflow = await services.workflows.create(
        {
            "name": "Loop",
            "definition": definition(
                [
                    {"id": "start", "type": "trigger.manual"},
                    {
                        "id": "loop",
                        "type": "logic.loop",
                        "config": {"items": ["one", "two"]},
                    },
                    {
                        "id": "write",
                        "type": "action.file_write",
                        "config": {
                            "path": str(tmp_path / "loop" / "{{item}}.txt"),
                            "content": "item {{item}}",
                        },
                    },
                ],
                [
                    {"source": "start", "target": "loop"},
                    {"source": "loop", "target": "write"},
                ],
            ),
        }
    )
    run = await services.workflows.run(workflow["id"])
    assert run["status"] == "succeeded", run
    assert (tmp_path / "loop" / "one.txt").read_text() == "item one"
    assert (tmp_path / "loop" / "two.txt").read_text() == "item two"


async def test_disabled_workflow_refuses_to_run(services) -> None:
    workflow = await services.workflows.create(
        {
            "name": "Disabled",
            "enabled": False,
            "definition": definition([{"id": "start", "type": "trigger.manual"}], []),
        }
    )
    from nova.core.errors import ToolError

    with pytest.raises(ToolError):
        await services.workflows.run(workflow["id"])


async def test_workflow_update_versions_and_export(services) -> None:
    workflow = await services.workflows.create(
        {"name": "Versioned", "definition": definition([{"id": "s", "type": "trigger.manual"}], [])}
    )
    updated = await services.workflows.update(
        workflow["id"],
        {
            "name": "Versioned 2",
            "definition": definition(
                [
                    {"id": "s", "type": "trigger.manual"},
                    {"id": "n", "type": "action.notify", "config": {"message": "hi"}},
                ],
                [{"source": "s", "target": "n"}],
            ),
        },
    )
    assert updated["version"] == 2
    exported = services.workflows.export(updated)
    assert "Versioned 2" in exported
    imported = await services.workflows.import_workflow(exported)
    assert imported["name"] == "Versioned 2"


async def test_workflow_catalogue_lists_nodes_and_tools(services) -> None:
    catalogue = services.workflows.catalogue()
    types = {node["type"] for node in catalogue["nodes"]}
    assert {"trigger.manual", "action.ai_prompt", "logic.condition", "logic.loop"} <= types
    assert "fs_read" in catalogue["tools"]
