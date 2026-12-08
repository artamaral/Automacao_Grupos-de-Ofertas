from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from ofertas_bot.daily_dispatch_planner import (
    DailyPlanningPolicy,
    DispatchCandidate,
    DispatchPlanningError,
    load_daily_planning_policy,
    plan_daily_dispatches,
    plan_productcatid_dispatches,
    weekly_rotation_daily_quotas,
)
from ofertas_bot.productcatid_catalog import ProductCategoryQuota, load_product_category_quotas

POLICY_PATH = Path("config/selection_profiles.toml")
MODA_FIXED_GROUPS = {
    "moda-tops",
    "moda-bottoms",
    "moda-looks",
    "moda-fitness-praia",
    "moda-especial",
}
MAQUIAGEM_FIXED = {
    "maquiagem-pele",
    "maquiagem-olhos",
    "maquiagem-labios",
    "maquiagem-pinceis-e-esponjas",
    "maquiagem-organizacao",
    "maquiagem-geral",
}
MODA_SUBNICHES = {
    "moda-partes-de-cima",
    "moda-calcas",
    "moda-saias-e-shorts",
    "moda-vestidos",
    "moda-conjuntos",
    "moda-macacoes-e-macaquinhos",
    "moda-fitness",
    "moda-praia",
    "moda-plus-size",
    "moda-social-e-trabalho",
    "moda-casual",
    "moda-inverno",
    "moda-ofertas-e-basicos",
    "moda-geral",
}
EXCLUDED_MODA = {"moda-evangelica", "moda-festa", "moda-gestante"}
CALCADOS_SUBNICHES = {
    "calcados-sandalia",
    "calcados-sapatilha",
    "calcados-chinelo",
    "calcados-mocassim",
}
CALCADOS_DAILY_QUOTAS = {
    "calcados-sandalia": 11,
    "calcados-sapatilha": 9,
    "calcados-chinelo": 5,
    "calcados-mocassim": 3,
}


def test_feminino_policy_closes_daily_and_weekly_totals() -> None:
    policy = load_daily_planning_policy(POLICY_PATH)

    assert policy.items_per_window == 17
    assert policy.schedule_hours == tuple(range(8, 22))
    assert policy.daily_total_items == 238
    assert sum(policy.fixed_daily_quotas.values()) == 124
    assert sum(policy.weekly_rotation_quotas.values()) == 112
    assert policy.rotation_items_per_day == 16
    assert policy.supplemental_daily_quotas == {"natalino": 98}
    assert sum(policy.fixed_daily_quotas.values()) + policy.rotation_items_per_day == 140
    assert sum(
        policy.fixed_daily_quotas[group] for group in MODA_FIXED_GROUPS
    ) == 36
    assert {
        subniche: policy.fixed_daily_quotas[subniche]
        for subniche in CALCADOS_SUBNICHES
    } == CALCADOS_DAILY_QUOTAS
    assert policy.window_family_quotas[0].family == "calcados"
    assert set(policy.window_family_quotas[0].subniches) == CALCADOS_SUBNICHES
    assert policy.window_family_quotas[0].items_per_window == 2
    assert policy.weekly_rotation_quotas["rotacao-moda"] == 28
    assert policy.publication_groups["moda-bottoms"] == (
        "moda-calcas",
        "moda-saias-e-shorts",
    )
    assert policy.publication_groups["moda-tops"] == ("moda-partes-de-cima",)
    assert set(policy.excluded_subniches) == EXCLUDED_MODA


def test_natalino_supplemental_block_adds_98_items_without_touching_base() -> None:
    policy = load_daily_planning_policy(POLICY_PATH)
    candidates = _candidates_for_policy(_legacy_policy(), extra_per_subniche=6)
    candidates.extend(
        replace(
            _candidate(subniche="natalino", item_id=700_000 + index),
            selection_mode="user_defined",
            refresh_status="FRESH",
        )
        for index in range(98)
    )

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 238
    assert len({item.candidate.item_id for item in plan}) == 238
    assert sum(item.candidate.primary_subniche == "natalino" for item in plan) == 98
    assert sum(item.selection_bucket == "natalino_fixed" for item in plan) == 98
    assert sum(item.selection_bucket == "fixed_daily" for item in plan) == 124
    assert sum(item.selection_bucket == "weekly_rotation" for item in plan) == 16
    for hour in range(8, 22):
        window = [item for item in plan if item.planned_hour == hour]
        assert len(window) == 17
        assert [item.slot_sequence for item in window] == list(range(1, 18))
        assert sum(item.candidate.primary_subniche == "natalino" for item in window) == 7
        assert all(
            item.candidate.primary_subniche == "natalino"
            for item in window[10:]
        )


