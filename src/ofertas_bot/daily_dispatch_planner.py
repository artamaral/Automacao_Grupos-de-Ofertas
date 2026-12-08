from __future__ import annotations

import tomllib
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from ofertas_bot.productcatid_catalog import ProductCategoryQuota


class DispatchPlanningError(ValueError):
    """Raised when a daily dispatch plan cannot satisfy its contract."""


@dataclass(frozen=True)
class DispatchCandidate:
    profile: str
    marketplace: str
    stable_key: str
    item_id: int
    primary_subniche: str
    commercial_score: Decimal
    sales_count: int
    rating: Decimal | None
    product_cat_id: int | None = None
    selection_mode: str | None = "productCatId"
    product_name: str | None = None
    offer_link: str | None = None
    image_url: str | None = None
    price: Decimal | None = None
    reference_price: Decimal | None = None
    score_reasons: tuple[str, ...] = ()
    rank_profile: int | None = None
    rank_subniche: int | None = None
    refresh_status: str | None = None
    last_checked_at: datetime | None = None
    latest_snapshot_id: int | None = None


@dataclass(frozen=True)
class DailyPlanningPolicy:
    profile: str
    marketplace: str
    items_per_window: int
    schedule_hours: tuple[int, ...]
    daily_total_items: int
    rotation_items_per_day: int
    max_items_per_subniche_per_window: int
    fixed_daily_quotas: dict[str, int]
    weekly_rotation_quotas: dict[str, int]
    supplemental_daily_quotas: dict[str, int] = field(default_factory=dict)
    publication_groups: dict[str, tuple[str, ...]] = field(default_factory=dict)
    excluded_subniches: tuple[str, ...] = ()
    window_family_quotas: tuple[WindowFamilyQuota, ...] = ()


@dataclass(frozen=True)
class WindowFamilyQuota:
    family: str
    subniches: tuple[str, ...]
    items_per_window: int


@dataclass(frozen=True)
class PlannedDispatch:
    candidate: DispatchCandidate
    selection_bucket: str
    selection_reason: str
    planned_date: date
    planned_hour: int
    slot_sequence: int
    daily_sequence: int


def load_daily_planning_policy(
    path: Path,
    *,
    profile: str = "feminino",
    marketplace: str = "shopee",
) -> DailyPlanningPolicy:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    for item in raw.get("policies", []):
        if item.get("slug") != profile or item.get("planning_mode") != "daily_persisted":
            continue
        fixed = _quota_map(item.get("fixed_daily_quotas"), "fixed_daily_quotas")
        rotation = _quota_map(
            item.get("weekly_rotation_quotas"), "weekly_rotation_quotas"
        )
        supplemental = _quota_map(
            item.get("supplemental_daily_quotas", []),
            "supplemental_daily_quotas",
            allow_empty=True,
        )
        publication_groups = _publication_group_map(item.get("publication_groups"))
        excluded_subniches = _string_tuple(
            item.get("excluded_subniches"),
            "excluded_subniches",
        )
        window_family_quotas = _window_family_quotas(item.get("window_family_quotas"))
        policy = DailyPlanningPolicy(
            profile=profile,
            marketplace=marketplace,
            items_per_window=int(item["total_items"]),
            schedule_hours=tuple(int(hour) for hour in item["schedule_hours"]),
            daily_total_items=int(item["daily_total_items"]),
            rotation_items_per_day=int(item["rotation_items_per_day"]),
            max_items_per_subniche_per_window=int(
                item["max_items_per_subniche_per_window"]
            ),
            fixed_daily_quotas=fixed,
            weekly_rotation_quotas=rotation,
            supplemental_daily_quotas=supplemental,
            publication_groups=publication_groups,
            excluded_subniches=excluded_subniches,
            window_family_quotas=window_family_quotas,
        )
        validate_daily_planning_policy(policy)
        return policy
    raise DispatchPlanningError(f"daily persisted policy not found: {profile}")


