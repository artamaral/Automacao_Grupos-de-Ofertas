"""Prepare the Natalino user-defined catalog from a Shopee datafeed.

The datafeed is only a discovery source. It does not become operational until
the rows are enriched from the itemId productOfferV2 path and pass the minimum
catalog contract. This command deliberately writes only local staging files.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

MINIMUM_NATAL_ITEMS = 392
PROFILE = "feminino"
MARKETPLACE = "shopee"
SUBNICHE = "natalino"
MINIMUM_RATING = Decimal("4.5")

POSITIVE_TERMS = (
    "natal",
    "natalino",
    "arvore de natal",
    "decoracao de natal",
    "decoracao natal",
    "enfeite de natal",
    "enfeite natal",
    "guirlanda de natal",
    "guirlanda natal",
    "papai noel",
    "presente de natal",
    "luz de natal",
    "luzes de natal",
    "pisca pisca",
    "meia de natal",
    "toalha de natal",
    "ceia de natal",
)
IDENTITY_FALSE_POSITIVES = (
    "natalia",
    "nataly",
    "natalie",
    "nathalia",
)
SPORTS_FALSE_POSITIVES = (
    "capacete",
    "ciclismo",
    "ciclista",
    "bicicleta",
    "tenis de corrida",
    "corrida",
    "esporte",
    "futebol",
)
GENERIC_ONLY_TERMS = (
    "presente de natal",
    "presente natal",
    "kit natal",
    "colecao natal",
    "colecao de natal",
)
OBJECT_TERMS = (
    "arvore",
    "guirlanda",
    "papai noel",
    "enfeite",
    "decoracao",
    "luz",
    "pisca pisca",
    "meia",
    "toalha",
    "ceia",
    "panetone",
    "chocotone",
    "vela",
    "cartao",
)

_WORD_RE = re.compile(r"\b[\w]+\b", re.UNICODE)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepara candidatos natalinos do datafeed Shopee para enriquecimento por itemId"
    )
    parser.add_argument("--feed-csv", type=Path, required=True)
    parser.add_argument(
        "--enriched-csv",
        type=Path,
        help="CSV retornado pelo enriquecimento productOfferV2(itemId)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(".data/shopee_catalog/feminino/natalino"),
    )
    parser.add_argument("--minimum", type=int, default=MINIMUM_NATAL_ITEMS)
    return parser


def run(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.minimum <= 0:
        raise SystemExit("--minimum deve ser positivo")
    rows = _read_csv(args.feed_csv)
    candidates, removed = _classify_and_deduplicate(rows)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(args.output_dir / "natalino_candidates.csv", candidates)
    _write_csv(args.output_dir / "natalino_removed.csv", removed)

    ready: list[dict[str, Any]] = []
    missing_enrichment = 0
    if args.enriched_csv:
        enriched = _index_by_item_id(_read_csv(args.enriched_csv))
        for candidate in candidates:
            item_id = _item_id(candidate)
            row = dict(candidate)
            row.update(enriched.get(item_id, {}))
            valid, missing = _validate_operational_row(row)
            if valid and not _rating_meets_floor(row):
                valid = False
                missing = ("ratingStar_below_4_5",)
            if valid:
                ready.append(_project_ready_row(row))
            else:
                missing_enrichment += 1
                removed.append(
                    {
                        **candidate,
                        "rejection_reason": "missing_operational_fields",
                        "missing_fields": "|".join(missing),
                    }
                )
        _write_csv(args.output_dir / "natalino_catalog_ready.csv", ready)

    summary = {
        "profile": PROFILE,
        "marketplace": MARKETPLACE,
        "subniche": SUBNICHE,
        "minimum_required": args.minimum,
        "feed_rows": len(rows),
        "candidate_count": len(candidates),
        "removed_count": len(removed),
        "ready_count": len(ready),
        "missing_enrichment_count": missing_enrichment,
        "shortage_against_minimum": max(
            0,
            args.minimum - (len(ready) if args.enriched_csv else len(candidates)),
        ),
        "enriched": bool(args.enriched_csv),
        "selection_mode": "user_defined",
        "selection_bucket": "natalino_fixed",
        "selection_reason": "user_defined:natalino_fixed",
        "files": {
            "candidates": "natalino_candidates.csv",
            "removed": "natalino_removed.csv",
            "ready": "natalino_catalog_ready.csv" if args.enriched_csv else None,
        },
    }
    (args.output_dir / "natalino_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_csv(args.output_dir / "natalino_removed.csv", removed)

    measured = len(ready) if args.enriched_csv else len(candidates)
    print(
        f"INFO | feed_rows={len(rows)} candidates={len(candidates)} "
        f"ready={len(ready)} minimum={args.minimum}"
    )
    if measured < args.minimum:
        print(f"ERRO | catalogo natalino insuficiente: faltam {args.minimum - measured}")
        return 2
    if not args.enriched_csv:
        print("INFO | candidatos prontos para enriquecimento por itemId; ainda nao operacionais")
    return 0


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    if not rows:
        path.write_text("\n", encoding="utf-8")
        return
    fieldnames: list[str] = []
    for row in rows:
        for field in row:
            if field not in fieldnames:
                fieldnames.append(field)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({key: value for key, value in row.items()} for row in rows)


def _classify_and_deduplicate(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    candidates: dict[int, dict[str, Any]] = {}
    removed: list[dict[str, Any]] = []
    for source_row in rows:
        row = dict(source_row)
        item_id = _item_id(row)
        if item_id is None:
            row["rejection_reason"] = "missing_item_id"
            removed.append(row)
            continue
        text = _normalized_text(_text_fields(row))
        reason = _rejection_reason(text)
        if reason:
            row["rejection_reason"] = reason
            removed.append(row)
            continue
        row.update(
            {
                "profile": PROFILE,
                "marketplace": MARKETPLACE,
                "itemId": item_id,
                "subniches": json.dumps([SUBNICHE], ensure_ascii=False),
                "primary_subniche": SUBNICHE,
                "selection_mode": "user_defined",
                "selection_bucket": "natalino_fixed",
                "selection_reason": "user_defined:natalino_fixed",
                "catalog_status": "pending_itemid_enrichment",
            }
        )
        candidates.setdefault(item_id, row)
    return list(candidates.values()), removed


def _rejection_reason(text: str) -> str | None:
    if any(_contains_term(text, term) for term in IDENTITY_FALSE_POSITIVES):
        return "identity_false_positive"
    if any(_contains_term(text, term) for term in SPORTS_FALSE_POSITIVES):
        return "sports_or_helmet_false_positive"
    if not any(_contains_term(text, term) for term in POSITIVE_TERMS):
        return "no_christmas_evidence"
    generic_only = any(_contains_term(text, term) for term in GENERIC_ONLY_TERMS)
    has_object = any(_contains_term(text, term) for term in OBJECT_TERMS)
    if generic_only and not has_object:
        return "generic_christmas_text_only"
    return None


def _validate_operational_row(row: Mapping[str, Any]) -> tuple[bool, tuple[str, ...]]:
    aliases = {
        "itemId": ("itemId", "item_id", "itemid"),
        "productName": ("productName", "product_name", "title", "name"),
        "productLink": ("productLink", "product_link"),
        "offerLink": ("offerLink", "offer_link", "tracking_link"),
        "imageUrl": ("imageUrl", "image_url", "image"),
        "price": ("price", "priceMin", "price_min"),
        "sales": ("sales", "sales_count", "historical_sold"),
        "ratingStar": ("ratingStar", "rating", "rating_star"),
        "commission": ("commission", "commission_amount"),
        "commissionRate": ("commissionRate", "commission_rate"),
    }
    missing = tuple(
        field for field, names in aliases.items() if not _first_value(row, names)
    )
    return not missing, missing


def _rating_meets_floor(row: Mapping[str, Any]) -> bool:
    value = _first_value(row, ("ratingStar", "rating", "rating_star"))
    try:
        return Decimal(str(value)) >= MINIMUM_RATING
    except (InvalidOperation, ValueError):
        return False


def _project_ready_row(row: Mapping[str, Any]) -> dict[str, Any]:
    projected = dict(row)
    aliases = {
        "itemId": ("itemId", "item_id"),
        "productName": ("productName", "product_name"),
        "productLink": ("productLink", "product_link"),
        "offerLink": ("offerLink", "offer_link", "tracking_link"),
        "imageUrl": ("imageUrl", "image_url", "image"),
        "price": ("price", "priceMin", "price_min"),
        "priceMax": ("priceMax", "price_max", "reference_price"),
        "sales": ("sales", "sales_count", "historical_sold"),
        "ratingStar": ("ratingStar", "rating", "rating_star"),
        "shopType": ("shopType", "shop_type"),
        "sellerCommissionRate": ("sellerCommissionRate", "seller_commission_rate"),
        "shopeeCommissionRate": ("shopeeCommissionRate", "shopee_commission_rate"),
    }
    for field, names in aliases.items():
        projected[field] = _first_value(row, names)
    projected.setdefault("productCatId", "")
    projected.update(
        {
            "profile": PROFILE,
            "marketplace": MARKETPLACE,
            "subniches": json.dumps([SUBNICHE], ensure_ascii=False),
            "primary_subniche": SUBNICHE,
            "selection_mode": "user_defined",
            "selection_bucket": "natalino_fixed",
            "selection_reason": "user_defined:natalino_fixed",
            "catalog_status": "ready_for_local_validation",
        }
    )
    return projected


def _index_by_item_id(rows: Iterable[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    for row in rows:
        item_id = _item_id(row)
        if item_id is not None:
            result[item_id] = dict(row)
    return result


def _item_id(row: Mapping[str, Any]) -> int | None:
    value = _first_value(row, ("itemId", "item_id", "itemid"))
    if not value:
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _text_fields(row: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(
        str(row.get(field, ""))
        for field in (
            "productName",
            "product_name",
            "title",
            "name",
            "description",
            "source_hits",
        )
        if row.get(field)
    )


def _first_value(row: Mapping[str, Any], names: Sequence[str]) -> str:
    for name in names:
        value = str(row.get(name, "")).strip()
        if value:
            return value
    return ""


def _normalized_text(value: str | Sequence[str]) -> str:
    raw = " ".join(value) if not isinstance(value, str) else value
    normalized = unicodedata.normalize("NFKD", raw)
    without_accents = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", without_accents).strip().lower()


def _contains_term(text: str, term: str) -> bool:
    normalized = _normalized_text(term)
    return bool(re.search(rf"(?<!\w){re.escape(normalized)}(?!\w)", text))


if __name__ == "__main__":
    raise SystemExit(run())
