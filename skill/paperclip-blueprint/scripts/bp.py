#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "pydantic>=2.7",
#     "jinja2>=3.1",
#     "ruamel.yaml>=0.18",
#     "tzdata",
# ]
# ///
"""Stage driver for generating a Paperclip company bundle with no model API call.

The content of every stage is written by whoever runs the skill; this script does everything
that must be deterministic. It renders each stage's prompt to a file, checks each answer with
the same code the ``blueprints`` CLI uses, and renders and validates the bundle.

It drives the package's own generator functions through the transport seam ``LLMClient``
already exposes for tests. ``prompt`` runs a generator with a transport that captures the
request instead of sending it; ``accept`` runs the same generator with a transport that
returns the answer on disk. So the prompt text, the post-parse contract checks (setting
bindings, legal handoff targets) and the normalisation (project slugs) are the generators'
own, not a second copy that could drift from them.

Every stage command prints one JSON document on stdout. Exit codes:

    0  success
    1  the input is unusable (brief invalid, job unknown or not ready, stated setting not landed)
    2  the answer or the bundle was rejected; the errors say what to correct
    3  the answer or the bundle was rejected and no attempt remains
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

# A packaged skill carries the package beside this file; a development checkout uses the
# installed one. The packaged copy wins so an installed skill never depends on its host.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from paperclip_blueprints.api import (  # noqa: E402
    check_canon as api_check_canon,
)
from paperclip_blueprints.api import (  # noqa: E402
    inspect_brief as api_inspect_brief,
)
from paperclip_blueprints.api import (  # noqa: E402
    validate_brief as api_validate_brief,
)
from paperclip_blueprints.generators.agents import generate_agent  # noqa: E402
from paperclip_blueprints.generators.client import (  # noqa: E402
    GenerationError,
    LLMClient,
    extract_json_text,
)
from paperclip_blueprints.generators.goal_hierarchy import generate_goal_hierarchy  # noqa: E402
from paperclip_blueprints.generators.handoffs import legal_targets  # noqa: E402
from paperclip_blueprints.generators.identity import generate_identity  # noqa: E402
from paperclip_blueprints.generators.operations import generate_operations  # noqa: E402
from paperclip_blueprints.generators.org import generate_org_plan  # noqa: E402
from paperclip_blueprints.generators.projects import generate_project  # noqa: E402
from paperclip_blueprints.generators.skills import generate_skill  # noqa: E402
from paperclip_blueprints.generators.souls import generate_soul  # noqa: E402
from paperclip_blueprints.generators.tasks import generate_task  # noqa: E402
from paperclip_blueprints.models.agent import AgentDefinition, AgentSoul  # noqa: E402
from paperclip_blueprints.models.company import CompanyDefinition  # noqa: E402
from paperclip_blueprints.models.goal import GoalHierarchy  # noqa: E402
from paperclip_blueprints.models.input import (  # noqa: E402
    BriefStructureError,
    BriefValidationError,
    CompanyBrief,
    parse_brief,
    slug_divergence_warning,
)
from paperclip_blueprints.models.operations import OperationsDefinition  # noqa: E402
from paperclip_blueprints.models.org_plan import OrgPlan  # noqa: E402
from paperclip_blueprints.models.output import CompanyConfig  # noqa: E402
from paperclip_blueprints.models.project import ProjectDefinition  # noqa: E402
from paperclip_blueprints.models.skill import SkillDefinition  # noqa: E402
from paperclip_blueprints.models.task import TaskDefinition  # noqa: E402
from paperclip_blueprints.patterns import UnknownPatternError, get_seed  # noqa: E402
from paperclip_blueprints.patterns.builtins import attach_builtin_skills  # noqa: E402
from paperclip_blueprints.patterns.capabilities import attach_capabilities  # noqa: E402
from paperclip_blueprints.renderers.bindings import describe_bindings  # noqa: E402
from paperclip_blueprints.renderers.bundle import (  # noqa: E402
    BundleError,
    _dump_failed,
    write_bundle,
    write_import_zip,
)
from paperclip_blueprints.renderers.render import render_company_md, render_files  # noqa: E402
from paperclip_blueprints.serialisation import (  # noqa: E402
    canon_document,
    dumps,
    inspect_document,
    validate_document,
)
from paperclip_blueprints.validators import BundleValidationError, validate_bundle  # noqa: E402
from paperclip_blueprints.validators.settings_coverage import check_settings  # noqa: E402

MAX_ATTEMPTS = 3
"""Rejections allowed per job, and per render, before the driver stops offering a retry.