def validate_daily_planning_policy(policy: DailyPlanningPolicy) -> None:
    if len(set(policy.schedule_hours)) != len(policy.schedule_hours):
        raise DispatchPlanningError("schedule_hours must be unique")
    if any(hour < 0 or hour > 23 for hour in policy.schedule_hours):
        raise DispatchPlanningError("schedule_hours must be between 0 and 23")
    if policy.items_per_window * len(policy.schedule_hours) != policy.daily_total_items:
        raise DispatchPlanningError("daily total must match windows times items per window")
    fixed_total = sum(policy.fixed_daily_quotas.values())
    supplemental_total = sum(policy.supplemental_daily_quotas.values())
    if (
        fixed_total + policy.rotation_items_per_day + supplemental_total
        != policy.daily_total_items
    ):
        raise DispatchPlanningError("fixed and rotation daily quotas must match daily total")
    if sum(policy.weekly_rotation_quotas.values()) != policy.rotation_items_per_day * 7:
        raise DispatchPlanningError("weekly rotation quota must fill seven daily rotations")
    if set(policy.fixed_daily_quotas) & set(policy.weekly_rotation_quotas):
        raise DispatchPlanningError("fixed and rotation subniches must be disjoint")
    if (
        set(policy.supplemental_daily_quotas)
        & (set(policy.fixed_daily_quotas) | set(policy.weekly_rotation_quotas))
    ):
        raise DispatchPlanningError("supplemental subniches must be disjoint from base quotas")
    if supplemental_total:
        if supplemental_total % len(policy.schedule_hours) != 0:
            raise DispatchPlanningError(
                "supplemental daily quotas must divide evenly across schedule windows"
            )
    if policy.max_items_per_subniche_per_window <= 0:
        raise DispatchPlanningError("window subniche cap must be positive")
    for key, subniches in policy.publication_groups.items():
        if not key or not subniches:
            raise DispatchPlanningError(f"invalid publication group: {key}")
        if set(subniches) & set(policy.excluded_subniches):
            raise DispatchPlanningError(f"publication group includes excluded subniche: {key}")
    family_subniches: set[str] = set()
    for quota in policy.window_family_quotas:
        if quota.items_per_window <= 0 or quota.items_per_window > policy.items_per_window:
            raise DispatchPlanningError(f"invalid window family quota: {quota.family}")
        if family_subniches & set(quota.subniches):
            raise DispatchPlanningError(
                f"window family quota overlaps subniches: {quota.family}"
            )
        if set(quota.subniches) & set(policy.excluded_subniches):
            raise DispatchPlanningError(
                f"window family quota includes excluded subniche: {quota.family}"
            )
        family_subniches.update(quota.subniches)


def weekly_rotation_daily_quotas(
    policy: DailyPlanningPolicy,
    *,
    planned_date: date,
) -> dict[str, int]:
    day_index = planned_date.weekday()
    weekly_matrix: dict[str, list[int]] = {}
    day_loads = [0] * 7
    for subniche, weekly_items in policy.weekly_rotation_quotas.items():
        base, remainder = divmod(weekly_items, 7)
        weekly_matrix[subniche] = [base] * 7
        day_loads = [load + base for load in day_loads]
        offset = _stable_offset(subniche) % 7
        used_days: set[int] = set()
        for _ in range(remainder):
            selected_day = min(
                (day for day in range(7) if day not in used_days),
                key=lambda day: (day_loads[day], (day - offset) % 7),
            )
            weekly_matrix[subniche][selected_day] += 1
            day_loads[selected_day] += 1
            used_days.add(selected_day)
    quotas = {subniche: days[day_index] for subniche, days in weekly_matrix.items()}
    if sum(quotas.values()) != policy.rotation_items_per_day:
        raise DispatchPlanningError("daily rotation allocation does not match reserved slots")
    return quotas


