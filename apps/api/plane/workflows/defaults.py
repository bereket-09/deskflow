# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The Jira-style default workflow, derived from a project's current states."""

SIDE_WORDS = ("block", "hold", "waiting", "recurring")


def _is_side(state):
    name = state.name.lower()
    return state.group not in ("completed", "cancelled") and any(w in name for w in SIDE_WORDS)


def default_transitions(states):
    """Return transition dicts (model kwargs) for the To Do > In Progress > Review > QA > Done flow."""
    live = [s for s in states if s.group != "triage"]
    side = [s for s in live if _is_side(s)]
    main = [s for s in live if s not in side]

    start = [s for s in main if s.group in ("backlog", "unstarted")]
    done = [s for s in main if s.group == "completed"]
    started = [s for s in main if s.group == "started"]
    review = [s for s in started if "review" in s.name.lower()]
    qa = [s for s in started if any(w in s.name.lower() for w in ("qa", "test")) and s not in review]
    progress = [s for s in started if s not in review and s not in qa]
    # Prefer a state literally called "In Progress" as the working state
    progress.sort(key=lambda s: "progress" not in s.name.lower())

    # Each stage is a list: extra states of a stage share the neighbours of the first one
    stages = [start, progress, review, qa, done]
    stages = [g for g in stages if g]

    rows = []

    def add(frm, to, name, **extra):
        if frm is not None and frm.id == to.id:
            return
        row = {
            "from_state_id": str(frm.id) if frm else None,
            "to_state_id": str(to.id),
            "name": name,
            "conditions": {"roles": [], "only_assignee": False},
            "validators": {"require_fields": [], "require_checklist_complete": False},
            "post_functions": {"assign_to_me": False, "clear_assignee": False, "set_resolution": None},
        }
        for key, value in extra.items():
            row[key].update(value)
        rows.append(row)

    for a, b in zip(stages, stages[1:]):
        for src in a:
            for dst in b:
                if dst.group == "completed":
                    add(src, dst, "Done", post_functions={"set_resolution": "Done"})
                elif dst in progress:
                    add(src, dst, "Start progress", validators={"require_fields": ["assignee"]})
                elif dst in review:
                    add(src, dst, "Request review")
                elif dst in qa:
                    add(src, dst, "Ready for QA")
                else:
                    add(src, dst, dst.name)
    # Backwards moves
    for a, b in zip(stages, stages[1:]):
        for src in b:
            for dst in a:
                if src.group == "completed":
                    add(src, dst, "Reopen")
                else:
                    add(src, dst, "Send back")
    # Side states: reachable from anywhere, and back to the working states
    for s in side:
        label = "Block" if "block" in s.name.lower() else "Put on hold" if "hold" in s.name.lower() else s.name
        add(None, s, label)
        for dst in (start[:1] + progress[:1]):
            add(s, dst, f"Resume: {dst.name}")
    return rows
