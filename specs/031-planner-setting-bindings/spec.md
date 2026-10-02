# Feature Specification: The planner records which agents each stated setting means

**Feature Branch**: `031-planner-setting-bindings`

**Created**: 2026-10-02

**Status**: Draft

**Input**: User description: "A brief that leaves the org design open cannot reliably name agents in sections 10 and 12, because the planner invents the names. Have the planner record, for each stated setting line, which of its agents the line means; keep exact names as a guardrail; print every binding; keep the settings check verifying that the values landed."

## Context

Feature 029 made every section 10/12 line land or be reported, matching agents by name. A brief
written before the org exists cannot name agents reliably: "Writing and editing → stronger model"
names no agent, and "Editor →" is ambiguous when the planner calls the CEO `managing-editor`.
The planner is the one step that both reads the operator's intent and invents the roles.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Settings written in the operator's words reach the right agents (Priority: P1)

An operator states "Writing and editing → stronger model" without knowing the role names. The
planner binds the line to the writer and editor it created, and both land on the top tier.

**Independent Test**: A fixed planner reply binding the line to two agents; the rendered
`.paperclip.yaml` carries the top-tier model for both, and no "names no agent" is reported.

**Acceptance Scenarios**:

1. **Given** a line no agent name matches, **When** the planner binds it to agents, **Then** the
   setting lands on exactly those agents.
2. **Given** a line the planner binds to no agent with a reason, **Then** nothing is set and the line
   fails the run with the planner's reason.
3. **Given** a line the planner leaves unbound, **Then** it resolves by name, as in feature 029.

### User Story 2 - Exact names are never overruled by judgement (Priority: P1)

**Acceptance Scenarios**:

1. **Given** "CEO → balanced", **When** the planner's binding omits the CEO, **Then** the planner is
   asked again with the reason, and a plan whose binding still omits it fails.
2. **Given** a binding naming a slug not in the plan, a line id not offered, or one id twice, **Then**
   the planner is asked again with the reason.

### User Story 3 - Every binding is visible (Priority: P1)

**Acceptance Scenarios**:

1. **Given** a completed run, **Then** `generate` prints one line per stated setting: its id, the
   brief line, the agents it reached (or why none), and whether the planner bound it or it was
   matched by name.

### Edge Cases

- A brief with no section 10/12 settings: the planner prompt and call are unchanged.
- Section 10 notes (no arrow) are not offered for binding.
- The single-agent path offers no lines; lines resolve by name to the one agent.
- The planner never creates or renames an agent because of a setting line (prompt rule).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Each section 10 setting line and each section 12 line MUST get a stable id (`10.n`,
  `12.n`, n its position in the section's list), offered to the planner with the line text.
- **FR-002**: The planner's reply MUST be able to carry `setting_bindings`: per id, a list of agent
  slugs from the same plan and, when the list is empty, a reason.
- **FR-003**: A reply MUST be re-sampled, with the reason fed back, when a binding names an unknown
  id or slug, binds an id twice, is empty without a reason, or omits an agent the line names
  exactly (slug, title, name, role or explicit group).
- **FR-004**: A bound line MUST reach exactly its bound agents in the render and in the
  settings-coverage check; an empty binding MUST be a failing `no-agent` finding carrying the
  planner's reason; an unbound line MUST resolve by name as in feature 029.
- **FR-005**: `generate` MUST print every stated setting line's binding and its source.
- **FR-006**: The settings check MUST still read landed values from the written files only.
- **FR-007**: A bundle whose brief states no setting lines MUST be byte-identical to today.

## Success Criteria *(mandatory)*

- **SC-001**: On a brief whose org is open, every stated setting line either reaches agents the
  operator recognises as meant, or fails the run naming the line.
- **SC-002**: No binding can drop an exactly-named agent.
- **SC-003**: Every run prints the binding of every stated setting line.
- **SC-004**: All parity baselines are byte-identical; the unit suite needs no API call.

## Assumptions

- Binding quality on a real brief is judged by the operator on a paid run; unit tests fix the
  planner's reply.
- An unbound line falling back to names (rather than re-sampling) keeps planners that ignore the
  field no worse than feature 029, and the printed source makes it visible.
