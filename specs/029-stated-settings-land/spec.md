# Feature Specification: Stated settings land or are reported

**Feature Branch**: `029-stated-settings-land`

**Created**: 2026-10-02

**Status**: Draft

**Input**: User description: "A brief's section 10 (adapter preferences) and section 12 (run-policy overrides) state per-agent settings; today some never reach `.paperclip.yaml` and nothing reports it. Make every stated setting either land or be reported, match agents by role as well as slug and title, decide role-group phrasing, correct the template's section 10 guidance, and add a post-generation settings-coverage check that fails the run when a stated setting did not land."

## Context

A full generation run against a real brief showed that per-agent settings stated in the brief can
vanish without a word:

- **Adapter preference lines are discarded before matching.** A section 10 line is considered only
  if it contains the literal word `opus` or `sonnet`. A line saying "→ the stronger model", or one
  naming an adapter type such as codex, is skipped *before* any agent matching, so even the existing
  "matched no agent" warning cannot fire. Nothing is reported.
- **Agent references ignore the agent's role.** An agent is matched by slug, title and name only. A
  CEO whose slug and title are something else (for example `managing-editor`, "Managing Editor") is
  unreachable as "CEO", so a run-policy line `CEO: max concurrent 1` warns that it "names no agent"
  although the bundle carries an agent with `role: ceo`. Adapter preferences use the same matcher and
  have the same gap.
- **The template's own examples do not work.** Section 10's example `All engineers → codexlocal`
  matches no agent titled "Engineer" (plural against singular), and `CEO → claudelocal opus` has the
  role gap above.
- **The template describes defaults the tool does not implement.** Section 10's "default mapping"
  promises codex, hermes and opencode adapters for various roles and names superseded model
  versions. The tool puts every agent on `claude_local`: the org root on the top-tier model and every
  other agent on the balanced model. An operator reading the template is led to write lines for
  settings the tool never carries.

The run-policy side already warns when a reference matches no agent; the adapter side does not. Both
warnings, where they exist, are emitted from the same code that decides what to carry, so a defect in
that code silences its own report.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A stated adapter preference lands or is reported (Priority: P1)

An operator writes adapter preferences in section 10 using the tier vocabulary the template
documents ("top tier", "stronger", "balanced", or a model family name) and, where wanted, the codex
adapter type. After generation, each named agent carries the stated model tier or adapter type in
`.paperclip.yaml`. Any line the tool does not carry — because it names no agent, names an adapter
type the tool cannot carry, or states no recognisable setting — is reported with the reason.

**Why this priority**: This is the silent drop with the largest consequence: the operator's
explicit choice of model for the work they consider most important was replaced by a default, and
the budget allocation followed the default.

**Independent Test**: Parse a sanitised fixture brief whose section 10 states tier and adapter-type
preferences against a fixed fixture org; assert each matched agent's rendered adapter block and
assert the exact set of reported lines and reasons. No generation call is made.

**Acceptance Scenarios**:

1. **Given** an org with agents `writer` ("Staff Writer") and `editor` ("Copy Editor"), **When**
   section 10 states `writer, editor → stronger model`, **Then** both agents carry the top-tier model
   and no line is reported.
2. **Given** an org with an agent `illustrator` ("Cover Illustrator"), **When** section 10 states
   `illustrator → codexlocal`, **Then** that agent carries adapter type `codex_local` with the codex
   model, and no line is reported.
3. **Given** any org, **When** section 10 states `Writing and editing → stronger model` and no agent
   reference is a whole word of that line, **Then** no agent changes and the line is reported as
   matching no agent, listing the available agent references.
4. **Given** any org, **When** a setting line (one with an arrow) names Manifest routing, states no
   recognisable tier or adapter type, names opencode without a provider/model id, or contradicts
   itself, **Then** the brief is rejected before generation with a message naming the
   line and the vocabulary that is carried.
5. **Given** any org, **When** a line has no arrow (a free-text note, for example about a provider
   subscription — even one that mentions an adapter type), **Then** no agent changes and the line is
   reported as a note the tool does not carry — reported, not rejected, because the template invites
   free notes.

---

### User Story 2 - Agents can be named by role (Priority: P1)

An operator names the org root as "CEO" in section 10 or section 12, whatever slug and title the
planner gave it. The reference resolves to the agent whose Paperclip role is `ceo`.

**Why this priority**: The operator cannot know the slug the planner will invent; the role is the one
identity they can rely on, and its absence produced a false "names no agent" warning.

**Independent Test**: A fixture org whose root is `managing-editor` with role `ceo`; assert that
`CEO: max concurrent 1` and `CEO → top tier` both resolve to it.

