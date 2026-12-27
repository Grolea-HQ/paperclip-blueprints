"""Bundle orchestration: generate -> assemble -> structural check -> atomic write.

The whole bundle is rendered in memory and structurally checked BEFORE anything
touches disk, then written to a temp dir and atomically moved into place. A failed
generation or check leaves no partial bundle (FR-017, research R4/R5).
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..generators.agents import generate_agent
from ..generators.client import GenerationError, LLMClient
from ..generators.goal_hierarchy import generate_goal_hierarchy
from ..generators.handoffs import legal_targets
from ..generators.identity import generate_identity
from ..generators.operations import generate_operations
from ..generators.org import AgentStub, generate_org, generate_org_plan
from ..generators.projects import generate_project
from ..generators.skills import generate_skill
from ..generators.souls import generate_soul
from ..generators.tasks import generate_task
from ..models.input import CompanyBrief
from ..models.output import CompanyConfig
from ..patterns import get_seed
from ..patterns.builtins import BUILTIN_SKILLS, attach_builtin_skills
from ..patterns.capabilities import attach_capabilities
from ..validators import BundleValidationError, validate_bundle
from .render import render_files

_TOP_LEVEL = {".paperclip.yaml", "COMPANY.md", "README.md", "LICENSE.txt"}
_FULL_TOP_LEVEL = _TOP_LEVEL | {"OPERATIONS.md", "PROJECT-INVENTORY.md"}
_AGENT_FILES = {"AGENTS.md", "SOUL.md", "HEARTBEAT.md", "TOOLS.md"}

# Bounded concurrency for the fan-out so a large org does not open dozens of
# simultaneous API calls (R-004).
_CONCURRENCY = 6


class BundleError(Exception):
    """Raised when an assembled bundle fails its structural check."""


def _noop_progress(_msg: str) -> None:
    """Default progress sink: discard the message (silent)."""


def generate_bundle(
    brief: CompanyBrief,
    client: LLMClient,
    *,
    model: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> CompanyConfig:
    """Run the single-agent generation pipeline (sequential)."""
    emit = progress or _noop_progress
    # The brief's section-11 operating canon (ADR-037). Read ONCE here and passed
    # unchanged to every generator that writes procedure. One read site is the structural
    # guarantee behind wholesale threading: there is exactly one place a per-consumer
    # transformation could be introduced, and it does not transform.
    canon = brief.free_text
    emit("→ Generating identity...")
    company = generate_identity(brief, client, model=model)
    emit("→ Generating agent...")
    stub = generate_org(brief, company, client, model=model)
    # Attach role-appropriate built-in skills (ADR-023). The lone agent is the org root
    # (CEO), so it declares the full built-in set; the custom skill stays at skills[0].
    attach_builtin_skills([stub])
    soul = generate_soul(stub, company, client, model=model)
    agent = generate_agent(
        stub, company, brief, soul, client, single_agent=True, canon=canon, model=model
    )
    attach_capabilities([agent])  # derive capabilities from the lone agent's role/mandate (ADR-026)
    skill = generate_skill(stub.skills[0], company, [agent.name], client, canon=canon, model=model)
    # The lone agent is the org root/CEO; the hierarchy degrades deterministically (no LLM
    # call) to that agent owning the north star and every goal at company level (ADR-025).
    goal_hierarchy = generate_goal_hierarchy(company, brief, [agent], client, model=model)
    return CompanyConfig(
        mode="single",
        brief=brief,
        company=company,
        agents=[agent],
        skills=[skill],
        goal_hierarchy=goal_hierarchy,
    )


async def _gather_full(
    brief: CompanyBrief,
    client: LLMClient,
    *,
    model: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> CompanyConfig:
    """Fan out per-agent and per-leaf generation concurrently (R-004).

    Identity and the org plan are sequential (everything depends on them); then
    every agent, skill, project, and task is generated concurrently under a
    bounded semaphore; OPERATIONS.md is generated last (it needs the agent list).
    Any failure propagates out of ``gather`` so no partial bundle is ever written.
    """
    emit = progress or _noop_progress
    # The brief's section-11 operating canon (ADR-037) — see the note in the single-agent
    # pipeline. One read, then passed unchanged to all four procedure carriers.
    canon = brief.free_text
    emit("→ Generating identity...")
    company = await asyncio.to_thread(generate_identity, brief, client, model=model)
    seed = get_seed(brief.use_case_pattern)
    emit(f"→ Planning organization (use case: {brief.use_case_pattern or 'custom'})...")
    plan = await asyncio.to_thread(
        generate_org_plan,
        brief,
        company,
        client,
        single_agent=False,
        seed=seed.render() if seed is not None else None,
        model=model,
    )
    # Attach role-appropriate built-in skills to each planned agent (ADR-023), now that
    # reportsTo (and thus CEO/lead roles) is fixed. Done BEFORE the fan-out so each
    # agent's AGENTS.md declares them; built-ins are excluded from skill_slugs, so no
    # SKILL.md is generated for them.
    attach_builtin_skills(plan.agents)

    sem = asyncio.Semaphore(_CONCURRENCY)

    async def run(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        async with sem:
            return await asyncio.to_thread(fn, *args, **kwargs)

    reports_by_manager: dict[str, list[str]] = {}
    for a in plan.agents:
        if a.reports_to is not None:
            reports_by_manager.setdefault(a.reports_to, []).append(a.slug)

    all_slugs = [a.slug for a in plan.agents]

    async def make_agent(stub: AgentStub) -> Any:
        soul = await run(generate_soul, stub, company, client, model=model)
        peers = (
            [s for s in reports_by_manager.get(stub.reports_to, []) if s != stub.slug]
            if stub.reports_to is not None
            else []
        )
        return await run(
            generate_agent,
            stub,
            company,
            brief,
            soul,
            client,
            manager=stub.reports_to,
            reports=reports_by_manager.get(stub.slug, []),
            peers=peers,
            canon=canon,
            # The closed set of handoff targets (ADR-043) — every other planned agent,
            # which is exactly validator I8's population, so generation and validation
            # cannot disagree about what is legal. Computed here because this is where
            # the whole plan is in scope; the adjacent sets above cannot reconstruct it.
            handoff_targets=legal_targets(all_slugs, exclude=stub.slug),
            model=model,
        )

    def _used_by(slug: str) -> list[str]:
        return [a.name for a in plan.agents if slug in a.skills]

    # The assignee's attached skills, so a task can name and defer to the skill that
    # governs its work instead of restating its format/storage/protocol (ADR-024).
    skills_by_agent = {a.slug: a.skills for a in plan.agents}

    emit(f"→ Generating {len(plan.agents)} agents and their skills, projects, tasks...")
    agents, skills, projects, tasks = await asyncio.gather(
        asyncio.gather(*(make_agent(s) for s in plan.agents)),
        asyncio.gather(
            *(
                run(generate_skill, s, company, _used_by(s), client, canon=canon, model=model)
                for s in plan.skill_slugs
            )
        ),
        asyncio.gather(
            *(
                run(generate_project, p, company, client, canon=canon, model=model)
                for p in plan.projects
            )
        ),
        asyncio.gather(
            *(
                run(
                    generate_task,
                    t,
                    company,
                    client,
                    assignee_skills=skills_by_agent.get(t.assignee, []),
                    canon=canon,
                    model=model,
                )
                for t in plan.tasks
            )
        ),
    )

    # Derive each agent's structured capabilities from its role/mandate (ADR-026), now that
    # the mandates exist. Deterministic and conservative; empty for roles with no need.
    agent_defs = attach_capabilities(list(agents))

    # The goal hierarchy and operations both run after the fan-out — they need the generated
    # agents (the hierarchy for mandate-based owner reasoning, ADR-025; operations for routine
    # slots). Sequenced so operations stays the last call (it echoes the whole company).
    emit("→ Reasoning goal hierarchy...")
    goal_hierarchy = await asyncio.to_thread(
        generate_goal_hierarchy, company, brief, agent_defs, client, model=model
    )
    emit("→ Writing operations...")
    # The agents that own recurring work (ADR-044). Routines are derived at render time from
    # tasks carrying `recurrence`, so without this the operations generator cannot know whether
    # any routine will exist and fills its slots from the agent list alone — the mechanical root
    # of a bundle whose every agent was told the routine schedule was its liveness while no
    # routine existed. An EMPTY list is meaningful: it says no routine will be emitted.
    routine_owners = list(dict.fromkeys(t.assignee for t in tasks if t.recurrence is not None))
    operations = await asyncio.to_thread(
        generate_operations,
        company,
        brief,
        plan.agents,
        client,
        routine_owners=routine_owners,
        model=model,
    )

    try:
        return CompanyConfig(
            mode="full",
            brief=brief,
            company=company,
            agents=agent_defs,
            skills=list(skills),
            projects=list(projects),
            tasks=list(tasks),
            operations=operations,
            goal_hierarchy=goal_hierarchy,
            setting_bindings=plan.setting_bindings,
        )
    except Exception as exc:  # noqa: BLE001 - pydantic ValidationError surfaces cleanly
        raise GenerationError(f"assembled bundle failed validation: {exc}") from exc


def generate_bundle_full(
    brief: CompanyBrief,
    client: LLMClient,
    *,
    model: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> CompanyConfig:
    """Run the full multi-agent generation pipeline (concurrent fan-out)."""
    return asyncio.run(_gather_full(brief, client, model=model, progress=progress))


def _we_are_not_count(company_md: str) -> int:
    """Count the bullets in COMPANY.md's 'We are not.' block."""
    after = company_md.split("**We are not.**", 1)
    if len(after) < 2:
        return 0
    block = re.split(r"\n\*\*", after[1], maxsplit=1)[0]
    return len(re.findall(r"^\s*-\s+\S", block, re.MULTILINE))