def plan_daily_dispatches(
    candidates: list[DispatchCandidate],
    *,
    policy: DailyPlanningPolicy,
    planned_date: date,
) -> list[PlannedDispatch]:
    validate_daily_planning_policy(policy)
    eligible = [
        item
        for item in candidates
        if item.profile == policy.profile and item.marketplace == policy.marketplace
        and item.primary_subniche not in policy.excluded_subniches
    ]
    supplemental_subniches = set(policy.supplemental_daily_quotas)
    base_eligible = [
        item for item in eligible if item.primary_subniche not in supplemental_subniches
    ]
    by_subniche: dict[str, deque[DispatchCandidate]] = {}
    for subniche, items in _group_candidates(base_eligible).items():
        by_subniche[subniche] = deque(items)
    supplemental_by_subniche = {
        subniche: deque(items)
        for subniche, items in _group_candidates(eligible).items()
        if subniche in supplemental_subniches
    }

    selected: list[tuple[DispatchCandidate, str, str]] = []
    used_keys: set[str] = set()
    unmet: Counter[str] = Counter()
    daily_rotation = weekly_rotation_daily_quotas(policy, planned_date=planned_date)

    for bucket, quotas in (
        ("fixed_daily", policy.fixed_daily_quotas),
        ("weekly_rotation", daily_rotation),
    ):
        for quota_key, quota in quotas.items():
            chosen = _take_quota_candidates(
                by_subniche,
                policy=policy,
                quota_key=quota_key,
                count=quota,
                used_keys=used_keys,
            )
            selected.extend(
                (candidate, bucket, f"{bucket}:{quota_key}") for candidate in chosen
            )
            unmet[bucket] += quota - len(chosen)

    for bucket in ("fixed_daily", "weekly_rotation"):
        if not unmet[bucket]:
            continue
        pool_subniches = _quota_subniches(
            policy,
            (
                policy.fixed_daily_quotas
                if bucket == "fixed_daily"
                else policy.weekly_rotation_quotas
            ),
        )
        fallback = _fallback_candidates(by_subniche, pool_subniches, used_keys)
        if len(fallback) < unmet[bucket]:
            general_fallback = _fallback_candidates(
                by_subniche,
                None,
                used_keys | {candidate.stable_key for candidate in fallback},
            )
            fallback.extend(general_fallback)
        if len(fallback) < unmet[bucket]:
            raise DispatchPlanningError(
                f"insufficient candidates for {bucket}: missing {unmet[bucket] - len(fallback)}"
            )
        selected_fallback = fallback[: unmet[bucket]]
        used_keys.update(candidate.stable_key for candidate in selected_fallback)
        selected.extend(
            (
                candidate,
                bucket,
                (
                    f"{bucket}:redistributed"
                    if candidate.primary_subniche in pool_subniches
                    else f"{bucket}:top_score_fallback"
                ),
            )
            for candidate in selected_fallback
        )

    for quota_key, quota in policy.supplemental_daily_quotas.items():
        chosen = _take_quota_candidates(
            supplemental_by_subniche,
            policy=policy,
            quota_key=quota_key,
            count=quota,
            used_keys=used_keys,
        )
        selected.extend(
            (candidate, "natalino_fixed", f"user_defined:{quota_key}_fixed")
            for candidate in chosen
        )
        missing = quota - len(chosen)
        if missing:
            fallback = _fallback_candidates(by_subniche, None, used_keys)
            if len(fallback) < missing:
                raise DispatchPlanningError(
                    f"insufficient candidates for supplemental quota {quota_key}: "
                    f"missing {missing - len(fallback)}"
                )
            fallback = fallback[:missing]
            used_keys.update(candidate.stable_key for candidate in fallback)
            selected.extend(
                (
                    candidate,
                    "natalino_fixed",
                    f"user_defined:{quota_key}_fallback",
                )
                for candidate in fallback
            )

    if len(selected) != policy.daily_total_items:
        raise DispatchPlanningError(
            f"daily plan must contain {policy.daily_total_items} items, got {len(selected)}"
        )

    if policy.supplemental_daily_quotas:
        return _sequence_supplemental_windows(
            selected,
            policy=policy,
            planned_date=planned_date,
        )
    return _sequence_windows(selected, policy=policy, planned_date=planned_date)