def test_natalino_hybrid_requires_fresh_user_defined_items_without_productcatid() -> None:
    policy = load_daily_planning_policy(POLICY_PATH)
    quotas = load_product_category_quotas(
        Path("config/shopee_productcatid_quotas_feminino.csv")
    )
    candidates: list[DispatchCandidate] = []
    item_id = 1
    for quota in quotas:
        for _ in range(quota.daily_quantity):
            candidates.append(
                _candidate(
                    subniche=f"productcatid:{quota.product_cat_id}",
                    item_id=item_id,
                )
            )
            candidates[-1] = replace(
                candidates[-1],
                selection_mode="productCatId",
                product_cat_id=quota.product_cat_id,
            )
            item_id += 1
    for index in range(62):
        candidates.append(
            replace(
                _candidate(subniche="feminino-geral", item_id=10_000 + index),
                selection_mode="user_defined",
                product_cat_id=200_000 + index // 3,
            )
        )
    for index in range(98):
        candidates.append(
            replace(
                _candidate(subniche="natalino", item_id=20_000 + index),
                selection_mode="user_defined",
                product_cat_id=None,
                refresh_status="FRESH",
            )
        )

    plan = plan_productcatid_dispatches(
        candidates,
        quotas=quotas,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 238
    assert sum(item.selection_bucket == "natalino_fixed" for item in plan) == 98
    assert all(
        item.selection_reason == "user_defined:natalino_fixed"
        for item in plan
        if item.selection_bucket == "natalino_fixed"
    )


def test_natalino_hybrid_fills_shortfall_with_general_fresh_candidate() -> None:
    policy = DailyPlanningPolicy(
        profile="feminino",
        marketplace="shopee",
        items_per_window=3,
        schedule_hours=(8,),
        daily_total_items=3,
        rotation_items_per_day=0,
        max_items_per_subniche_per_window=3,
        fixed_daily_quotas={"compat": 1},
        weekly_rotation_quotas={},
        supplemental_daily_quotas={"natalino": 2},
    )
    quotas = (ProductCategoryQuota(10, 1),)
    candidates = [
        replace(
            _candidate(item_id=1, subniche="compat"),
            selection_mode="productCatId",
            product_cat_id=10,
            refresh_status="FRESH",
        ),
        replace(
            _candidate(item_id=2, subniche="natalino"),
            selection_mode="user_defined",
            primary_subniche="natalino",
            product_cat_id=None,
            refresh_status="FRESH",
        ),
        replace(
            _candidate(item_id=3, subniche="compat"),
            selection_mode="productCatId",
            product_cat_id=11,
            refresh_status="FRESH",
        ),
    ]

    plan = plan_productcatid_dispatches(
        candidates,
        quotas=quotas,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 3
    assert sum(item.candidate.primary_subniche == "natalino" for item in plan) == 1
    assert any(item.selection_reason == "user_defined:natalino_fallback" for item in plan)


def test_weekly_rotation_closes_every_day_and_preserves_weekly_quota() -> None:
    policy = _legacy_policy()
    monday = date(2026, 8, 10)
    weekly = Counter()

    for offset in range(7):
        daily = weekly_rotation_daily_quotas(
            policy,
            planned_date=monday + timedelta(days=offset),
        )
        assert sum(daily.values()) == 16
        weekly.update(daily)

    assert dict(weekly) == policy.weekly_rotation_quotas
    assert all(count > 0 for count in weekly.values())


def test_daily_plan_builds_ideal_editorial_distribution_without_fallback() -> None:
    policy = _legacy_policy()
    candidates = _candidates_for_policy(policy, extra_per_subniche=6)

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 140
    assert len({item.candidate.stable_key for item in plan}) == 140
    assert [item.daily_sequence for item in plan] == list(range(1, 141))
    by_hour = Counter(item.planned_hour for item in plan)
    assert by_hour == Counter({hour: 10 for hour in range(8, 22)})
    for hour in range(8, 22):
        window = [item for item in plan if item.planned_hour == hour]
        assert [item.slot_sequence for item in window] == list(range(1, 11))
        assert max(Counter(item.candidate.primary_subniche for item in window).values()) <= 2
        assert (
            sum(item.candidate.primary_subniche in CALCADOS_SUBNICHES for item in window)
            == 2
        )
    assert sum(item.selection_bucket == "fixed_daily" for item in plan) == 124
    assert sum(item.selection_bucket == "weekly_rotation" for item in plan) == 16
    assert Counter(
        item.candidate.primary_subniche
        for item in plan
        if item.candidate.primary_subniche in CALCADOS_SUBNICHES
    ) == CALCADOS_DAILY_QUOTAS
    assert sum(
        item.selection_bucket == "fixed_daily"
        and item.selection_reason.removeprefix("fixed_daily:") in MODA_FIXED_GROUPS
        for item in plan
    ) == 36
    assert sum(item.selection_reason == "weekly_rotation:rotacao-moda" for item in plan) == 4
    assert sum(item.candidate.primary_subniche in MODA_SUBNICHES for item in plan) == 40
    assert sum(
        item.selection_bucket == "fixed_daily"
        and item.selection_reason.removeprefix("fixed_daily:") in MAQUIAGEM_FIXED
        for item in plan
    ) == 19
    assert sum(
        item.selection_bucket == "fixed_daily"
        and item.selection_reason
        in {"fixed_daily:cabelo-tratamento", "fixed_daily:cabelo-ferramentas"}
        for item in plan
    ) == 13
    assert sum(item.selection_reason == "fixed_daily:skincare-facial" for item in plan) == 9
    assert sum(item.selection_reason == "fixed_daily:unhas-manicure" for item in plan) == 5
    assert sum(item.selection_reason == "fixed_daily:cuidados-depilacao" for item in plan) == 1
    assert not any(item.candidate.primary_subniche in EXCLUDED_MODA for item in plan)
    assert not any(
        item.selection_reason.endswith(":redistributed")
        or item.selection_reason.endswith(":top_score_fallback")
        for item in plan
    )
    score_by_key = {candidate.stable_key: candidate.commercial_score for candidate in candidates}
    assert all(
        item.candidate.commercial_score == score_by_key[item.candidate.stable_key]
        for item in plan
    )


def test_moda_publication_group_selects_by_score_without_subniche_bonus() -> None:
    policy = _legacy_policy()
    candidates = _candidates_for_policy(policy, extra_per_subniche=6)
    candidates = [
        item
        for item in candidates
        if item.primary_subniche not in {"moda-calcas", "moda-saias-e-shorts"}
    ]
    scores = [
        ("moda-calcas", 61),
        ("moda-saias-e-shorts", 73),
        ("moda-calcas", 68),
        ("moda-saias-e-shorts", 40),
        ("moda-calcas", 39),
        ("moda-saias-e-shorts", 38),
        ("moda-calcas", 37),
        ("moda-saias-e-shorts", 36),
        ("moda-calcas", 35),
        ("moda-saias-e-shorts", 34),
    ]
    for index, (subniche, score) in enumerate(scores, start=1):
        candidates.append(
            _candidate(
                subniche=subniche,
                item_id=900_000 + index,
                score=Decimal(score),
            )
        )

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    selected_scores = sorted(
        (
            item.candidate.commercial_score
            for item in plan
            if item.selection_reason == "fixed_daily:moda-bottoms"
        ),
        reverse=True,
    )
    assert selected_scores[:3] == [Decimal(73), Decimal(68), Decimal(61)]


def test_daily_plan_redistributes_shortfall_inside_fixed_class() -> None:
    policy = _legacy_policy()
    candidates = _candidates_for_policy(policy, extra_per_subniche=2)
    missing_subniche = "bolsas-e-carteiras"
    candidates = [
        item
        for item in candidates
        if not (
            item.primary_subniche == missing_subniche
            and item.item_id % 1000 >= policy.fixed_daily_quotas[missing_subniche]
        )
    ]

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 140
    assert any(item.selection_reason == "fixed_daily:redistributed" for item in plan)
    assert not any(
        item.selection_reason == f"fixed_daily:{missing_subniche}"
        and item.candidate.primary_subniche != missing_subniche
        for item in plan
    )


def test_daily_plan_fills_rotation_shortfall_from_top_general_score() -> None:
    policy = _legacy_policy()
    candidates = []
    for quota_index, (quota_key, quota) in enumerate(
        policy.fixed_daily_quotas.items(),
        start=1,
    ):
        subniche = policy.publication_groups.get(quota_key, (quota_key,))[0]
        for rank in range(1, quota + 1):
            candidates.append(
                _candidate(
                    subniche=subniche,
                    item_id=quota_index * 1000 + rank,
                )
            )
    for index in range(1, 17):
        candidates.append(
            _candidate(
                subniche="feminino-geral",
                item_id=800_000 + index,
                score=Decimal(10_000 - index),
            )
        )

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 16),
    )

    assert len(plan) == 140
    assert sum(item.selection_bucket == "weekly_rotation" for item in plan) == 16
    assert sum(
        item.selection_reason == "weekly_rotation:top_score_fallback" for item in plan
    ) == 16
    assert len({item.candidate.stable_key for item in plan}) == 140