The CLI re-samples a bad model reply up to three times inside one call. Here each try is a
separately written answer, so the same bound is kept as a count on disk."""

EXIT_OK = 0
EXIT_INPUT = 1
EXIT_REJECTED = 2
EXIT_EXHAUSTED = 3

_STATE_VERSION = 1


class DriverError(Exception):
    """The command cannot run as asked. Reported as an input error (exit 1)."""


class _Captured(Exception):
    """Raised by the capturing transport: carries the request a generator would have sent."""

    def __init__(self, system: str, user: str, schema: dict[str, Any] | None) -> None:
        super().__init__("request captured")
        self.system = system
        self.user = user
        self.schema = schema


class _Rejected(Exception):
    """Raised by the replay transport when a generator asks for a second sample.

    Deliberately not a ``GenerationError``: the goal-hierarchy generator swallows those and
    falls back, which would turn a rejected answer into a silently accepted default.
    """


class _NoCall(Exception):
    """Raised if a generator calls the model where this driver expects it not to."""


def _capture_client() -> LLMClient:
    def invoke(**kwargs: Any) -> str:
        raise _Captured(str(kwargs["system"]), str(kwargs["user"]), kwargs.get("schema"))

    return LLMClient(api_key="unused", _invoke=invoke)


def _replay_client(answer: str) -> LLMClient:
    """A client whose one reply is ``answer``; a request for another sample is a rejection.

    ``complete_json`` re-samples by appending what was wrong to the original prompt. The
    second request therefore carries the generator's own error text, which is recovered here
    and becomes the feedback for the next written answer.
    """
    first_prompt: list[str] = []

    def invoke(**kwargs: Any) -> str:
        user = str(kwargs["user"])
        if not first_prompt:
            first_prompt.append(user)
            return answer
        raise _Rejected(user[len(first_prompt[0]) :].strip() or "the answer was rejected")

    return LLMClient(api_key="unused", _invoke=invoke)


def _no_call_client() -> LLMClient:
    def invoke(**_kwargs: Any) -> str:
        raise _NoCall("a model call was requested where none is expected")

    return LLMClient(api_key="unused", _invoke=invoke)


def read_brief_source(path: Path) -> str:
    """Read a brief without newline translation, as the CLI does, so byte offsets hold."""
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _file_stem(job_id: str) -> str:
    return job_id.replace(":", "__")


@dataclass(frozen=True)
class Job:
    """One unit of content to write: a stage, or one file within the fan-out stage."""

    id: str
    kind: str
    key: str | None = None
    needs: tuple[str, ...] = ()


@dataclass
class Workspace:
    """The on-disk state of one generation run.

    Layout: ``brief.md`` (the brief, byte for byte), ``state.json``, ``prompts/``,
    ``responses/`` (answers as written) and ``accepted/`` (answers that passed, as the
    validated model). A job is done exactly when its ``accepted/`` file exists.
    """

    root: Path
    state: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, root: Path) -> Workspace:
        state_path = root / "state.json"
        if not state_path.is_file():
            raise DriverError(f"{root} is not a workspace: run `init` first (no state.json)")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("version") != _STATE_VERSION:
            raise DriverError(
                f"{state_path} has version {state.get('version')!r}; this driver reads "
                f"version {_STATE_VERSION}. Start a new workspace with `init`."
            )
        workspace = cls(root=root, state=state)
        digest = hashlib.sha256((root / "brief.md").read_bytes()).hexdigest()
        if digest != state.get("brief_sha256"):
            raise DriverError(
                f"{root / 'brief.md'} changed after `init`. Accepted answers were written "
                "for the earlier brief; run `init` again with --force to start over."
            )
        return workspace

    def save(self) -> None:
        (self.root / "state.json").write_text(
            json.dumps(self.state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    @property
    def single_agent(self) -> bool:
        return bool(self.state.get("single_agent"))

    def brief(self) -> CompanyBrief:
        return parse_brief(read_brief_source(self.root / "brief.md"))

    def prompt_path(self, job_id: str) -> Path:
        return self.root / "prompts" / f"{_file_stem(job_id)}.md"

    def response_path(self, job_id: str) -> Path:
        return self.root / "responses" / f"{_file_stem(job_id)}.json"

    def accepted_path(self, job_id: str) -> Path:
        return self.root / "accepted" / f"{_file_stem(job_id)}.json"

    def is_done(self, job_id: str) -> bool:
        return self.accepted_path(job_id).is_file()

    def attempts(self, job_id: str) -> int:
        return int(self.state.get("attempts", {}).get(job_id, 0))

    def feedback(self, job_id: str) -> str | None:
        return self.state.get("feedback", {}).get(job_id)

    def read_accepted(self, job_id: str) -> Any:
        path = self.accepted_path(job_id)
        if not path.is_file():
            raise DriverError(f"job {job_id!r} has no accepted answer yet")
        return json.loads(path.read_text(encoding="utf-8"))

    def company(self) -> CompanyDefinition:
        return CompanyDefinition.model_validate(self.read_accepted("identity"))

    def plan(self) -> OrgPlan:
        """The accepted org plan with built-in skills attached (idempotent, as the CLI does)."""
        plan = OrgPlan.model_validate(self.read_accepted("org"))
        attach_builtin_skills(plan.agents)
        return plan


def job_graph(ws: Workspace) -> list[Job]:
    """Every job of the run that can be named so far, in the order the CLI generates them.

    The per-file jobs exist only once the org plan is accepted, because the plan is what
    names the agents, skills, projects and tasks.
    """
    jobs = [Job("identity", "identity"), Job("org", "org", needs=("identity",))]
    if not ws.is_done("org"):
        return jobs
    plan = ws.plan()
    leaves: list[Job] = []
    for stub in plan.agents:
        leaves.append(Job(f"soul:{stub.slug}", "soul", stub.slug, ("org",)))
        leaves.append(Job(f"agent:{stub.slug}", "agent", stub.slug, (f"soul:{stub.slug}",)))
    if ws.single_agent:
        only = plan.agents[0]
        leaves.append(
            Job(f"skill:{only.skills[0]}", "skill", only.skills[0], (f"agent:{only.slug}",))
        )
        return jobs + leaves
    leaves += [Job(f"skill:{s}", "skill", s, ("org",)) for s in plan.skill_slugs]
    leaves += [Job(f"project:{p.slug}", "project", p.slug, ("org",)) for p in plan.projects]
    leaves += [Job(f"task:{t.slug}", "task", t.slug, ("org",)) for t in plan.tasks]
    jobs += leaves
    after_leaves = tuple(j.id for j in leaves)
    if len(plan.agents) > 1:
        jobs.append(Job("goals", "goals", needs=tuple(j.id for j in leaves if j.kind == "agent")))
        after_leaves += ("goals",)
    jobs.append(Job("operations", "operations", needs=after_leaves))
    return jobs


def job_status(ws: Workspace, job: Job) -> str:
    if ws.is_done(job.id):
        return "done"
    if ws.attempts(job.id) >= MAX_ATTEMPTS:
        return "exhausted"
    return "ready" if all(ws.is_done(n) for n in job.needs) else "blocked"


def find_job(ws: Workspace, job_id: str) -> Job:
    for job in job_graph(ws):
        if job.id == job_id:
            return job
    known = ", ".join(j.id for j in job_graph(ws))
    raise DriverError(f"unknown job {job_id!r}. Jobs so far: {known}")


def _agents_with_capabilities(ws: Workspace, plan: OrgPlan) -> list[AgentDefinition]:
    """The accepted agents in plan order, each carrying its currently accepted soul."""
    agents = []
    for stub in plan.agents:
        agent = AgentDefinition.model_validate(ws.read_accepted(f"agent:{stub.slug}"))
        soul = AgentSoul.model_validate(ws.read_accepted(f"soul:{stub.slug}"))
        agents.append(agent.model_copy(update={"soul": soul}))
    return attach_capabilities(agents)


def run_generator(ws: Workspace, job: Job, client: LLMClient) -> Any:
    """Run the generator for ``job`` against ``client``, with the arguments the CLI passes.

    This is the one place the stage wiring of ``renderers.bundle`` is restated; the parity
    tests compare the prompts and the rendered bundle it produces with the CLI's.
    """
    brief = ws.brief()
    canon = brief.free_text
    if job.kind == "identity":
        return generate_identity(brief, client)
    company = ws.company()
    if job.kind == "org":
        if ws.single_agent:
            return generate_org_plan(brief, company, client, single_agent=True)
        seed = get_seed(brief.use_case_pattern)
        return generate_org_plan(
            brief,
            company,
            client,
            single_agent=False,
            seed=seed.render() if seed is not None else None,
        )
    plan = ws.plan()
    stubs = {a.slug: a for a in plan.agents}
    if job.kind == "soul":
        return generate_soul(stubs[str(job.key)], company, client)
    if job.kind == "agent":
        stub = stubs[str(job.key)]
        soul = AgentSoul.model_validate(ws.read_accepted(f"soul:{stub.slug}"))
        if ws.single_agent:
            return generate_agent(
                stub, company, brief, soul, client, single_agent=True, canon=canon
            )
        reports_by_manager: dict[str, list[str]] = {}
        for a in plan.agents:
            if a.reports_to is not None:
                reports_by_manager.setdefault(a.reports_to, []).append(a.slug)
        peers = (
            [s for s in reports_by_manager.get(stub.reports_to, []) if s != stub.slug]
            if stub.reports_to is not None
            else []
        )
        return generate_agent(
            stub,
            company,
            brief,
            soul,
            client,
            manager=stub.reports_to,
            reports=reports_by_manager.get(stub.slug, []),
            peers=peers,
            canon=canon,
            handoff_targets=legal_targets([a.slug for a in plan.agents], exclude=stub.slug),
        )
    if job.kind == "skill":
        used_by = [a.name for a in plan.agents if job.key in a.skills]
        return generate_skill(str(job.key), company, used_by, client, canon=canon)
    if job.kind == "project":
        stub_p = next(p for p in plan.projects if p.slug == job.key)
        return generate_project(stub_p, company, client, canon=canon)
    if job.kind == "task":
        stub_t = next(t for t in plan.tasks if t.slug == job.key)
        return generate_task(
            stub_t,
            company,
            client,
            assignee_skills=stubs[stub_t.assignee].skills if stub_t.assignee in stubs else [],
            canon=canon,
        )
    if job.kind == "goals":
        return generate_goal_hierarchy(company, brief, _agents_with_capabilities(ws, plan), client)
    if job.kind == "operations":
        owners = list(dict.fromkeys(t.assignee for t in plan.tasks if t.recurrence is not None))
        return generate_operations(company, brief, plan.agents, client, routine_owners=owners)
    raise DriverError(f"job {job.id!r} has unknown kind {job.kind!r}")


def capture_request(ws: Workspace, job: Job) -> _Captured:
    """Return the request the CLI would send for ``job``, without sending anything."""
    try:
        run_generator(ws, job, _capture_client())
    except _Captured as captured:
        return captured
    raise DriverError(f"job {job.id!r} made no model request; it has nothing to write")


_ANSWER_HEADER = "## How to answer"


def render_prompt_text(ws: Workspace, job: Job) -> str:
    """The full prompt file for ``job``: role line, the generator's prompt, how to answer."""
    request = capture_request(ws, job)
    parts = [request.system, "", request.user.rstrip(), "", _ANSWER_HEADER, ""]
    parts.append(
        f"Write the JSON object, and nothing else, to the file `{ws.response_path(job.id)}`. "
        "Where the text above asks for a fenced block, write the bare object to that file "
        "instead. Do not write any other file."
    )
    if request.schema is not None:
        parts += [
            "",
            "The object must satisfy this JSON schema. No other key is allowed.",
            "",
            "```json",
            json.dumps(request.schema, indent=2, sort_keys=True),
            "```",
        ]
    feedback = ws.feedback(job.id)
    if feedback:
        parts += [
            "",
            "## Your previous answer was rejected",
            "",
            f"Attempt {ws.attempts(job.id)} of {MAX_ATTEMPTS} failed these checks. Write the "
            "whole object again, correcting exactly this:",
            "",
            feedback,
        ]
    return "\n".join(parts) + "\n"