def plan_productcatid_dispatches(
    candidates: list[DispatchCandidate],
    *,
    quotas: tuple[ProductCategoryQuota, ...],
    policy: DailyPlanningPolicy,
    planned_date: date,
) -> list[PlannedDispatch]:
    """Build the hybrid productCatId/user-defined daily plan."""
    validate_daily_planning_policy(policy)
    quota_map = {quota.product_cat_id: quota.daily_quantity for quota in quotas}
    if len(quota_map) != len(quotas):
        raise DispatchPlanningError("productCatId quotas must be unique")
    productcatid_slots = sum(quota_map.values())
    if productcatid_slots > policy.daily_total_items:
        raise DispatchPlanningError(
            "productCatId quotas cannot exceed the policy daily total"
        )
    supplemental_total = sum(policy.supplemental_daily_quotas.values())
    base_daily_total = policy.daily_total_items - supplemental_total
    if productcatid_slots > base_daily_total:
        raise DispatchPlanningError(
            "productCatId quotas cannot consume supplemental daily slots"
        )
    user_defined_slots = base_daily_total - productcatid_slots

    productcatid_candidates: list[DispatchCandidate] = []
    user_defined_candidates: list[DispatchCandidate] = []
    candidates_by_category: dict[int, list[DispatchCandidate]] = defaultdict(list)
    for candidate in candidates:
        if (
            candidate.profile == policy.profile
            and candidate.marketplace == policy.marketplace
            and candidate.rating is not None
            and candidate.rating >= Decimal("4.5")
        ):
            if candidate.selection_mode == "productCatId":
                productcatid_candidates.append(candidate)
                if candidate.product_cat_id in quota_map:
                    candidates_by_category[candidate.product_cat_id].append(candidate)
            elif (
                candidate.selection_mode == "user_defined"
                and candidate.primary_subniche
                not in policy.supplemental_daily_quotas
            ):
                user_defined_candidates.append(candidate)

    selected_by_category: dict[int, deque[DispatchCandidate]] = {}
    fallback_deficits: list[tuple[int, int]] = []
    used_keys: set[str] = set()
    for product_cat_id, quota in quota_map.items():
        eligible = sorted(
            candidates_by_category[product_cat_id],
            key=lambda item: (
                -item.commercial_score,
                -item.sales_count,
                -(item.rating or Decimal(0)),
                item.item_id,
            ),
        )
        selected: list[DispatchCandidate] = []
        for candidate in eligible:
            if candidate.stable_key in used_keys:
                continue
            selected.append(candidate)
            used_keys.add(candidate.stable_key)
            if len(selected) == quota:
                break
        if len(selected) < quota:
            fallback_deficits.append((product_cat_id, quota - len(selected)))
        selected_by_category[product_cat_id] = deque(selected)

    selected: list[tuple[DispatchCandidate, str, str]] = []
    while any(selected_by_category.values()):
        available = [
            product_cat_id
            for product_cat_id, queue in selected_by_category.items()
            if queue
        ]
        product_cat_id = min(
            available,
            key=lambda item: (-len(selected_by_category[item]), item),
        )
        candidate = selected_by_category[product_cat_id].popleft()
        selected.append(
            (
                candidate,
                "productcatid_exact",
                f"productcatid:{product_cat_id}",
            )
        )

    fallback_needed = sum(missing for _, missing in fallback_deficits)
    if fallback_needed:
        fallback_pool = sorted(
            (
                candidate
                for candidate in productcatid_candidates
                if candidate.stable_key not in used_keys
            ),
            key=lambda item: (
                -item.commercial_score,
                -item.sales_count,
                -(item.rating or Decimal(0)),
                item.item_id,
            ),
        )
        if len(fallback_pool) < fallback_needed:
            missing = fallback_needed - len(fallback_pool)
            raise DispatchPlanningError(
                "insufficient productCatId fallback candidates: "
                f"missing {missing}"
            )
        fallback_cursor = 0
        for product_cat_id, missing in fallback_deficits:
            for _ in range(missing):
                candidate = fallback_pool[fallback_cursor]
                fallback_cursor += 1
                used_keys.add(candidate.stable_key)
                selected.append(
                    (
                        candidate,
                        "productcatid_exact",
                        f"productcatid:{product_cat_id}:top_score_fallback",
                    )
                )

    user_defined_by_category: Counter[int] = Counter()
    for candidate in sorted(
        user_defined_candidates,
        key=lambda item: (
            -item.commercial_score,
            -item.sales_count,
            -(item.rating or Decimal(0)),
            item.item_id,
        ),
    ):
        if len(selected) == base_daily_total:
            break
        if candidate.stable_key in used_keys or candidate.product_cat_id is None:
            continue
        if user_defined_by_category[candidate.product_cat_id] >= 3:
            continue
        used_keys.add(candidate.stable_key)
        user_defined_by_category[candidate.product_cat_id] += 1
        selected.append(
            (
                candidate,
                "user_defined_rank",
                "user_defined:commercial_score",
            )
        )

    selected_user_defined = sum(
        bucket == "user_defined_rank" for _, bucket, _ in selected
    )
    if selected_user_defined != user_defined_slots:
        raise DispatchPlanningError(
            "insufficient user_defined candidates under productCatId cap: "
            f"missing {user_defined_slots - selected_user_defined}"
        )
    if len(used_keys) != len(selected):
        raise DispatchPlanningError("daily plan contains duplicate stable_key")
    supplemental_selected: list[tuple[DispatchCandidate, str, str]] = []
    if policy.supplemental_daily_quotas:
        supplemental_candidates = sorted(
            (
                candidate
                for candidate in candidates
                if candidate.profile == policy.profile
                and candidate.marketplace == policy.marketplace
                and candidate.selection_mode == "user_defined"
                and candidate.primary_subniche in policy.supplemental_daily_quotas
                and candidate.rating is not None
                and candidate.rating >= Decimal("4.5")
                and candidate.refresh_status == "FRESH"
            ),
            key=lambda item: (
                -item.commercial_score,
                -item.sales_count,
                -(item.rating or Decimal(0)),
                item.item_id,
            ),
        )
        for quota_key, quota in policy.supplemental_daily_quotas.items():
            chosen = [
                candidate
                for candidate in supplemental_candidates
                if candidate.primary_subniche == quota_key
                and candidate.stable_key not in used_keys
            ][:quota]
            used_keys.update(candidate.stable_key for candidate in chosen)
            supplemental_selected.extend(
                (candidate, "natalino_fixed", f"user_defined:{quota_key}_fixed")
                for candidate in chosen
            )
            missing = quota - len(chosen)
            if missing:
                fallback_candidates = sorted(
                    (
                        candidate
                        for candidate in candidates
                        if candidate.profile == policy.profile
                        and candidate.marketplace == policy.marketplace
                        and candidate.primary_subniche
                        not in policy.supplemental_daily_quotas
                        and candidate.rating is not None
                        and candidate.rating >= Decimal("4.5")
                        and candidate.refresh_status == "FRESH"
                        and candidate.stable_key not in used_keys
                    ),
                    key=lambda item: (
                        -item.commercial_score,
                        -item.sales_count,
                        -(item.rating or Decimal(0)),
                        item.item_id,
                    ),
                )[:missing]
                if len(fallback_candidates) != missing:
                    raise DispatchPlanningError(
                        f"insufficient FRESH supplemental candidates for {quota_key}: "
                        f"missing {missing - len(fallback_candidates)}"
                    )
                used_keys.update(candidate.stable_key for candidate in fallback_candidates)
                supplemental_selected.extend(
                    (
                        candidate,
                        "natalino_fixed",
                        f"user_defined:{quota_key}_fallback",
                    )
                    for candidate in fallback_candidates
                )
    selected.extend(supplemental_selected)
    if len(selected) != policy.daily_total_items:
        raise DispatchPlanningError("hybrid plan does not contain the daily total")
    if len(used_keys) != len(selected):
        raise DispatchPlanningError("daily plan contains duplicate stable_key")
    if policy.supplemental_daily_quotas:
        return _sequence_supplemental_windows(
            selected,
            policy=policy,
            planned_date=planned_date,
        )
    return _sequence_productcatid_windows(
        selected,
        policy=policy,
        planned_date=planned_date,
    )