def test_excluded_moda_subniches_never_enter_plan_even_with_high_scores() -> None:
    policy = _legacy_policy()
    candidates = _candidates_for_policy(policy, extra_per_subniche=6)
    for index, subniche in enumerate(EXCLUDED_MODA, start=1):
        candidates.append(
            _candidate(
                subniche=subniche,
                item_id=950_000 + index,
                score=Decimal(10_000 + index),
            )
        )

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert not any(item.candidate.primary_subniche in EXCLUDED_MODA for item in plan)


def test_policy_without_publication_groups_preserves_subniche_behavior() -> None:
    policy = DailyPlanningPolicy(
        profile="teste",
        marketplace="shopee",
        items_per_window=2,
        schedule_hours=(8,),
        daily_total_items=2,
        rotation_items_per_day=1,
        max_items_per_subniche_per_window=2,
        fixed_daily_quotas={"sub-a": 1},
        weekly_rotation_quotas={"sub-b": 7},
    )
    candidates = [
        _candidate(profile="teste", subniche="sub-a", item_id=1, score=Decimal(20)),
        _candidate(profile="teste", subniche="sub-b", item_id=2, score=Decimal(10)),
    ]

    plan = plan_daily_dispatches(
        candidates,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert [item.selection_reason for item in plan] == [
        "weekly_rotation:sub-b",
        "fixed_daily:sub-a",
    ]


def test_productcatid_plan_fills_category_shortfall_from_top_general_score() -> None:
    quotas = (
        ProductCategoryQuota(100350, 4),
        ProductCategoryQuota(100351, 3),
        ProductCategoryQuota(100352, 2),
    )
    compact_policy = DailyPlanningPolicy(
        profile="feminino",
        marketplace="shopee",
        items_per_window=3,
        schedule_hours=(8, 9, 10),
        daily_total_items=9,
        rotation_items_per_day=0,
        max_items_per_subniche_per_window=3,
        fixed_daily_quotas={"compat": 9},
        weekly_rotation_quotas={},
    )
    candidates = [
        DispatchCandidate(
            profile="feminino",
            marketplace="shopee",
            stable_key=f"{item_id:064x}",
            item_id=item_id,
            primary_subniche=f"productcatid:{product_cat_id}",
            commercial_score=Decimal(1000 - item_id),
            sales_count=100,
            rating=Decimal("4.5"),
            product_cat_id=product_cat_id,
        )
        for item_id, product_cat_id in enumerate(
            [100350] * 4 + [100351] * 3 + [100352],
            start=1,
        )
    ]
    candidates.append(
        DispatchCandidate(
            profile="feminino",
            marketplace="shopee",
            stable_key=f"{99:064x}",
            item_id=99,
            primary_subniche="productcatid:100999",
            commercial_score=Decimal("9999"),
            sales_count=999,
            rating=Decimal("4.8"),
            product_cat_id=100999,
        )
    )

    plan = plan_productcatid_dispatches(
        candidates,
        quotas=quotas,
        policy=compact_policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 9
    assert Counter(item.candidate.product_cat_id for item in plan) == Counter(
        {100350: 4, 100351: 3, 100352: 1, 100999: 1}
    )
    assert all(item.selection_bucket == "productcatid_exact" for item in plan)
    assert (
        sum(
            item.selection_reason == "productcatid:100352:top_score_fallback"
            for item in plan
        )
        == 1
    )
    assert [item.daily_sequence for item in plan] == list(range(1, 10))

    with pytest.raises(DispatchPlanningError, match="fallback candidates"):
        plan_productcatid_dispatches(
            candidates[:-1],
            quotas=quotas,
            policy=compact_policy,
            planned_date=date(2026, 8, 13),
        )


def test_hybrid_feminino_matrix_builds_78_productcatid_and_62_user_defined() -> None:
    policy = _legacy_policy()
    quotas = load_product_category_quotas(
        Path("config/shopee_productcatid_quotas_feminino.csv")
    )
    candidates: list[DispatchCandidate] = []
    item_id = 1
    for quota in quotas:
        for _ in range(quota.daily_quantity):
            candidates.append(
                DispatchCandidate(
                    profile="feminino",
                    marketplace="shopee",
                    stable_key=f"{item_id:064x}",
                    item_id=item_id,
                    primary_subniche=f"productcatid:{quota.product_cat_id}",
                    commercial_score=Decimal(10_000 - item_id),
                    sales_count=100,
                    rating=Decimal("4.5"),
                    product_cat_id=quota.product_cat_id,
                )
            )
            item_id += 1
    for index in range(62):
        product_cat_id = 200000 + index // 3
        candidates.append(
            DispatchCandidate(
                profile="feminino",
                marketplace="shopee",
                stable_key=f"{item_id:064x}",
                item_id=item_id,
                primary_subniche=f"productcatid:{product_cat_id}",
                commercial_score=Decimal(20_000 - item_id),
                sales_count=200,
                rating=Decimal("4.9"),
                product_cat_id=product_cat_id,
                selection_mode="user_defined",
            )
        )
        item_id += 1

    plan = plan_productcatid_dispatches(
        candidates,
        quotas=quotas,
        policy=policy,
        planned_date=date(2026, 8, 13),
    )

    assert len(plan) == 140
    assert Counter(
        item.candidate.product_cat_id
        for item in plan
        if item.selection_bucket == "productcatid_exact"
    ) == Counter(
        {quota.product_cat_id: quota.daily_quantity for quota in quotas}
    )
    assert Counter(item.selection_bucket for item in plan) == Counter(
        {"productcatid_exact": 78, "user_defined_rank": 62}
    )
    assert max(
        Counter(
            item.candidate.product_cat_id
            for item in plan
            if item.selection_bucket == "user_defined_rank"
        ).values()
    ) == 3
    assert all(
        item.selection_reason == "user_defined:commercial_score"
        for item in plan
        if item.selection_bucket == "user_defined_rank"
    )
    assert len({item.candidate.stable_key for item in plan}) == 140
    assert Counter(item.planned_hour for item in plan) == Counter(
        {hour: 10 for hour in policy.schedule_hours}
    )


def test_hybrid_plan_keeps_fallbacks_isolated_between_modes() -> None:
    policy = DailyPlanningPolicy(
        profile="feminino",
        marketplace="shopee",
        items_per_window=5,
        schedule_hours=(8,),
        daily_total_items=5,
        rotation_items_per_day=0,
        max_items_per_subniche_per_window=5,
        fixed_daily_quotas={"compat": 5},
        weekly_rotation_quotas={},
    )
    quotas = (ProductCategoryQuota(10, 2),)
    candidates = [
        DispatchCandidate(
            profile="feminino",
            marketplace="shopee",
            stable_key=f"key-{item_id}",
            item_id=item_id,
            primary_subniche=f"productcatid:{product_cat_id}",
            commercial_score=Decimal(score),
            sales_count=score,
            rating=Decimal("4.9"),
            product_cat_id=product_cat_id,
            selection_mode=mode,
        )
        for item_id, product_cat_id, score, mode in (
            (1, 10, 10, "productCatId"),
            (2, 11, 20, "productCatId"),
            (3, 10, 99, "user_defined"),
            (4, 10, 98, "user_defined"),
            (5, 10, 97, "user_defined"),
        )
    ]
    candidates.append(
        DispatchCandidate(
            profile="feminino",
            marketplace="shopee",
            stable_key="key-1",
            item_id=6,
            primary_subniche="productcatid:12",
            commercial_score=Decimal("1000"),
            sales_count=1000,
            rating=Decimal("4.9"),
            product_cat_id=12,
            selection_mode="user_defined",
        )
    )

    plan = plan_productcatid_dispatches(
        candidates,
        quotas=quotas,
        policy=policy,
        planned_date=date(2026, 9, 11),
    )

    assert [
        item.candidate.item_id
        for item in plan
        if item.selection_bucket == "user_defined_rank"
    ] == [3, 4, 5]
    assert sum(item.candidate.product_cat_id == 10 for item in plan) == 4
    assert len({item.candidate.stable_key for item in plan}) == 5
    assert any(
        item.candidate.item_id == 2
        and item.selection_reason == "productcatid:10:top_score_fallback"
        for item in plan
    )

    with pytest.raises(DispatchPlanningError, match="fallback candidates"):
        plan_productcatid_dispatches(
            [candidate for candidate in candidates if candidate.item_id != 2],
            quotas=quotas,
            policy=policy,
            planned_date=date(2026, 9, 11),
        )

    with pytest.raises(DispatchPlanningError, match="user_defined candidates"):
        plan_productcatid_dispatches(
            [candidate for candidate in candidates if candidate.selection_mode == "productCatId"],
            quotas=quotas,
            policy=policy,
            planned_date=date(2026, 9, 11),
        )


def test_hybrid_plan_does_not_relax_user_defined_category_cap() -> None:
    policy = DailyPlanningPolicy(
        profile="feminino",
        marketplace="shopee",
        items_per_window=3,
        schedule_hours=(8, 9),
        daily_total_items=6,
        rotation_items_per_day=0,
        max_items_per_subniche_per_window=3,
        fixed_daily_quotas={"compat": 6},
        weekly_rotation_quotas={},
    )
    quotas = (ProductCategoryQuota(10, 1),)
    candidates = [
        DispatchCandidate(
            profile="feminino",
            marketplace="shopee",
            stable_key=f"key-{item_id}",
            item_id=item_id,
            primary_subniche=f"productcatid:{product_cat_id}",
            commercial_score=Decimal(100 - item_id),
            sales_count=100 - item_id,
            rating=Decimal("4.9"),
            product_cat_id=product_cat_id,
            selection_mode=mode,
        )
        for item_id, product_cat_id, mode in (
            (1, 10, "productCatId"),
            (2, 20, "user_defined"),
            (3, 20, "user_defined"),
            (4, 20, "user_defined"),
            (5, 20, "user_defined"),
            (6, 21, "user_defined"),
        )
    ]

    with pytest.raises(DispatchPlanningError, match="under productCatId cap"):
        plan_productcatid_dispatches(
            candidates,
            quotas=quotas,
            policy=policy,
            planned_date=date(2026, 9, 11),
        )


def _legacy_policy() -> DailyPlanningPolicy:
    policy = load_daily_planning_policy(POLICY_PATH)
    return replace(
        policy,
        items_per_window=10,
        daily_total_items=140,
        supplemental_daily_quotas={},
    )


def _candidates_for_policy(policy, *, extra_per_subniche: int) -> list[DispatchCandidate]:
    candidates: list[DispatchCandidate] = []
    required = Counter()
    for quotas in (policy.fixed_daily_quotas, policy.weekly_rotation_quotas):
        for quota_key, quota in quotas.items():
            for subniche in policy.publication_groups.get(quota_key, (quota_key,)):
                required[subniche] += quota
    for subniche_index, (subniche, quota) in enumerate(required.items(), start=1):
        for rank in range(1, quota + extra_per_subniche + 1):
            item_id = subniche_index * 1000 + rank
            candidates.append(_candidate(subniche=subniche, item_id=item_id))
    return candidates


def _candidate(
    *,
    subniche: str,
    item_id: int,
    score: Decimal | None = None,
    profile: str = "feminino",
) -> DispatchCandidate:
    resolved_score = score or Decimal(1000 - item_id % 1000)
    return DispatchCandidate(
        profile=profile,
        marketplace="shopee",
        stable_key=f"{item_id:064x}",
        item_id=item_id,
        primary_subniche=subniche,
        commercial_score=resolved_score,
        sales_count=int(resolved_score),
        rating=Decimal("4.9"),
    )


def _quota_subniches(
    policy: DailyPlanningPolicy,
    quotas: dict[str, int],
) -> set[str]:
    return {
        subniche
        for quota_key in quotas
        for subniche in policy.publication_groups.get(quota_key, (quota_key,))
    }