def write_prompt(ws: Workspace, job: Job) -> Path:
    path = ws.prompt_path(job.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    ws.response_path(job.id).parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_prompt_text(ws, job), encoding="utf-8")
    return path


def _goal_assignment_problems(ws: Workspace, answer: str) -> list[str]:
    """Reject what the goal-hierarchy generator would otherwise replace with a default.

    The generator never raises: a wrong count or an unknown owner becomes "the CEO owns it at
    company level". With a model call that fallback saves a run; here the answer can simply be
    written again, so the mismatch is reported instead of being papered over.
    """
    try:
        payload = json.loads(extract_json_text(answer))
    except (GenerationError, json.JSONDecodeError):
        return []  # the generator's own parser reports this with a better message
    assignments = payload.get("assignments") if isinstance(payload, dict) else None
    goals = ws.company().goals
    if not isinstance(assignments, list) or len(assignments) != len(goals):
        got = len(assignments) if isinstance(assignments, list) else "no"
        return [f"expected exactly {len(goals)} assignments, one per goal in order; got {got}"]
    legal = {a.slug for a in ws.plan().agents} | {"company"}
    problems = []
    for index, item in enumerate(assignments, start=1):
        owner = item.get("owner") if isinstance(item, dict) else None
        if owner not in legal:
            problems.append(
                f"assignment {index} names owner {owner!r}, which is neither an agent slug "
                f"nor 'company'. Legal owners: {', '.join(sorted(legal))}"
            )
    return problems