def structural_check(files: dict[str, str]) -> None:
    """Validate the in-memory bundle against the contract before any write.

    Operates purely on the rendered files so it validates the actual artifact.
    The mode is inferred from the presence of OPERATIONS.md (full bundle) vs its
    absence (single-agent). This is US1's baseline guard; US3 replaces it with the
    dedicated ``validators/`` module.

    Raises:
        BundleError: on any structural violation.
    """
    if "OPERATIONS.md" in files:
        _check_full(files)
    else:
        _check_single(files)


def _check_single(files: dict[str, str]) -> None:
    paths = set(files)

    missing = _TOP_LEVEL - paths
    if missing:
        raise BundleError(f"missing top-level files: {sorted(missing)}")

    agent_dirs = {p.split("/")[1] for p in paths if p.startswith("agents/")}
    if len(agent_dirs) != 1:
        raise BundleError(f"expected exactly one agent, found {sorted(agent_dirs)}")
    (agent_slug,) = agent_dirs
    have = {p.split("/")[2] for p in paths if p.startswith(f"agents/{agent_slug}/")}
    if have != _AGENT_FILES:
        raise BundleError(f"agent {agent_slug} files wrong: {sorted(have)}")

    skill_dirs = {p.split("/")[1] for p in paths if p.startswith("skills/")}
    if len(skill_dirs) != 1:
        raise BundleError(f"expected exactly one skill, found {sorted(skill_dirs)}")
    (skill_slug,) = skill_dirs
    if f"skills/{skill_slug}/SKILL.md" not in paths:
        raise BundleError(f"skill {skill_slug} is missing SKILL.md")

    if len(paths) != 9:
        raise BundleError(f"expected exactly 9 files, found {len(paths)}")

    if "schema: paperclip/v1" not in files[".paperclip.yaml"]:
        raise BundleError(".paperclip.yaml is missing 'schema: paperclip/v1'")
    for rel in ("COMPANY.md", f"agents/{agent_slug}/AGENTS.md", f"skills/{skill_slug}/SKILL.md"):
        if "schema: agentcompanies/v1" not in files[rel]:
            raise BundleError(f"{rel} is missing 'schema: agentcompanies/v1'")

    if _we_are_not_count(files["COMPANY.md"]) < 2:
        raise BundleError("COMPANY.md must have at least 2 'we are not' entries")
    if "idle" not in files[f"agents/{agent_slug}/SOUL.md"].lower():
        raise BundleError("SOUL.md must include an idle-state belief")

    if skill_slug not in files[f"agents/{agent_slug}/AGENTS.md"]:
        raise BundleError(f"agent {agent_slug} does not reference skill {skill_slug}")


