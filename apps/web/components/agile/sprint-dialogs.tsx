/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { setToast } from "@plane/blocks/toast";
import type { TBacklogItem, TSprint, TSprintInput } from "@/services/agile.service";
import { addDays, errorText, formatPoints, fromLocalInput, pointsOf, toLocalInput } from "./utils";

const inputClass =
  "w-full rounded-md border border-subtle-1 bg-surface-1 px-2.5 py-1.5 text-body-sm-regular text-primary outline-none focus:border-accent-strong";
const labelClass = "mb-1 block text-caption-md-medium text-secondary";

const DURATIONS = [
  { value: "7", label: "1 week" },
  { value: "14", label: "2 weeks" },
  { value: "21", label: "3 weeks" },
  { value: "28", label: "4 weeks" },
  { value: "custom", label: "Custom" },
];

const nowLocal = () => toLocalInput(new Date().toISOString());

type FormProps = {
  mode: "start" | "edit";
  sprint: TSprint;
  isOpen: boolean;
  itemCount: number;
  onClose: () => void;
  onSubmit: (data: TSprintInput) => Promise<void>;
};

export function SprintFormDialog(props: FormProps) {
  const { mode, sprint, isOpen, itemCount, onClose, onSubmit } = props;
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [duration, setDuration] = useState("14");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    setName(sprint.name);
    setGoal(sprint.goal ?? "");
    setError("");
    const initialStart = toLocalInput(sprint.start_date) || nowLocal();
    setStart(initialStart);
    if (sprint.end_date) {
      setEnd(toLocalInput(sprint.end_date));
      setDuration("custom");
    } else {
      setEnd(addDays(initialStart, 14));
      setDuration("14");
    }
  }, [isOpen, sprint]);

  const changeDuration = (value: string) => {
    setDuration(value);
    if (value !== "custom" && start) setEnd(addDays(start, Number(value)));
  };
  const changeStart = (value: string) => {
    setStart(value);
    if (duration !== "custom" && value) setEnd(addDays(value, Number(duration)));
  };
  const changeEnd = (value: string) => {
    setEnd(value);
    setDuration("custom");
  };

  const invalid = useMemo(() => {
    if (!name.trim()) return "A sprint needs a name.";
    if (mode === "start" && (!start || !end)) return "Choose a start and end date.";
    if (start && end && new Date(end) < new Date(start)) return "The end date can't be before the start date.";
    return "";
  }, [end, mode, name, start]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (invalid) return setError(invalid);
    setSaving(true);
    try {
      await onSubmit({
        name: name.trim(),
        goal,
        start_date: fromLocalInput(start),
        end_date: fromLocalInput(end),
      });
      onClose();
    } catch (err) {
      setError(errorText(err, "Something went wrong."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={isOpen} disablePointerDismissal onOpenChange={(open) => !open && onClose()}>
      <DialogContent size="md">
        <form className="flex min-h-0 flex-1 flex-col" onSubmit={(event) => void submit(event)}>
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{mode === "start" ? `Start sprint: ${sprint.name}` : "Edit sprint"}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody>
              <div className="space-y-3">
                {mode === "start" && (
                  <p className="text-body-sm-regular text-secondary">
                    {itemCount} work item{itemCount === 1 ? "" : "s"} will be included in this sprint.
                  </p>
                )}
                <div>
                  <label className={labelClass} htmlFor="sprint-name">
                    Sprint name
                  </label>
                  <input
                    id="sprint-name"
                    className={inputClass}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    maxLength={255}
                    // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
                    autoFocus
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className={labelClass} htmlFor="sprint-duration">
                      Duration
                    </label>
                    <select
                      id="sprint-duration"
                      className={inputClass}
                      value={duration}
                      onChange={(e) => changeDuration(e.target.value)}
                    >
                      {DURATIONS.map((d) => (
                        <option key={d.value} value={d.value}>
                          {d.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div />
                  <div>
                    <label className={labelClass} htmlFor="sprint-start">
                      Start date
                    </label>
                    <input
                      id="sprint-start"
                      type="datetime-local"
                      className={inputClass}
                      value={start}
                      onChange={(e) => changeStart(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="sprint-end">
                      End date
                    </label>
                    <input
                      id="sprint-end"
                      type="datetime-local"
                      className={inputClass}
                      value={end}
                      min={start}
                      onChange={(e) => changeEnd(e.target.value)}
                    />
                  </div>
                </div>
                <div>
                  <label className={labelClass} htmlFor="sprint-goal">
                    Sprint goal
                  </label>
                  <textarea
                    id="sprint-goal"
                    className={`${inputClass} min-h-20 resize-y`}
                    value={goal}
                    onChange={(e) => setGoal(e.target.value)}
                  />
                </div>
                {error && <p className="text-body-sm-regular text-danger-primary">{error}</p>}
              </div>
            </DialogBody>
          </DialogMain>
          <DialogActions>
            <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              type="submit"
              loading={saving}
              label={mode === "start" ? "Start" : "Save"}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
}

type CompleteProps = {
  sprint: TSprint;
  items: TBacklogItem[];
  otherSprints: TSprint[];
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (moveOpenTo: string) => Promise<void>;
};

export function CompleteSprintDialog(props: CompleteProps) {
  const { sprint, items, otherSprints, isOpen, onClose, onSubmit } = props;
  const done = items.filter((i) => i.state.group === "completed" || i.state.group === "cancelled");
  const open = items.length - done.length;
  const defaultTarget = otherSprints.find((s) => s.status === "planned")?.id ?? "new";
  const [target, setTarget] = useState(defaultTarget);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (isOpen) setTarget(defaultTarget);
  }, [defaultTarget, isOpen]);

  const submit = async () => {
    setSaving(true);
    try {
      await onSubmit(target);
      onClose();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't complete the sprint",
        message: errorText(err, "Please try again."),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={isOpen} disablePointerDismissal onOpenChange={(next) => !next && onClose()}>
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>Complete {sprint.name}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody>
            <div className="space-y-3 text-body-sm-regular text-secondary">
              <ul className="list-disc space-y-1 pl-5">
                <li>
                  <strong className="text-primary">{done.length}</strong> work item{done.length === 1 ? "" : "s"} done
                  {done.length > 0 && ` (${formatPoints(pointsOf(done))} points)`}
                </li>
                <li>
                  <strong className="text-primary">{open}</strong> work item
                  {open === 1 ? "" : "s"} open
                </li>
              </ul>
              {open > 0 && (
                <div>
                  <label className={labelClass} htmlFor="sprint-move-open">
                    Move open work items to
                  </label>
                  <select
                    id="sprint-move-open"
                    className={inputClass}
                    value={target}
                    onChange={(e) => setTarget(e.target.value)}
                  >
                    {otherSprints.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                        {s.status === "active" ? " (active)" : ""}
                      </option>
                    ))}
                    <option value="new">New sprint</option>
                    <option value="backlog">Backlog</option>
                  </select>
                </div>
              )}
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={onClose} />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            loading={saving}
            label="Complete sprint"
            onClick={() => void submit()}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}