def _sequence_supplemental_windows(
    selected: list[tuple[DispatchCandidate, str, str]],
    *,
    policy: DailyPlanningPolicy,
    planned_date: date,
) -> list[PlannedDispatch]:
    supplemental_total = sum(policy.supplemental_daily_quotas.values())
    supplemental_per_window = supplemental_total // len(policy.schedule_hours)
    base_per_window = policy.items_per_window - supplemental_per_window
    base = [
        entry
        for entry in selected
        if entry[1] != "natalino_fixed"
    ]
    supplemental = [
        entry
        for entry in selected
        if entry[1] == "natalino_fixed"
    ]
    if len(base) != base_per_window * len(policy.schedule_hours):
        raise DispatchPlanningError("base block does not fill its reserved windows")
    if len(supplemental) != supplemental_per_window * len(policy.schedule_hours):
        raise DispatchPlanningError("supplemental block does not fill its reserved windows")

    planned: list[PlannedDispatch] = []
    daily_sequence = 0
    for window_index, hour in enumerate(policy.schedule_hours):
        window_entries = (
            base[window_index * base_per_window : (window_index + 1) * base_per_window]
            + supplemental[
                window_index
                * supplemental_per_window : (window_index + 1) * supplemental_per_window
            ]
        )
        for slot_index, (candidate, bucket, reason) in enumerate(window_entries, start=1):
            daily_sequence += 1
            planned.append(
                PlannedDispatch(
                    candidate=candidate,
                    selection_bucket=bucket,
                    selection_reason=reason,
                    planned_date=planned_date,
                    planned_hour=hour,
                    slot_sequence=slot_index,
                    daily_sequence=daily_sequence,
                )
            )
    return planned


