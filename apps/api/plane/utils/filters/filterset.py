# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import copy
import uuid

from django.db import models
from django.db.models import Exists, OuterRef, Q
from django_filters import FilterSet, filters

from plane.db.models import Issue


class UUIDInFilter(filters.BaseInFilter, filters.UUIDFilter):
    pass


class CharInFilter(filters.BaseInFilter, filters.CharFilter):
    pass


class DateCSVRangeFilter(filters.BaseCSVFilter, filters.DateFilter):
    """Comma-separated date range ("YYYY-MM-DD,YYYY-MM-DD") for DateTimeField columns.

    Parses the CSV value the UI sends into a list of dates so it can be paired with a
    ``date__range`` lookup — comparing the date component, which makes both bounds
    inclusive whole days.
    """

    pass


class BaseFilterSet(FilterSet):
    @classmethod
    def get_filters(cls):
        """
        Get all filters for the filterset, including dynamically created __exact filters.
        """
        # Get the standard filters first
        filters = super().get_filters()

        # Add __exact versions for filters that have 'exact' lookup
        exact_filters = {}
        for filter_name, filter_obj in filters.items():
            if hasattr(filter_obj, "lookup_expr") and filter_obj.lookup_expr == "exact":
                exact_field_name = f"{filter_name}__exact"
                if exact_field_name not in filters:
                    # Copy the filter object as-is and assign it to the new name
                    exact_filters[exact_field_name] = copy.deepcopy(filter_obj)

        # Add the exact filters to the main filters dict
        filters.update(exact_filters)
        return filters

    def build_combined_q(self):
        """
        Build a combined Q object from all bound filters.

        For filters with custom methods, we call them and expect Q objects (or wrap
        QuerySets as subqueries for backward compatibility).
        For standard field filters, we build Q objects directly from field lookups.

        Returns:
            Q object representing all filter conditions combined.
        """
        # Ensure form validation has occurred
        self.errors

        combined_q = Q()

        # Handle case where cleaned_data might be None or empty
        if not self.form.cleaned_data:
            return combined_q

        # Only process filters that were actually provided in the request data
        # This avoids processing all declared filters with None/empty default values
        provided_filters = set(self.data.keys()) if self.data else set()

        for name, value in self.form.cleaned_data.items():
            # Skip filters that weren't provided in the request
            if name not in provided_filters:
                continue

            f = self.filters[name]

            # Build the Q object for this filter
            if f.method is not None:
                # Custom filter method - call it to get Q object
                res = f.filter(self.queryset, value)
                if isinstance(res, Q):
                    q_piece = res
                elif isinstance(res, models.QuerySet):
                    # Backward compatibility: wrap QuerySet as subquery
                    q_piece = Q(pk__in=res.values("pk"))
                else:
                    raise TypeError(
                        f"Filter method '{name}' must return Q object or QuerySet, got {type(res).__name__}"
                    )
            else:
                # Standard field filter - build Q object directly
                lookup = f"{f.field_name}__{f.lookup_expr}"
                q_piece = Q(**{lookup: value})

            # Apply exclude/include logic
            if getattr(f, "exclude", False):
                combined_q &= ~q_piece
            else:
                combined_q &= q_piece

        return combined_q

    def filter_queryset(self, queryset):
        """
        Override to use Q-based filtering for compatibility with DjangoFilterBackend.

        This allows the same filterset to work with both ComplexFilterBackend
        (which calls build_combined_q directly) and DjangoFilterBackend
        (which calls this method).
        """
        # Ensure form validation
        self.errors

        # Build combined Q and apply to queryset
        combined_q = self.build_combined_q()
        qs = queryset.filter(combined_q)

        # Apply distinct if any filter requires it (typically for many-to-many relations)
        for f in self.filters.values():
            if getattr(f, "distinct", False):
                return qs.distinct()

        return qs