def _dirs_under(paths: set[str], prefix: str) -> set[str]:
    return {p.split("/")[1] for p in paths if p.startswith(prefix)}


def _frontmatter_value(text: str, key: str) -> str | None:
    """Read a scalar frontmatter value (e.g. ``project: launch-v1``) from a file."""
    m = re.search(rf"^{re.escape(key)}:\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip().strip("'\"") if m else None


def _check_full(files: dict[str, str]) -> None:
    paths = set(files)

    missing = _FULL_TOP_LEVEL - paths
    if missing:
        raise BundleError(f"missing top-level files: {sorted(missing)}")

    agent_slugs = _dirs_under(paths, "agents/")
    if not agent_slugs:
        raise BundleError("a full bundle must have at least one agent")
    for slug in agent_slugs:
        have = {p.split("/")[2] for p in paths if p.startswith(f"agents/{slug}/")}
        if have != _AGENT_FILES:
            raise BundleError(f"agent {slug} files wrong: {sorted(have)}")
        if "idle" not in files[f"agents/{slug}/SOUL.md"].lower():
            raise BundleError(f"agent {slug} SOUL.md must include an idle-state belief")

    skill_slugs = _dirs_under(paths, "skills/")
    project_slugs = _dirs_under(paths, "projects/")
    if not project_slugs:
        raise BundleError("a full bundle must have at least one project")
    task_dirs = _dirs_under(paths, "tasks/")
    if not task_dirs:
        raise BundleError("a full bundle must have at least one task")

    # Schema-string invariants across every schema-bearing file.
    if "schema: paperclip/v1" not in files[".paperclip.yaml"]:
        raise BundleError(".paperclip.yaml is missing 'schema: paperclip/v1'")
    schema_bearing = ["COMPANY.md"]
    schema_bearing += [
        p for p in paths if p.endswith(("AGENTS.md", "SKILL.md", "PROJECT.md", "TASK.md"))
    ]
    for rel in schema_bearing:
        if "schema: agentcompanies/v1" not in files[rel]:
            raise BundleError(f"{rel} is missing 'schema: agentcompanies/v1'")

    if _we_are_not_count(files["COMPANY.md"]) < 2:
        raise BundleError("COMPANY.md must have at least 2 'we are not' entries")

    # Skill closure: every skill an agent references resolves to a SKILL.md, and
    # every generated skill is referenced by some agent.
    referenced: set[str] = set()
    for slug in agent_slugs:
        fm = files[f"agents/{slug}/AGENTS.md"]
        m = re.search(r"^skills:\s*\[(.*?)\]", fm, re.MULTILINE)
        if m:
            referenced |= {s.strip().strip("\"'") for s in m.group(1).split(",") if s.strip()}
    # Built-in skills (ADR-023) resolve against the instance catalog, not the bundle, so
    # they are valid references without a SKILL.md.
    dangling = referenced - skill_slugs - BUILTIN_SKILLS
    if dangling:
        raise BundleError(f"agents reference skills with no SKILL.md: {sorted(dangling)}")
    orphan = skill_slugs - referenced
    if orphan:
        raise BundleError(f"generated skills referenced by no agent: {sorted(orphan)}")

    # Task referential integrity: project + assignee must exist.
    for slug in task_dirs:
        task_md = files[f"tasks/{slug}/TASK.md"]
        proj = _frontmatter_value(task_md, "project")
        assignee = _frontmatter_value(task_md, "assignee")
        if proj not in project_slugs:
            raise BundleError(f"task {slug} references unknown project {proj!r}")
        if assignee not in agent_slugs:
            raise BundleError(f"task {slug} assigned to unknown agent {assignee!r}")

    # Project ownership must resolve.
    for slug in project_slugs:
        owner = _frontmatter_value(files[f"projects/{slug}/PROJECT.md"], "owner")
        if owner not in agent_slugs:
            raise BundleError(f"project {slug} owned by unknown agent {owner!r}")

    # Anti-drift echo: OPERATIONS.md must be non-trivial and carry anti-drift checks.
    if "Anti-drift checks" not in files["OPERATIONS.md"]:
        raise BundleError("OPERATIONS.md is missing its 'Anti-drift checks' section")


def write_bundle(files: dict[str, str], output_dir: str | Path, *, force: bool = False) -> Path:
    """Atomically write the bundle directly into ``output_dir`` (R5/R6).

    ``--output <dir>`` means "write the bundle into this directory" — no slug
    subdirectory is appended.

    Raises:
        BundleError: if the destination is non-empty and ``force`` is not set.
    """
    dest = Path(output_dir)
    if dest.exists() and any(dest.iterdir()) and not force:
        raise BundleError(f"output directory {dest} is not empty; pass --force to overwrite")

    parent = dest.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=parent))
    try:
        for rel, content in files.items():
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return dest