**Acceptance Scenarios**:

1. **Given** a root agent `managing-editor` with role `ceo`, **When** section 12 states `CEO: max
   concurrent 1`, **Then** that agent's run policy carries it and no "names no agent" warning is
   emitted.
2. **Given** the same org, **When** section 10 states `CEO → balanced`, **Then** that agent carries
   the balanced model.
3. **Given** an agent with no role set, **When** a reference names a role, **Then** that agent is
   not matched by role (matching by slug, title or name is unaffected).

---

### User Story 3 - The run fails loudly when a stated setting did not land (Priority: P1)

After the bundle is written, a settings-coverage check reads the rendered bundle — not the
resolution the generator computed — and compares it with every adapter preference and run-policy
override the brief states. Any stated setting that is absent from, or different in, the rendered
`.paperclip.yaml` is reported, and `generate` exits non-zero. The bundle stays on disk for inspection.

**Why this priority**: The warnings that exist today come from the code that decides what to carry,
so a defect in that code is invisible. A check that reads the output independently is what makes "it
landed" a verified statement rather than an assumption.

**Independent Test**: Render a fixture bundle, then corrupt one agent's model or run-policy value in
the rendered `.paperclip.yaml`; the check reports exactly that line and the command's exit status is
non-zero. With the rendered file intact, the check reports nothing.

**Acceptance Scenarios**:

1. **Given** a rendered bundle where every stated setting landed, **When** the check runs, **Then** it
   reports nothing and the run exits zero.
2. **Given** a rendered bundle in which a stated agent's model differs from the stated tier,
   **When** the check runs, **Then** it reports the brief line, the agent and the expected and found
   values, and `generate` exits non-zero after writing the bundle.
3. **Given** a stated reference that matched no agent, **When** the check runs, **Then** the line is
   reported as not landed and the run exits non-zero.
4. **Given** a free-text section 10 line stating no setting, **When** the check runs, **Then** it is
   reported as informational and does not affect the exit status.

---

### User Story 4 - The template tells the truth about section 10 (Priority: P2)

The operator reads section 10 of the brief template and learns what the tool actually does by
default, which settings it carries, how to name agents, and what it reports.

**Why this priority**: The false default mapping is what led the operator to write lines the tool
cannot carry; correcting it prevents the problem rather than only reporting it.

**Independent Test**: The template's section 10 and section 12 examples, run through the parser
against a fixture org containing the roles they name, all resolve with nothing reported.

**Acceptance Scenarios**:

1. **Given** the updated template, **When** its section 10 example lines are parsed against a fixture
   org containing the agents they name, **Then** every example line lands.
2. **Given** the updated template, **Then** section 10 contains no adapter type or model version the
   tool does not emit, and section 12's "the same way as adapter preferences" describes the same
   matching rules.

### Edge Cases

- A reference that names an agent exactly resolves to it; where one agent's reference is nested in
  another's (`analyst` vs `senior-analyst`), only the most specific is taken, as today.
- A reference naming no agent exactly (`writer`) resolves to the one agent whose reference contains
  it as a whole word (`staff-writer`). If several agents contain it (`editor` in both `copy-editor`
  and `managing-editor`), nothing changes and the line is reported as ambiguous, naming the
  candidates — it never fans out silently.
- A group is stated explicitly with `all`/`every` (`All engineers`): it matches every agent whose
  reference contains the singular noun as a whole word. A trailing plural `s` is recognised only in
  this quantified form; no other inflection is recognised (`writing` never matches `writer`).
- A line naming two different tiers, or a Claude tier together with a non-Claude adapter, is
  rejected before generation as contradictory.
- Two lines setting different models for the same agent: the later line wins, consistent with
  run-policy overrides, and the earlier line is reported as overridden rather than as landed.
- A brief with no section 10 and no section 12 content produces byte-identical output to today and
  the check reports nothing.
- The single-agent path: the one agent is the root with role `ceo`; the same rules apply.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Agent references in section 10 and section 12 MUST be matched against each agent's
  slug, title, name and Paperclip role, by the same rules in both sections.
- **FR-002**: Matching MUST be whole-word (hyphen-delimited after normalisation) and MUST NOT apply
  stemming, synonyms or gerund-to-agent-noun conversion. A reference resolves, in order: to the
  agents it names exactly (most specific kept); otherwise to the single agent containing it as a
  whole word; otherwise it is reported as ambiguous (several candidates) or as matching no agent. An
  explicit `all`/`every` group matches every agent containing the (singular) noun; this is the only
  place a trailing plural `s` is recognised.