def _sequence_productcatid_windows(
    selected: list[tuple[DispatchCandidate, str, str]],
    *,
    policy: DailyPlanningPolicy,
    planned_date: date,
) -> list[PlannedDispatch]:
    planned: list[PlannedDispatch] = []
    for daily_sequence, (candidate, bucket, reason) in enumerate(selected, start=1):
        window_index, slot_index = divmod(daily_sequence - 1, policy.items_per_window)
        planned.append(
            PlannedDispatch(
                candidate=candidate,
                selection_bucket=bucket,
                selection_reason=reason,
                planned_date=planned_date,
                planned_hour=policy.schedule_hours[window_index],
                slot_sequence=slot_index + 1,
                daily_sequence=daily_sequence,
            )
        )
    return planned


def _sequence_windows(
    selected: list[tuple[DispatchCandidate, str, str]],
    *,
    policy: DailyPlanningPolicy,
    planned_date: date,
) -> list[PlannedDispatch]:
    queues: dict[str, deque[tuple[DispatchCandidate, str, str]]] = defaultdict(deque)
    for item in sorted(
        selected,
        key=lambda entry: (
            entry[0].primary_subniche,
            -entry[0].commercial_score,
            -entry[0].sales_count,
            entry[0].item_id,
        ),
    ):
        queues[item[0].primary_subniche].append(item)

    planned: list[PlannedDispatch] = []
    daily_sequence = 0
    family_by_subniche = _active_window_family_by_subniche(policy, selected)
    extra_rotation_windows = _spread_indexes(
        len(policy.schedule_hours),
        policy.rotation_items_per_day - len(policy.schedule_hours),
    )
    for window_index, hour in enumerate(policy.schedule_hours):
        window_counts: Counter[str] = Counter()
        window_family_counts: Counter[str] = Counter()
        rotation_target = 1 + int(window_index in extra_rotation_windows)
        rotation_selected = 0
        for slot in range(1, policy.items_per_window + 1):
            remaining_windows = len(policy.schedule_hours) - window_index - 1
            remaining_slots = policy.items_per_window - slot + 1
            available = _available_window_subniches(
                queues,
                window_counts=window_counts,
                window_family_counts=window_family_counts,
                remaining_windows=remaining_windows,
                remaining_slots=remaining_slots,
                policy=policy,
                family_by_subniche=family_by_subniche,
            )
            if not available:
                raise DispatchPlanningError(f"cannot fill hour {hour} under subniche cap")
            preferred_bucket = (
                "weekly_rotation"
                if rotation_selected < rotation_target
                else "fixed_daily"
            )
            preferred = [
                subniche
                for subniche in available
                if queues[subniche][0][1] == preferred_bucket
            ]
            preferred_set = set(preferred)
            subniche = min(
                available,
                key=lambda key: (
                    _remaining_window_capacity(
                        key,
                        window_counts=window_counts,
                        remaining_windows=remaining_windows,
                        policy=policy,
                    )
                    - len(queues[key]),
                    -len(queues[key]),
                    window_counts[key],
                    int(key not in preferred_set),
                    key,
                ),
            )
            candidate, bucket, reason = queues[subniche].popleft()
            if bucket == "weekly_rotation":
                rotation_selected += 1
            window_counts[subniche] += 1
            family = family_by_subniche.get(subniche)
            if family:
                window_family_counts[family] += 1
            daily_sequence += 1
            planned.append(
                PlannedDispatch(
                    candidate=candidate,
                    selection_bucket=bucket,
                    selection_reason=reason,
                    planned_date=planned_date,
                    planned_hour=hour,
                    slot_sequence=slot,
                    daily_sequence=daily_sequence,
                )
            )
    return planned