def write_import_zip(bundle_dir: Path, *, force: bool = False) -> Path | None:
    """Write ``<bundle_dir>.zip`` beside a written bundle, for Paperclip's web import.

    The importer reads STORE and DEFLATE entries and refuses any entry that uses a data
    descriptor, which is what a file manager's "compress" command produces. Writing to a
    seekable file lets ``zipfile`` put sizes in the local headers instead. The entry times are
    fixed, so the zip depends on the bundle's contents alone.

    Args:
        bundle_dir: A bundle directory that has just been written.
        force: Replace an existing zip.

    Returns:
        The zip's path, or None when one is already there and ``force`` is not set. That file
        may hold an earlier bundle or something else, so it is left alone and the caller says so.
    """
    root = bundle_dir.resolve()
    archive = root.parent / f"{root.name}.zip"
    if archive.exists() and not force:
        return None
    handle, tmp_name = tempfile.mkstemp(dir=root.parent, suffix=".zip")
    os.close(handle)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zipped:
            for path in sorted(p for p in root.rglob("*") if p.is_file()):
                name = path.relative_to(root.parent).as_posix()
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zipped.writestr(info, path.read_bytes())
        tmp.chmod(0o644)
        os.replace(tmp, archive)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return archive


def build_and_write(
    brief: CompanyBrief,
    output_dir: str | Path,
    client: LLMClient,
    *,
    single_agent: bool = False,
    model: str | None = None,
    force: bool = False,
    progress: Callable[[str], None] | None = None,
    on_config: Callable[[CompanyConfig], None] | None = None,
) -> Path:
    """Generate, validate, and atomically write a bundle (full or single-agent).

    The bundle is written directly into ``output_dir`` (no slug subdirectory). The
    full bundle fans out concurrently; the single-agent bundle runs sequentially.
    Validation happens fully in memory before any file is written, so a failed
    generation or check leaves no valid bundle. On a validation failure the rejected
    bundle is dumped to ``<output_dir>-failed/`` for inspection (clearly marked, never
    importable) and the error is re-raised.

    ``progress`` is an optional callback invoked with a short status line at the start
    of each major stage; it defaults to silent so library callers stay quiet.
    ``on_config`` receives the validated config once the bundle is written — the CLI reads
    the planner's setting bindings from it (feature 031).
    """
    emit = progress or _noop_progress
    if single_agent:
        config = generate_bundle(brief, client, model=model, progress=progress)
    else:
        config = generate_bundle_full(brief, client, model=model, progress=progress)
    files = render_files(config, warn=emit)
    emit("→ Validating bundle...")
    try:
        validate_bundle(config, files)
    except BundleValidationError as exc:
        _dump_failed(files, output_dir, exc)
        raise
    dest = write_bundle(files, output_dir, force=force)
    if on_config is not None:
        on_config(config)
    return dest


def _dump_failed(
    files: dict[str, str], output_dir: str | Path, error: BundleValidationError
) -> Path:
    """Write a rejected bundle to ``<output_dir>-failed/`` for inspection.

    The dump is clearly named and carries a ``VALIDATION-ERRORS.txt`` banner, so it
    can never be mistaken for an importable bundle (Constitution II). Best-effort: a
    dump failure must not mask the original validation error.
    """
    failed = Path(f"{str(output_dir).rstrip('/')}-failed")
    try:
        if failed.exists():
            shutil.rmtree(failed)
        for rel, content in files.items():
            target = failed / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        (failed / "VALIDATION-ERRORS.txt").write_text(
            "REJECTED BUNDLE — written for inspection only.\n"
            "This bundle failed validation and is NOT importable. Do not import it.\n\n"
            f"{error}\n",
            encoding="utf-8",
        )
    except OSError:
        pass  # never let a dump failure hide the validation error
    return failed