- **FR-003**: A section 10 line MAY name several agent references, separated by commas or "and";
  each resolves independently. Text that names an agent exactly as a whole (for example a title
  containing "and") is not split.
- **FR-003a**: A section 10 line is a *setting* only if it has an arrow (`→`, `->` or `=>`): agent
  references on the left, the setting on the right. A line without an arrow is a free-text note.
- **FR-004**: A section 10 setting MUST be read for a model tier using the vocabulary: top tier
  (`top tier`, `top-tier`, `stronger`, `strongest`, `opus`) and balanced (`balanced`, `sonnet`).
- **FR-005**: A section 10 setting naming the codex adapter MUST set the codex worker kind with its
  model. One naming the Hermes adapter MUST set `hermes_local`, with a stated provider/model id as
  its model or, with none, no model (the adapter's own default). One naming the OpenCode adapter
  MUST set `opencode_local` with the stated provider/model id.
- **FR-006**: A section 10 setting naming Manifest routing, stating no recognisable tier or adapter
  type, naming two tiers or two adapters, combining a Claude tier with a non-Claude adapter, giving
  a provider/model id to an adapter that does not take one, or naming OpenCode without a
  provider/model id MUST be rejected at brief validation, before any
  generation call, with a message naming the carried vocabulary. Naming the Claude adapter
  (`claudelocal`) is accepted and carries the default type.
- **FR-007**: Every section 10 or 12 line that is not carried MUST be reported with exactly one
  reason: *matched no agent* (listing the available agent references), *ambiguous* (listing the
  candidates), *overridden by a later line*, or *a note the tool does not carry*.
- **FR-008**: After the bundle is written, a settings-coverage check MUST compare each stated
  section 10 and section 12 setting with the rendered `.paperclip.yaml`, identifying agents from the
  rendered bundle's files rather than from the generator's in-memory resolution.
- **FR-009**: When any stated adapter or run-policy setting did not land, `generate` MUST exit
  non-zero after writing the bundle and MUST say which lines did not land and why. A line stating no
  setting is reported but MUST NOT affect the exit status.
- **FR-010**: The check MUST be able to fail: a test MUST corrupt a rendered value and observe the
  report and the non-zero exit.
- **FR-011**: The check's findings MUST carry a severity (fail or warn) so that a later kind of
  stated setting (cadence, spec 030) can join as warn-only without changing the existing kinds.
- **FR-012**: The brief template's section 10 MUST describe the actual defaults (every agent on
  `claude_local`; org root on the top tier; others balanced), the carried settings, the matching
  rules, and what is reported or rejected; it MUST NOT name model versions.
- **FR-013**: A brief with no section 10 and no section 12 content MUST produce byte-identical bundle
  output to the pre-change tool on every existing parity baseline.

### Key Entities

- **Stated setting**: one brief line from section 10 or 12, its agent references and the values it
  states (model tier, adapter type, turns cap, concurrency cap, heartbeat).
- **Settings finding**: one stated setting that did not land, with the line, the agent(s), the
  expected and found values or the reason, and a severity.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the sanitised fixture brief reproducing the original run, 100% of stated adapter
  preferences and run-policy overrides either land in `.paperclip.yaml` or are reported; zero are
  dropped without a report.
- **SC-002**: Every example line in the template's sections 10 and 12 lands against a fixture org
  containing the agents it names.
- **SC-003**: Corrupting any single stated value in a rendered fixture bundle produces exactly one
  finding naming that line and a non-zero exit, in 100% of the corruption cases tested.
- **SC-004**: All existing parity baselines for briefs without section 10/12 content remain
  byte-identical.
- **SC-005**: No paid generation run is needed to verify any criterion above.

## Assumptions

- The org root is the only agent the generator assigns a Paperclip role (`ceo`); others have none.
  Role matching therefore resolves "CEO" today and extends unchanged if more roles are emitted later.
- Hermes and OpenCode are registered built-in adapters the importer accepts with no
  `adapter.config.env`; their credentials are host configuration, like Claude's. They are carried
  when stated. Manifest routing is instance provider configuration and is not carried. This is a
  source-read of the importer at Paperclip `v2026.916.0`, not yet confirmed against a live
  instance.
- Rejecting an uncarriable adapter type at brief validation is preferred to reporting it after
  generation, because it can be known before any paid call is made.
- Budget weighting (spec 031), cadence (spec 030) and canon wording are separate features; this
  feature changes no budget or routine value.
- The sanitised fixture brief contains no real company name, people, or internal detail from the
  brief that exposed these defects.