def _invalidate_after(ws: Workspace, job_id: str) -> list[str]:
    """Drop accepted answers that were written against a now-replaced upstream answer."""
    if job_id not in ("identity", "org"):
        return []
    keep = {"identity"} if job_id == "org" else set()
    dropped = []
    accepted = ws.root / "accepted"
    for path in sorted(accepted.glob("*.json")) if accepted.is_dir() else []:
        stem = path.stem.replace("__", ":")
        if stem == job_id or stem in keep:
            continue
        path.unlink()
        dropped.append(stem)
    for key in ("attempts", "feedback"):
        ws.state[key] = {k: v for k, v in ws.state.get(key, {}).items() if k in keep}
    ws.state["render_attempts"] = 0
    return dropped


def accept(ws: Workspace, job_id: str, response: Path | None = None) -> tuple[int, dict[str, Any]]:
    """Check the written answer for ``job_id``; store it if it passes.

    Returns:
        The exit code and the document to print.
    """
    job = find_job(ws, job_id)
    status = job_status(ws, job)
    if status == "blocked":
        waiting = [n for n in job.needs if not ws.is_done(n)]
        raise DriverError(f"job {job_id!r} is blocked on: {', '.join(waiting)}")
    if status == "exhausted":
        return EXIT_EXHAUSTED, _exhausted_document(ws, job_id)
    path = response or ws.response_path(job_id)
    if not path.is_file():
        raise DriverError(f"no answer at {path}: write the JSON object there, then accept")
    answer = path.read_text(encoding="utf-8")

    problems = _goal_assignment_problems(ws, answer) if job.kind == "goals" else []
    result: Any = None
    if not problems:
        try:
            result = run_generator(ws, job, _replay_client(answer))
        except _Rejected as exc:
            problems = [str(exc)]
        except GenerationError as exc:
            problems = [str(exc)]

    if problems:
        attempts = ws.attempts(job_id) + 1
        ws.state.setdefault("attempts", {})[job_id] = attempts
        ws.state.setdefault("feedback", {})[job_id] = "\n".join(f"- {p}" for p in problems)
        ws.save()
        if attempts >= MAX_ATTEMPTS:
            return EXIT_EXHAUSTED, _exhausted_document(ws, job_id, problems)
        prompt = write_prompt(ws, job)
        return EXIT_REJECTED, {
            "ok": False,
            "job": job_id,
            "errors": problems,
            "attempt": attempts,
            "attempts_left": MAX_ATTEMPTS - attempts,
            "prompt_file": str(prompt),
            "response_file": str(ws.response_path(job_id)),
            "next": "Give the prompt file to a fresh writer; it now states these errors.",
        }

    dropped = _invalidate_after(ws, job_id) if ws.is_done(job_id) else []
    target = ws.accepted_path(job_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    ws.state.get("feedback", {}).pop(job_id, None)
    ws.save()
    document: dict[str, Any] = {"ok": True, "job": job_id}
    if dropped:
        document["invalidated"] = dropped
    document.update(_progress(ws))
    return EXIT_OK, document


def _exhausted_document(
    ws: Workspace, job_id: str, problems: Sequence[str] | None = None
) -> dict[str, Any]:
    return {
        "ok": False,
        "job": job_id,
        "errors": list(problems) if problems else [ws.feedback(job_id) or "rejected"],
        "attempt": ws.attempts(job_id),
        "attempts_left": 0,
        "next": (
            f"Stop and show the operator these errors. {MAX_ATTEMPTS} answers were rejected; "
            f"`reopen {job_id} --reset` allows more once the cause is understood."
        ),
    }


def _progress(ws: Workspace) -> dict[str, Any]:
    jobs = job_graph(ws)
    statuses = {job.id: job_status(ws, job) for job in jobs}
    ready = [j for j, s in statuses.items() if s == "ready"]
    pending = [j for j, s in statuses.items() if s != "done"]
    return {"ready": ready, "remaining": len(pending), "render_ready": not pending}


def list_jobs(ws: Workspace, *, write_prompts: bool = True) -> dict[str, Any]:
    """Every job with its status; ready jobs get their prompt file written."""
    rows = []
    for job in job_graph(ws):
        status = job_status(ws, job)
        row: dict[str, Any] = {"job": job.id, "status": status}
        if status == "ready":
            if write_prompts:
                row["prompt_file"] = str(write_prompt(ws, job))
            row["response_file"] = str(ws.response_path(job.id))
            if ws.attempts(job.id):
                row["attempt"] = ws.attempts(job.id) + 1
        elif status == "blocked":
            row["waiting_on"] = [n for n in job.needs if not ws.is_done(n)]
        rows.append(row)
    return {"ok": True, "jobs": rows, **_progress(ws)}


def reopen(ws: Workspace, job_id: str, *, reason: str | None, reset: bool) -> dict[str, Any]:
    """Mark a job as needing a new answer, optionally stating why in its next prompt."""
    job = find_job(ws, job_id)
    dropped = _invalidate_after(ws, job_id)
    path = ws.accepted_path(job_id)
    if path.is_file():
        path.unlink()
        dropped.insert(0, job_id)
    if reset:
        ws.state.get("attempts", {}).pop(job_id, None)
    if reason:
        ws.state.setdefault("feedback", {})[job_id] = reason
    ws.save()
    document: dict[str, Any] = {"ok": True, "job": job_id, "reopened": dropped}
    if job_status(ws, job) == "ready":
        document["prompt_file"] = str(write_prompt(ws, job))
        document["response_file"] = str(ws.response_path(job_id))
    return document


def assemble(ws: Workspace) -> CompanyConfig:
    """Build the bundle config from the accepted answers, as the CLI does after generation."""
    pending = [j.id for j in job_graph(ws) if not ws.is_done(j.id)]
    if pending:
        raise DriverError(f"cannot render: {len(pending)} job(s) not accepted: {pending}")
    brief = ws.brief()
    company = ws.company()
    plan = ws.plan()
    agents = _agents_with_capabilities(ws, plan)
    if ws.single_agent:
        skill = SkillDefinition.model_validate(
            ws.read_accepted(f"skill:{plan.agents[0].skills[0]}")
        )
        return CompanyConfig(
            mode="single",
            brief=brief,
            company=company,
            agents=agents,
            skills=[skill],
            goal_hierarchy=generate_goal_hierarchy(company, brief, agents, _no_call_client()),
        )
    if len(agents) > 1:
        goals = GoalHierarchy.model_validate(ws.read_accepted("goals"))
    else:
        goals = generate_goal_hierarchy(company, brief, agents, _no_call_client())
    return CompanyConfig(
        mode="full",
        brief=brief,
        company=company,
        agents=agents,
        skills=[
            SkillDefinition.model_validate(ws.read_accepted(f"skill:{s}")) for s in plan.skill_slugs
        ],
        projects=[
            ProjectDefinition.model_validate(ws.read_accepted(f"project:{p.slug}"))
            for p in plan.projects
        ],
        tasks=[
            TaskDefinition.model_validate(ws.read_accepted(f"task:{t.slug}")) for t in plan.tasks
        ],
        operations=OperationsDefinition.model_validate(ws.read_accepted("operations")),
        goal_hierarchy=goals,
        setting_bindings=plan.setting_bindings,
    )


_PATH_JOB = (
    (re.compile(r"agents/([a-z0-9-]+)/AGENTS\.md"), "agent:{0}"),
    (re.compile(r"agents/([a-z0-9-]+)/SOUL\.md"), "soul:{0}"),
    (re.compile(r"agents/([a-z0-9-]+)/TOOLS\.md"), "agent:{0}"),
    (re.compile(r"skills/([a-z0-9-]+)/SKILL\.md"), "skill:{0}"),
    (re.compile(r"projects/([a-z0-9-]+)/PROJECT\.md"), "project:{0}"),
    (re.compile(r"tasks/([a-z0-9-]+)/TASK\.md"), "task:{0}"),
)
_CODE_JOB = {
    "I1": "org",
    "I2": "org",
    "I3": "org",
    "I4": "org",
    "I5": "org",
    "I6": "org",
    "I7": "org",
    "I13": "org",
    "I15": "org",
    "I14": "goals",
    "S5": "identity",
    "S7": "operations",
    "S11": "operations",
    "V-idle": "operations",
}
# Codes whose checked text is emitted by code or by a template, never written by a job. A
# violation names a file there too, but no rewritten answer can clear it, so the file's
# writer is not its owner: attributing it would spend the retry budget on a rule the writer
# cannot satisfy.
_DRIVER_CODES = frozenset(
    {
        "S1",
        "S2",
        "S3",
        "S4",
        "S8",
        "S10",
        "S12",
        "S14",
        "S15",
        "S16",
        "S17",
        "S18",
        "I9",
        "I10",
        "I11",
        "I12",
    }
)
# The CEO's governance sections render only when these `operations` fields are non-empty.
_GOV_FROM_OPERATIONS = ("## Board-gate and approval", "## Critical rules")
_HANDOFF_AGENT = re.compile(r"^I8: agent '([a-z0-9-]+)'")


def owning_jobs(violation: str, known: set[str]) -> list[str]:
    """Name the job(s) whose answer a validator violation is about, where that is decidable.

    A violation names a file or a code; the file's writer is a fact of the job graph. An empty
    result means the violation is not attributable to one answer (a rendering or budget rule,
    say) and the operator has to read it.
    """
    code = violation.split(":", 1)[0].strip()
    if code in _DRIVER_CODES:
        return []
    if code == "V-gov":
        from_operations = any(section in violation for section in _GOV_FROM_OPERATIONS)
        return ["operations"] if from_operations and "operations" in known else []
    found: list[str] = []
    for pattern, template in _PATH_JOB:
        for match in pattern.finditer(violation):
            found.append(template.format(match.group(1)))
    if match := _HANDOFF_AGENT.match(violation):
        found.append(f"agent:{match.group(1)}")
    if "OPERATIONS.md" in violation:
        found.append("operations")
    if "COMPANY.md" in violation:
        found.append("identity")
    if not found and code in _CODE_JOB:
        found.append(_CODE_JOB[code])
    return [job for job in dict.fromkeys(found) if job in known]


def attribute(violations: Sequence[str], known: set[str]) -> tuple[dict[str, list[str]], list[str]]:
    """Group violations by the job to redo; the rest are returned as unattributed.

    The idle-state protocol is written once, in ``operations``, and copied into every
    AGENTS.md. A schedule claim (I16) reported in OPERATIONS.md therefore shows up in each
    copy too; those copies are attributed to ``operations``, not to every agent job.
    """
    in_operations = "operations" in known and any(
        v.startswith("I16:") and "OPERATIONS.md" in v for v in violations
    )
    redo: dict[str, list[str]] = {}
    unattributed: list[str] = []
    for violation in violations:
        owners = owning_jobs(violation, known)
        if in_operations and violation.startswith("I16:"):
            owners = ["operations"]
        if not owners:
            unattributed.append(violation)
        for owner in owners:
            redo.setdefault(owner, []).append(violation)
    return redo, unattributed


def render(ws: Workspace, output: Path, *, force: bool) -> tuple[int, dict[str, Any]]:
    """Render, validate and write the bundle; a rejected bundle goes to ``<output>-failed/``."""
    if ws.state.get("render_attempts", 0) >= MAX_ATTEMPTS:
        return EXIT_EXHAUSTED, {
            "ok": False,
            "errors": ["the bundle was rejected and no render attempt remains"],
            "attempts_left": 0,
            "next": "Stop and show the operator the last violations.",
        }
    try:
        config = assemble(ws)
    except (ValueError, GenerationError) as exc:
        # A pydantic ValidationError is a ValueError: the accepted answers do not combine
        # into a legal bundle. Reported like a validator violation, not as a crash.
        return _render_rejected(ws, [f"assembly: {exc}"], failed_dir=None)
    warnings: list[str] = []
    files = render_files(config, warn=warnings.append)
    try:
        validate_bundle(config, files)
    except BundleValidationError as exc:
        failed = _dump_failed(files, output, exc)
        return _render_rejected(ws, exc.violations, failed_dir=failed, warnings=warnings)
    try:
        dest = write_bundle(files, output, force=force)
    except BundleError as exc:
        raise DriverError(str(exc)) from exc

    archive = write_import_zip(dest, force=force)
    if archive is None:
        warnings.append(f"{dest}.zip already exists and was left unchanged; it is not this bundle")

    brief = ws.brief()
    findings = check_settings(dest, brief, config.setting_bindings)
    failed_settings = [f.message for f in findings if f.severity == "fail"]
    ws.state["render_attempts"] = 0
    ws.save()
    document: dict[str, Any] = {
        "ok": not failed_settings,
        "bundle": str(dest),
        "import_zip": str(archive) if archive is not None else None,
        "files": len(files),
        "warnings": warnings,
        "bindings": describe_bindings(brief, config.agents, config.setting_bindings),
        "settings": [{"severity": f.severity, "message": f.message} for f in findings],
    }
    if failed_settings:
        document["next"] = (
            "A stated section 10/12 setting did not land. The bundle is written for "
            "inspection; show the operator the settings findings."
        )
        return EXIT_INPUT, document
    return EXIT_OK, document


def _render_rejected(
    ws: Workspace,
    violations: Sequence[str],
    *,
    failed_dir: Path | None,
    warnings: Sequence[str] = (),
) -> tuple[int, dict[str, Any]]:
    attempts = int(ws.state.get("render_attempts", 0)) + 1
    ws.state["render_attempts"] = attempts
    ws.save()
    known = {job.id for job in job_graph(ws)}
    redo, unattributed = attribute(violations, known)
    left = MAX_ATTEMPTS - attempts
    document: dict[str, Any] = {
        "ok": False,
        "violations": list(violations),
        "redo": redo,
        "unattributed": unattributed,
        "warnings": list(warnings),
        "attempt": attempts,
        "attempts_left": left,
    }
    if failed_dir is not None:
        document["failed_dir"] = str(failed_dir)
    document["next"] = (
        "For each job under `redo`, run `reopen <job> --reason <its violations>`, have it "
        "written again, accept it, then render again."
        if left
        else "Stop and show the operator the violations; no render attempt remains."
    )
    return (EXIT_REJECTED if left else EXIT_EXHAUSTED), document


def init(brief_path: Path, root: Path, *, single_agent: bool, force: bool) -> dict[str, Any]:
    """Parse and check the brief, then create the workspace around a byte-exact copy of it."""
    text = read_brief_source(brief_path)
    warnings: list[str] = []
    brief = parse_brief(text, warn=warnings.append)
    if (divergence := slug_divergence_warning(brief)) is not None:
        warnings.append(divergence)
    if not single_agent:
        try:
            get_seed(brief.use_case_pattern)
        except UnknownPatternError as exc:
            raise DriverError(str(exc)) from exc
    if root.exists() and any(root.iterdir()):
        if not force:
            raise DriverError(f"workspace {root} is not empty; pass --force to start it over")
        for sub in ("prompts", "responses", "accepted"):
            for path in (root / sub).glob("*") if (root / sub).is_dir() else []:
                path.unlink()
    root.mkdir(parents=True, exist_ok=True)
    with (root / "brief.md").open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    ws = Workspace(
        root=root,
        state={
            "version": _STATE_VERSION,
            "single_agent": single_agent,
            "brief_sha256": hashlib.sha256((root / "brief.md").read_bytes()).hexdigest(),
            "attempts": {},
            "feedback": {},
            "render_attempts": 0,
        },
    )
    ws.save()
    return {
        "ok": True,
        "company": brief.name,
        "slug": brief.slug,
        "mode": "single-agent" if single_agent else "full",
        "has_operating_canon": bool(brief.free_text),
        "warnings": warnings,
        "workspace": str(root),
        **_progress(ws),
    }


# --- brief and bundle checks that need no workspace (CLI parity) ---------------------------

_BUNDLE_TEXT_SUFFIXES = frozenset({".md", ".yaml", ".yml", ".txt"})
_BUNDLE_MARKERS = ("COMPANY.md", ".paperclip.yaml")


def load_rendered_bundle(raw: str) -> tuple[Path, dict[str, str]]:
    """Read a rendered bundle directory, refusing an empty path or a non-bundle directory.

    An empty path resolves to the current directory, which would report coverage for the
    wrong tree; the same guard the CLI applies.
    """
    if not raw.strip():
        raise DriverError("--bundle is empty; an empty path would scan the current directory")
    bundle = Path(raw)
    if not bundle.is_dir():
        raise DriverError(f"--bundle {bundle} is not a directory")
    if not any((bundle / marker).is_file() for marker in _BUNDLE_MARKERS):
        raise DriverError(
            f"--bundle {bundle} does not look like a rendered bundle "
            f"(expected one of {', '.join(_BUNDLE_MARKERS)} at its root)"
        )
    files: dict[str, str] = {}
    for path in sorted(bundle.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _BUNDLE_TEXT_SUFFIXES:
            continue
        try:
            files[path.relative_to(bundle).as_posix()] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    if not files:
        raise DriverError(f"no readable text files under {bundle}")
    return bundle, files


def _emit(document: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(document, indent=2, ensure_ascii=False) + "\n")


def _fail(message: str) -> NoReturn:
    _emit({"ok": False, "errors": [message]})
    raise SystemExit(EXIT_INPUT)


def _cmd_validate(args: argparse.Namespace) -> int:
    if args.json:
        report = api_validate_brief(read_brief_source(args.brief))
        sys.stdout.write(dumps(validate_document(report)))
        return EXIT_OK if report.valid else EXIT_INPUT
    # Human mode parses directly, as the CLI does, so the wording of a failure is the
    # brief parser's own rather than a second rendering of the same findings.
    try:
        brief = parse_brief(
            read_brief_source(args.brief),
            warn=lambda message: print(f"warning: {message}", file=sys.stderr),
        )
    except BriefStructureError as exc:
        print(f"brief structure failed:\n{exc}", file=sys.stderr)
        return EXIT_INPUT
    except BriefValidationError as exc:
        print(f"brief validation failed:\n{exc}", file=sys.stderr)
        return EXIT_INPUT
    print(f"brief OK: {brief.name} ({brief.slug})")
    return EXIT_OK


def _cmd_inspect(args: argparse.Namespace) -> int:
    inspection = api_inspect_brief(read_brief_source(args.brief))
    report = inspection.validation
    if args.json:
        sys.stdout.write(dumps(inspect_document(inspection)))
    else:
        verdict = "valid" if report.valid else f"invalid ({report.failure_class})"
        print(f"brief {verdict} — {len(inspection.sections)} section(s):")
        for section in inspection.sections:
            span = section.span
            print(f"  {section.ordinal:>3}. {section.heading}  [{span.start}, {span.end})")
    return EXIT_OK if report.valid else EXIT_INPUT


def _cmd_check_canon(args: argparse.Namespace) -> int:
    brief = parse_brief(read_brief_source(args.brief))
    if not brief.free_text:
        if args.json:
            sys.stdout.write(dumps(canon_document(api_check_canon(brief, {}))))
        else:
            print("brief has no section-11 operating canon — nothing to check.")
        return EXIT_OK
    bundle, files = load_rendered_bundle(args.bundle)
    report = api_check_canon(brief, files)
    if args.json:
        sys.stdout.write(dumps(canon_document(report)))
        return EXIT_OK
    print(f"scanned {len(files)} files in {bundle}")
    print(f"extracted {len(report.terms)} canon term(s) unique to section 11:")
    for term in report.terms:
        print(f"  - {term.text}")
    for message in [f.message for f in report.extraction_findings] + list(report.coverage_messages):
        print(f"warning: {message}", file=sys.stderr)
    counts = report.counts
    summary = f"{counts.carried} carried, {counts.thin} thin, {counts.missing} missing"
    if counts.not_searchable:
        summary += f", {counts.not_searchable} not searchable"
    print(summary)
    return EXIT_OK


def _cmd_preview(args: argparse.Namespace) -> int:
    ws = Workspace.load(args.work)
    document = render_company_md(ws.company())
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(document, encoding="utf-8")
        _emit({"ok": True, "written": str(args.output)})
    else:
        sys.stdout.write(document)
    return EXIT_OK


def _cmd_init(args: argparse.Namespace) -> int:
    _emit(init(args.brief, args.work, single_agent=args.single_agent, force=args.force))
    return EXIT_OK


def _cmd_jobs(args: argparse.Namespace) -> int:
    _emit(list_jobs(Workspace.load(args.work)))
    return EXIT_OK


def _cmd_prompt(args: argparse.Namespace) -> int:
    ws = Workspace.load(args.work)
    job = find_job(ws, args.job)
    status = job_status(ws, job)
    if status == "blocked":
        waiting = [n for n in job.needs if not ws.is_done(n)]
        raise DriverError(f"job {args.job!r} is blocked on: {', '.join(waiting)}")
    _emit(
        {
            "ok": True,
            "job": job.id,
            "status": status,
            "prompt_file": str(write_prompt(ws, job)),
            "response_file": str(ws.response_path(job.id)),
        }
    )
    return EXIT_OK


def _cmd_accept(args: argparse.Namespace) -> int:
    code, document = accept(Workspace.load(args.work), args.job, args.response)
    _emit(document)
    return code


def _cmd_reopen(args: argparse.Namespace) -> int:
    _emit(reopen(Workspace.load(args.work), args.job, reason=args.reason, reset=args.reset))
    return EXIT_OK


def _cmd_render(args: argparse.Namespace) -> int:
    code, document = render(Workspace.load(args.work), args.output, force=args.force)
    _emit(document)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bp.py",
        description="Stage driver: generate a Paperclip company bundle with no model API call.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Callable[[argparse.Namespace], int], help_text: str) -> Any:
        command = sub.add_parser(name, help=help_text, description=help_text)
        command.set_defaults(handler=handler)
        return command

    def work(command: Any) -> None:
        # Resolved, because the prompt files name the answer path and are read by writers
        # whose working directory is not this process's.
        command.add_argument(
            "--work",
            type=lambda raw: Path(raw).resolve(),
            required=True,
            help="Workspace directory.",
        )

    def brief(command: Any) -> None:
        command.add_argument("--brief", type=Path, required=True, help="Company brief Markdown.")

    def as_json(command: Any) -> None:
        command.add_argument("--json", action="store_true", help="Emit the machine document.")

    c = add("init", _cmd_init, "Parse and check a brief and create a workspace for it.")
    brief(c)
    work(c)
    c.add_argument("--single-agent", action="store_true", help="Plan a one-agent bundle.")
    c.add_argument("--force", action="store_true", help="Start a non-empty workspace over.")

    c = add("jobs", _cmd_jobs, "List every job with its status; write prompts for ready ones.")
    work(c)

    c = add("prompt", _cmd_prompt, "Write one job's prompt file.")
    c.add_argument("job")
    work(c)

    c = add("accept", _cmd_accept, "Check a job's written answer and store it if it passes.")
    c.add_argument("job")
    work(c)
    c.add_argument("--response", type=Path, help="Answer file (default: the job's own).")

    c = add("reopen", _cmd_reopen, "Mark a job as needing a new answer.")
    c.add_argument("job")
    work(c)
    c.add_argument("--reason", help="Stated in the job's next prompt as what to correct.")
    c.add_argument("--reset", action="store_true", help="Also clear its rejection count.")

    c = add("render", _cmd_render, "Render, validate and write the bundle.")
    work(c)
    c.add_argument("--output", type=Path, required=True, help="Directory to write into.")
    c.add_argument("--force", action="store_true", help="Overwrite a non-empty output dir.")

    c = add("preview", _cmd_preview, "Render COMPANY.md from the accepted identity.")
    work(c)
    c.add_argument("--output", type=Path, help="Write here instead of stdout.")

    c = add("validate", _cmd_validate, "Validate a brief against the input rules.")
    brief(c)
    as_json(c)

    c = add("inspect", _cmd_inspect, "Report a brief's sections and where each sits.")
    brief(c)
    as_json(c)

    c = add("check-canon", _cmd_check_canon, "Check a rendered bundle for section-11 canon.")
    brief(c)
    c.add_argument("--bundle", required=True, help="Rendered bundle directory to scan.")
    as_json(c)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command. Returns the exit code."""
    args = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except BriefStructureError as exc:
        _fail(f"brief structure failed (fields were not examined):\n{exc}")
    except BriefValidationError as exc:
        _fail(f"brief validation failed:\n{exc}")
    except (DriverError, OSError) as exc:
        _fail(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