def _available_window_subniches(
    queues: dict[str, deque[tuple[DispatchCandidate, str, str]]],
    *,
    window_counts: Counter[str],
    window_family_counts: Counter[str],
    remaining_windows: int,
    remaining_slots: int,
    policy: DailyPlanningPolicy,
    family_by_subniche: dict[str, str],
) -> list[str]:
    available = [
        subniche
        for subniche, queue in queues.items()
        if queue and window_counts[subniche] < policy.max_items_per_subniche_per_window
    ]
    available = _filter_window_family_quotas(
        available,
        window_family_counts=window_family_counts,
        remaining_slots=remaining_slots,
        policy=policy,
        family_by_subniche=family_by_subniche,
    )
    urgent = [
        subniche
        for subniche in available
        if len(queues[subniche])
        > _remaining_window_capacity(
            subniche,
            window_counts=window_counts,
            remaining_windows=remaining_windows,
            policy=policy,
        )
    ]
    return urgent or available


def _filter_window_family_quotas(
    available: list[str],
    *,
    window_family_counts: Counter[str],
    remaining_slots: int,
    policy: DailyPlanningPolicy,
    family_by_subniche: dict[str, str],
) -> list[str]:
    if not policy.window_family_quotas:
        return available
    active_families = set(family_by_subniche.values())
    remaining_by_family = {
        quota.family: quota.items_per_window - window_family_counts[quota.family]
        for quota in policy.window_family_quotas
        if quota.family in active_families
    }
    available = [
        subniche
        for subniche in available
        if remaining_by_family.get(family_by_subniche.get(subniche, ""), 1) > 0
    ]
    required_now = {
        family
        for family, remaining in remaining_by_family.items()
        if remaining > 0 and remaining >= remaining_slots
    }
    if not required_now:
        return available
    return [
        subniche
        for subniche in available
        if family_by_subniche.get(subniche) in required_now
    ]


def _remaining_window_capacity(
    subniche: str,
    *,
    window_counts: Counter[str],
    remaining_windows: int,
    policy: DailyPlanningPolicy,
) -> int:
    current_window_capacity = (
        policy.max_items_per_subniche_per_window - window_counts[subniche]
    )
    return (
        current_window_capacity
        + remaining_windows * policy.max_items_per_subniche_per_window
    )


