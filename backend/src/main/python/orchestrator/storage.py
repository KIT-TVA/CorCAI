"""Detached, atomic workflow snapshots, compatible with the original Java store."""

import json
import os
import re
import tempfile
from pathlib import Path
from uuid import UUID


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class WorkflowError(ValueError):
    def __init__(self, message, status=400, *, invalid_argument=False, operation_status="FAILED"):
        super().__init__(message)
        self.status = status
        self.invalid_argument = invalid_argument
        self.operation_status = operation_status


def require(condition, message, status=400):
    if not condition:
        raise WorkflowError(message, status)


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)

    def path(self, workflow_id):
        return self.directory / f"{UUID(workflow_id)}.json"

    def ids(self):
        return (p.stem for p in self.directory.glob("*.json")
                if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", p.stem))

    def load(self, workflow_id):
        try:
            with self.path(workflow_id).open(encoding="utf-8") as file:
                state = json.load(file)
        except FileNotFoundError as error:
            raise WorkflowError("Workflow not found", 404) from error
        # HTTP-exported snapshots can omit nulls and empty collections.
        for key in ("proposals", "changes", "history"):
            state.setdefault(key, [])
        for key in ("strategy", "diagnosis", "diagnosisNodeId"):
            state.setdefault(key, "")
        state.setdefault("projectId", None)
        state.setdefault("operation", None)
        for obligation in state["verification"]["obligations"]:
            obligation.setdefault("openGoals", [])
        return state

    def save(self, state):
        destination = self.path(state["id"])
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=self.directory, prefix=".workflow-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(encode(state))
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return state
