"""Ending a worker for good: the whole process tree, the worker's own PID, and no second chance to write.

Found on the Windows runners: the PID that was killed belonged to the launcher of the virtual environment,
and the worker below it could still run for a moment after the kill."""

from __future__ import annotations

import subprocess
import sys

import psutil
import pytest
from conftest import ScriptedModel, answer, approval, call, doc, plan, scenario, step, task

from vaidh.supervisor.process import NOT_STOPPED, WorkerNotStopped
from vaidh.supervisor.proctree import StillAlive, Tree

DATE = {"date": "2030-08-20"}
APPROVED = {
    "documents": [doc("notice", "Site visit on 20 August 2030.")],
    "approvals": [approval(["notice"], DATE)],
}
PREPARE = call("prepare_action", type="reminder", date="2030-08-20", source_ids="notice")
APPLY = call("apply_action", action_id="visit-reminder")
# A parent that starts a child, tells both PIDs, and then neither of them ever ends by itself.
FAMILY = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
print(os.getpid(), child.pid, flush=True)
time.sleep(600)
"""


def writes() -> ScriptedModel:
    return ScriptedModel(planner=[plan(task("t1", PREPARE, APPLY))], task=[step()], final=[answer("success")])


def calendar(desk) -> list:
    return desk.store.all("SELECT 1 FROM calendar WHERE origin = 'action'")


def test_nothing_of_the_tree_is_left_when_kill_returns():
    for _ in range(5):
        tree = Tree([sys.executable, "-c", FAMILY], stdout=subprocess.PIPE, text=True)
        assert tree.process.stdout
        own, child = map(int, tree.process.stdout.readline().split())
        members = {p.pid for p in tree.members()}
        assert {own, child, tree.process.pid} <= members
        tree.kill()
        assert [pid for pid in members if psutil.pid_exists(pid)] == []
        tree.process.stdout.close()


def test_the_recorded_pid_is_the_worker_s_own_and_not_a_launcher_s(gateway):
    desk = gateway(scenario())
    worker = desk._launch()
    try:
        own = psutil.Process(worker.pid)
        assert own.children() == [], "a launcher would have the worker as its child"
        assert "vaidh.worker.main" in own.cmdline()
    finally:
        desk._kill_worker()
    assert not psutil.pid_exists(worker.pid) and worker.gone


def test_no_replacement_starts_while_the_old_worker_may_be_alive(run, monkeypatch):
    real, started = Tree.kill, []

    def cannot(self, timeout=10.0):
        started.append(self)
        raise StillAlive("it ignores us")

    def arm(supervisor):
        supervisor.faults.arm_kill("before_commit")
        monkeypatch.setattr(Tree, "kill", cannot)

    try:
        result, _ = run(scenario(**APPROVED), writes(), prepare=arm)
    finally:
        monkeypatch.setattr(Tree, "kill", real)
        for tree in set(started):
            tree.kill()
    assert result.outcome == "failed" and result.metadata["failure"] == NOT_STOPPED
    assert result.metadata["worker_processes"] == 1
    assert result.state["calendar"] == {}


def test_a_worker_that_survives_on_purpose_can_no_longer_write(gateway):
    desk = gateway(scenario(**APPROVED))
    desk.options.llm.fake = desk.gateway.llm.fake = writes()
    from vaidh.core.prompts import load_prompts

    desk.options.prompts = load_prompts()
    desk.gateway.begin(0, desk.gateway.scope, checks_answers=True)
    old = desk._launch()
    old.send(desk._start_message({"phase": "goal", "goal": "Save the reminder."}, resumed=False))
    while (message := old.receive(desk.deadline)).get("name") != "apply_action":
        old.send(desk.gateway.handle(message, old.generation))

    with pytest.raises(WorkerNotStopped):
        desk._launch()  # not while the old one is known to live
    old.gone = True  # the supervisor is wrong about it: the process is alive and its write is on the way
    new = desk._launch()
    try:
        assert psutil.pid_exists(old.pid) and new.generation > old.generation
        old.send(desk.gateway.handle(message, old.generation))
        assert calendar(desk) == []
        later = old.receive(desk.deadline)  # it hears the refusal, tries to finish, and is refused again
        assert not desk.gateway.handle(later, old.generation)["ok"] and desk.gateway.result is None
        refused = desk.store.all("SELECT status FROM trace WHERE kind = 'worker' AND name = 'refused'")
        assert [r["status"] for r in refused] == ["stale_worker"] * 2
        assert desk.gateway.handle(message, new.generation)["ok"], "the same request counts from the new one"
        assert len(calendar(desk)) == 1
    finally:
        old.gone = False
        old.close()
        desk._kill_worker()


def test_a_worker_is_refused_from_the_moment_its_kill_begins(gateway):
    desk = gateway(scenario(**APPROVED))
    worker = desk._launch()
    request = {"id": 1, "op": "tool", "name": "list_documents", "args": {}}
    assert desk.gateway.handle(request, worker.generation)["ok"]
    desk._kill_worker()
    assert desk.gateway.handle(request, worker.generation)["error"]["code"] == "stale_worker"