def _spread_indexes(window_count: int, extra_count: int) -> set[int]:
    if extra_count <= 0:
        return set()
    return {
        min(window_count - 1, ((index + 1) * window_count) // (extra_count + 1))
        for index in range(extra_count)
    }


def _group_candidates(
    candidates: list[DispatchCandidate],
) -> dict[str, list[DispatchCandidate]]:
    grouped: dict[str, list[DispatchCandidate]] = defaultdict(list)
    seen: set[str] = set()
    for candidate in sorted(
        candidates,
        key=lambda item: (
            item.primary_subniche,
            -item.commercial_score,
            -item.sales_count,
            -(item.rating or Decimal(0)),
            item.item_id,
        ),
    ):
        if candidate.stable_key in seen:
            continue
        seen.add(candidate.stable_key)
        grouped[candidate.primary_subniche].append(candidate)
    return grouped


def _take_candidates(
    queue: deque[DispatchCandidate] | None,
    count: int,
    used_keys: set[str],
) -> list[DispatchCandidate]:
    selected: list[DispatchCandidate] = []
    while queue and len(selected) < count:
        candidate = queue.popleft()
        if candidate.stable_key in used_keys:
            continue
        used_keys.add(candidate.stable_key)
        selected.append(candidate)
    return selected


def _take_quota_candidates(
    queues: dict[str, deque[DispatchCandidate]],
    *,
    policy: DailyPlanningPolicy,
    quota_key: str,
    count: int,
    used_keys: set[str],
) -> list[DispatchCandidate]:
    candidates = [
        item
        for subniche in _resolve_quota_subniches(policy, quota_key)
        for item in queues.get(subniche, ())
        if item.stable_key not in used_keys
    ]
    candidates.sort(
        key=lambda item: (
            -item.commercial_score,
            -item.sales_count,
            -(item.rating or Decimal(0)),
            item.item_id,
        )
    )
    selected = candidates[:count]
    used_keys.update(candidate.stable_key for candidate in selected)
    _remove_used_candidates(queues, used_keys)
    return selected


def _remove_used_candidates(
    queues: dict[str, deque[DispatchCandidate]],
    used_keys: set[str],
) -> None:
    for subniche, queue in list(queues.items()):
        queues[subniche] = deque(
            candidate for candidate in queue if candidate.stable_key not in used_keys
        )


def _fallback_candidates(
    queues: dict[str, deque[DispatchCandidate]],
    allowed_subniches: set[str] | None,
    used_keys: set[str],
) -> list[DispatchCandidate]:
    subniches = allowed_subniches if allowed_subniches is not None else queues
    candidates = [
        item
        for subniche in subniches
        for item in queues.get(subniche, ())
        if item.stable_key not in used_keys
    ]
    candidates.sort(
        key=lambda item: (-item.commercial_score, -item.sales_count, item.item_id)
    )
    return candidates


def _quota_subniches(
    policy: DailyPlanningPolicy,
    quotas: dict[str, int],
) -> set[str]:
    return {
        subniche
        for quota_key in quotas
        for subniche in _resolve_quota_subniches(policy, quota_key)
    }


def _resolve_quota_subniches(
    policy: DailyPlanningPolicy,
    quota_key: str,
) -> tuple[str, ...]:
    return policy.publication_groups.get(quota_key, (quota_key,))


def _quota_map(
    raw: object,
    field: str,
    *,
    allow_empty: bool = False,
) -> dict[str, int]:
    if not isinstance(raw, list) or (not raw and not allow_empty):
        raise DispatchPlanningError(f"{field} must contain quotas")
    quotas: dict[str, int] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise DispatchPlanningError(f"invalid quota in {field}")
        subniche = str(item.get("subniche", "")).strip()
        count = int(item.get("items", 0))
        if not subniche or count <= 0 or subniche in quotas:
            raise DispatchPlanningError(f"invalid quota in {field}: {subniche}")
        quotas[subniche] = count
    return quotas


def _publication_group_map(raw: object) -> dict[str, tuple[str, ...]]:
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise DispatchPlanningError("publication_groups must contain groups")
    groups: dict[str, tuple[str, ...]] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise DispatchPlanningError("invalid publication group")
        group = str(item.get("group", "")).strip()
        subniches = _string_tuple(item.get("subniches"), f"publication_groups.{group}")
        if not group or not subniches or group in groups:
            raise DispatchPlanningError(f"invalid publication group: {group}")
        groups[group] = subniches
    return groups


def _window_family_quotas(raw: object) -> tuple[WindowFamilyQuota, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise DispatchPlanningError("window_family_quotas must contain quotas")
    quotas: list[WindowFamilyQuota] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise DispatchPlanningError("invalid window family quota")
        family = str(item.get("family", "")).strip()
        subniches = _string_tuple(item.get("subniches"), f"window_family_quotas.{family}")
        count = int(item.get("items_per_window", 0))
        if not family or not subniches or count <= 0 or family in seen:
            raise DispatchPlanningError(f"invalid window family quota: {family}")
        quotas.append(
            WindowFamilyQuota(
                family=family,
                subniches=subniches,
                items_per_window=count,
            )
        )
        seen.add(family)
    return tuple(quotas)


def _active_window_family_by_subniche(
    policy: DailyPlanningPolicy,
    selected: list[tuple[DispatchCandidate, str, str]],
) -> dict[str, str]:
    selected_counts = Counter(item[0].primary_subniche for item in selected)
    active: dict[str, str] = {}
    for quota in policy.window_family_quotas:
        expected_total = quota.items_per_window * len(policy.schedule_hours)
        selected_total = sum(selected_counts[subniche] for subniche in quota.subniches)
        if selected_total != expected_total:
            continue
        active.update({subniche: quota.family for subniche in quota.subniches})
    return active


def _string_tuple(raw: object, field: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise DispatchPlanningError(f"{field} must be a list")
    values = tuple(str(item).strip() for item in raw)
    if any(not item for item in values) or len(set(values)) != len(values):
        raise DispatchPlanningError(f"invalid values in {field}")
    return values


def _stable_offset(value: str) -> int:
    return sum((index + 1) * ord(character) for index, character in enumerate(value))