class IssueFilterSet(BaseFilterSet):
    # Custom filter methods to handle soft delete exclusion for relations

    assignee_id = filters.UUIDFilter(method="filter_assignee_id")
    # Accepts user ids and "None" (no assignee), so "Unassigned" can be combined with people
    assignee_id__in = CharInFilter(method="filter_assignee_id_in", lookup_expr="in")

    cycle_id = filters.UUIDFilter(method="filter_cycle_id")
    cycle_id__in = UUIDInFilter(method="filter_cycle_id_in", lookup_expr="in")

    module_id = filters.UUIDFilter(method="filter_module_id")
    module_id__in = UUIDInFilter(method="filter_module_id_in", lookup_expr="in")

    mention_id = filters.UUIDFilter(method="filter_mention_id")
    mention_id__in = UUIDInFilter(method="filter_mention_id_in", lookup_expr="in")

    # Jira fields from plane.workitems
    type_id = filters.UUIDFilter(field_name="type_id")
    type_id__in = UUIDInFilter(field_name="type_id", lookup_expr="in")
    release_id__in = UUIDInFilter(method="filter_release_id_in", lookup_expr="in")
    component_id__in = UUIDInFilter(method="filter_component_id_in", lookup_expr="in")
    epic_id__in = UUIDInFilter(method="filter_epic_id_in", lookup_expr="in")
    # Quick search box: any of these words in the title, or the key (APP-12)
    search__in = CharInFilter(method="filter_search_in", lookup_expr="in")
    # Affects at least N customers (1 = "any"); see plane.support.services.impact
    affects_customers__in = CharInFilter(method="filter_affects_customers", lookup_expr="in")
    # Custom field choices as "<field id>:<option id or user id>"; several values are ORed
    # A saved JQL filter applied to the list in place (runs as the current user)
    saved_filter_id__in = UUIDInFilter(method="filter_saved_filter_id_in", lookup_expr="in")
    field_value__in = CharInFilter(method="filter_field_value_in", lookup_expr="in")

    label_id = filters.UUIDFilter(method="filter_label_id")
    label_id__in = UUIDInFilter(method="filter_label_id_in", lookup_expr="in")

    # Direct field lookups remain the same
    created_by_id = filters.UUIDFilter(field_name="created_by_id")
    created_by_id__in = UUIDInFilter(field_name="created_by_id", lookup_expr="in")

    is_archived = filters.BooleanFilter(method="filter_is_archived")

    state_group = filters.CharFilter(field_name="state__group")
    state_group__in = CharInFilter(field_name="state__group", lookup_expr="in")

    state_id = filters.UUIDFilter(field_name="state_id")
    state_id__in = UUIDInFilter(field_name="state_id", lookup_expr="in")

    project_id = filters.UUIDFilter(field_name="project_id")
    project_id__in = UUIDInFilter(field_name="project_id", lookup_expr="in")

    subscriber_id = filters.UUIDFilter(method="filter_subscriber_id")
    subscriber_id__in = UUIDInFilter(method="filter_subscriber_id_in", lookup_expr="in")

    # created_at / updated_at are DateTimeFields, but the UI sends a bare calendar
    # date (yyyy-MM-dd, e.g. {"created_at__exact": "2026-07-30"}). An `exact` lookup
    # coerces that to midnight, so the filter only matched rows stamped exactly
    # 00:00:00 and silently returned an empty list. Compare the date component
    # instead so "created on <date>" means the whole day.
    # NOTE: `__date` is evaluated in the active timezone, which TimezoneMixin sets
    # from the user's profile (user_timezone) — not the browser's timezone. A user
    # whose profile timezone differs from their browser can still see off-by-one-day
    # results; that mismatch is tracked separately.
    # The same applies to ranges: the UI sends "YYYY-MM-DD,YYYY-MM-DD", and a plain
    # `range` on a DateTimeField turns the upper bound into that day's midnight, which
    # silently dropped every row created during the final day of the range.
    created_at = filters.DateFilter(field_name="created_at", lookup_expr="date")
    created_at__exact = filters.DateFilter(field_name="created_at", lookup_expr="date")
    created_at__range = DateCSVRangeFilter(field_name="created_at", lookup_expr="date__range")

    updated_at = filters.DateFilter(field_name="updated_at", lookup_expr="date")
    updated_at__exact = filters.DateFilter(field_name="updated_at", lookup_expr="date")
    updated_at__range = DateCSVRangeFilter(field_name="updated_at", lookup_expr="date__range")

    class Meta:
        model = Issue
        fields = {
            "start_date": ["exact", "range"],
            "target_date": ["exact", "range"],
            "created_at": ["exact", "range"],
            "updated_at": ["exact", "range"],
            "is_draft": ["exact"],
            "priority": ["exact", "in"],
        }

    def filter_is_archived(self, queryset, name, value):
        """
        Convenience filter: archived=true -> archived_at is not null,
        archived=false -> archived_at is null
        """
        if value in (True, "true", "True", 1, "1"):
            return Q(archived_at__isnull=False)
        if value in (False, "false", "False", 0, "0"):
            return Q(archived_at__isnull=True)
        return Q()  # No filter

    # Filter methods with soft delete exclusion for relations

    def filter_assignee_id(self, queryset, name, value):
        """Filter by assignee ID, excluding soft deleted users"""
        return Q(
            issue_assignee__assignee_id=value,
            issue_assignee__deleted_at__isnull=True,
        )

    def filter_assignee_id_in(self, queryset, name, value):
        """Filter by assignee IDs (in), excluding soft deleted users. "None" matches unassigned items."""
        from plane.db.models import IssueAssignee

        ids, unassigned = [], False
        for item in value:
            if str(item).strip().lower() in ("none", "null"):
                unassigned = True
                continue
            try:
                ids.append(uuid.UUID(str(item)))
            except ValueError:
                continue  # not a user id: matches nothing
        condition = Q(pk__in=[])
        if ids:
            condition |= Q(issue_assignee__assignee_id__in=ids, issue_assignee__deleted_at__isnull=True)
        if unassigned:
            condition |= ~Q(Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)))
        return condition

    def filter_cycle_id(self, queryset, name, value):
        """Filter by cycle ID, excluding soft deleted cycles"""
        return Q(
            issue_cycle__cycle_id=value,
            issue_cycle__deleted_at__isnull=True,
        )

    def filter_cycle_id_in(self, queryset, name, value):
        """Filter by cycle IDs (in), excluding soft deleted cycles"""
        return Q(
            issue_cycle__cycle_id__in=value,
            issue_cycle__deleted_at__isnull=True,
        )

    def filter_module_id(self, queryset, name, value):
        """Filter by module ID, excluding soft deleted modules"""
        return Q(
            issue_module__module_id=value,
            issue_module__deleted_at__isnull=True,
        )

    def filter_module_id_in(self, queryset, name, value):
        """Filter by module IDs (in), excluding soft deleted modules"""
        return Q(
            issue_module__module_id__in=value,
            issue_module__deleted_at__isnull=True,
        )

    def filter_mention_id(self, queryset, name, value):
        """Filter by mention ID, excluding soft deleted users"""
        return Q(
            issue_mention__mention_id=value,
            issue_mention__deleted_at__isnull=True,
        )

    def filter_mention_id_in(self, queryset, name, value):
        """Filter by mention IDs (in), excluding soft deleted users"""
        return Q(
            issue_mention__mention_id__in=value,
            issue_mention__deleted_at__isnull=True,
        )

    def filter_label_id(self, queryset, name, value):
        """Filter by label ID, excluding soft deleted labels"""
        return Q(
            label_issue__label_id=value,
            label_issue__deleted_at__isnull=True,
        )

    def filter_affects_customers(self, queryset, name, value):
        from plane.support.services.impact import customer_count_expression

        try:
            minimum = max(min(int(v) for v in value), 1)
        except (TypeError, ValueError):
            return Q(pk__in=[])
        ids = Issue.objects.annotate(_customers=customer_count_expression()).filter(_customers__gte=minimum).values("pk")
        return Q(pk__in=ids)

    def filter_release_id_in(self, queryset, name, value):
        """Items whose fix version is one of these releases"""
        from plane.workitems.models import IssueRelease

        return Q(
            Exists(
                IssueRelease.objects.filter(
                    issue_id=OuterRef("pk"), version_id__in=value, kind="fix", deleted_at__isnull=True
                )
            )
        )

    def filter_search_in(self, queryset, name, value):
        """Title contains the text, or the key matches (APP-12 or just 12)"""
        q = Q()
        for raw in value:
            text = str(raw).strip()
            if not text:
                continue
            q |= Q(name__icontains=text)
            tail = text.rsplit("-", 1)[-1]
            if tail.isdigit():
                q |= Q(sequence_id=int(tail)) if text.isdigit() else Q(
                    sequence_id=int(tail), project__identifier__iexact=text.rsplit("-", 1)[0]
                )
        return q

    def filter_saved_filter_id_in(self, queryset, name, value):
        """Items that match any of the saved JQL filters the current user can see"""
        from crum import get_current_user
        from django.db.models import Q as _Q
        from django.utils import timezone

        from plane.db.models import ProjectMember
        from plane.jql.compiler import compile_jql
        from plane.jql.errors import JqlError
        from plane.jql.models import SavedFilter

        user = get_current_user()
        if user is None or not getattr(user, "is_authenticated", False):
            return _Q(pk__in=[])
        project_ids = list(
            ProjectMember.objects.filter(member=user, is_active=True, role__gte=15).values_list("project_id", flat=True)
        )
        q = _Q()
        for saved in SavedFilter.objects.filter(pk__in=value).filter(
            _Q(owner=user) | _Q(shared=SavedFilter.WORKSPACE) | _Q(shared=SavedFilter.PROJECT, project_id__in=project_ids)
        ):
            try:
                compiled = compile_jql(
                    saved.jql,
                    saved.workspace,
                    user,
                    now=timezone.now(),
                    tz=timezone.get_current_timezone(),
                    visible_project_ids=project_ids,
                )
            except JqlError:
                continue
            q |= _Q(pk__in=compiled.queryset.order_by().values("pk"))
        return q if q else _Q(pk__in=[])

    @staticmethod
    def _date_choice(choice):
        """'before:2026-05-01' / 'after:2026-05-01' (both inclusive) / 'between:2026-05-01..2026-05-31' on a date field.
        Dates are stored as ISO text, which compares in date order."""
        import datetime

        kind, _, rest = choice.partition(":")
        try:
            if kind == "between":
                start, _, end = rest.partition("..")
                start, end = datetime.date.fromisoformat(start).isoformat(), datetime.date.fromisoformat(end).isoformat()
                return Q(value__gte=start, value__lte=end)
            day = datetime.date.fromisoformat(rest).isoformat()
        except ValueError:
            return None
        if kind == "before":
            return Q(value__lte=day)
        if kind == "after":
            return Q(value__gte=day)
        return None

    def filter_field_value_in(self, queryset, name, value):
        """Items whose custom field holds one of the chosen options / people (select, multi-select, user) or a date in range"""
        from plane.workitems.models import CustomFieldValue

        q = Q()
        for raw in value:
            field_id, _, choice = str(raw).partition(":")
            try:
                field_id = uuid.UUID(field_id)
            except ValueError:
                continue
            if not choice:
                continue
            date_q = self._date_choice(choice)
            if choice.partition(":")[0] in ("before", "after", "between"):
                if date_q is None:
                    continue
            else:
                date_q = Q(value=choice) | Q(value__contains=[choice])
            q |= Q(
                Exists(
                    CustomFieldValue.objects.filter(
                        date_q,
                        issue_id=OuterRef("pk"),
                        field_id=field_id,
                        deleted_at__isnull=True,
                    )
                )
            )
        # nothing usable was chosen: match nothing rather than everything
        return q if q else Q(pk__in=[])

    def filter_epic_id_in(self, queryset, name, value):
        """Items under these epics: their children and the children's sub-tasks (Jira 'Epic Link')"""
        return Q(parent_id__in=value) | Q(parent__parent_id__in=value)

    def filter_component_id_in(self, queryset, name, value):
        from plane.workitems.models import IssueComponent

        return Q(
            Exists(IssueComponent.objects.filter(issue_id=OuterRef("pk"), component_id__in=value, deleted_at__isnull=True))
        )

    def filter_label_id_in(self, queryset, name, value):
        """Filter by label IDs (in), excluding soft deleted labels"""
        return Q(
            label_issue__label_id__in=value,
            label_issue__deleted_at__isnull=True,
        )

    def filter_subscriber_id(self, queryset, name, value):
        """Filter by subscriber ID, excluding soft deleted users"""
        return Q(
            issue_subscribers__subscriber_id=value,
            issue_subscribers__deleted_at__isnull=True,
        )

    def filter_subscriber_id_in(self, queryset, name, value):
        """Filter by subscriber IDs (in), excluding soft deleted users"""
        return Q(
            issue_subscribers__subscriber_id__in=value,
            issue_subscribers__deleted_at__isnull=True,
        )
