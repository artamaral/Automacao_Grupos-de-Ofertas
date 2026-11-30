"""Enrich staged Natalino candidates through productOfferV2(itemId).

HTTP is opt-in. Without --apply-http this command only reports the planned
itemIds, preserving the project's dry-run default and avoiding remote calls.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ofertas_bot.candidate_refresh import snapshot_from_product_offer_response
from ofertas_bot.providers.shopee import ShopeeProvider
from ofertas_bot.settings import get_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Enrique candidatos natalinos por itemId usando productOfferV2"
    )
    parser.add_argument("--candidates-csv", type=Path, required=True)
    parser.add_argument("--output-csv", type=Path, required=True)
    parser.add_argument("--failures-csv", type=Path, required=True)
    parser.add_argument("--max-api-calls", type=int, default=500)
    parser.add_argument(
        "--apply-http",
        action="store_true",
        help="Autoriza chamadas externas somente de leitura por itemId",
    )
    return parser


def run(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.max_api_calls <= 0:
        raise SystemExit("--max-api-calls deve ser positivo")
    rows = _read_csv(args.candidates_csv)
    item_ids = _unique_item_ids(rows)
    source_by_id = {item_id: row for row in rows if (item_id := _item_id(row)) is not None}
    print(f"INFO | item_ids={len(item_ids)} max_api_calls={args.max_api_calls}")
    if not args.apply_http:
        print("INFO | dry_run=true nenhuma chamada productOfferV2 foi executada")
        return 0

    provider = ShopeeProvider(settings=get_settings())
    provider.validate_real_http_ready()
    enriched: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for index, item_id in enumerate(item_ids[: args.max_api_calls], start=1):
        try:
            response = provider.fetch_product_offer_raw_response(
                limit=1,
                page=1,
                item_id=item_id,
            )
            snapshot = snapshot_from_product_offer_response(
                response=response,
                requested_item_id=item_id,
                checked_at=datetime.now(UTC),
            )
            if snapshot is None:
                failures.append({"itemId": item_id, "reason": "no_node"})
                continue
            source = source_by_id[item_id]
            enriched.append(_merge_snapshot(source, snapshot))
            if index % 25 == 0:
                print(f"INFO | enriched={index}")
        except Exception as error:  # noqa: BLE001 - keep remaining itemIds processable.
            failures.append(
                {
                    "itemId": item_id,
                    "reason": "technical_failure",
                    "detail": str(error)[:500],
                }
            )

    _write_csv(args.output_csv, enriched)
    _write_csv(args.failures_csv, failures)
    print(f"INFO | enriched={len(enriched)} failures={len(failures)}")
    return 0


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("\n", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for field in row:
            if field not in fields:
                fields.append(field)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _unique_item_ids(rows: Sequence[dict[str, str]]) -> list[int]:
    item_ids: list[int] = []
    seen: set[int] = set()
    for row in rows:
        item_id = _item_id(row)
        if item_id is not None and item_id not in seen:
            seen.add(item_id)
            item_ids.append(item_id)
    return item_ids


def _item_id(row: dict[str, str]) -> int | None:
    value = str(row.get("itemId") or row.get("item_id") or "").strip()
    try:
        return int(value) if value else None
    except ValueError:
        return None


def _merge_snapshot(source: dict[str, str], snapshot: Any) -> dict[str, Any]:
    merged = dict(source)
    merged.update(
        {
            "itemId": snapshot.item_id,
            "productName": snapshot.product_name or source.get("productName", ""),
            "productLink": snapshot.product_link or source.get("productLink", ""),
            "offerLink": snapshot.offer_link or source.get("offerLink", ""),
            "imageUrl": snapshot.image_url or source.get("imageUrl", ""),
            "price": snapshot.price,
            "priceMax": snapshot.price_max,
            "sales": snapshot.sales_count,
            "ratingStar": snapshot.rating,
            "commission": snapshot.commission_amount,
            "commissionRate": snapshot.commission_rate,
            "sellerCommissionRate": snapshot.seller_commission_rate,
            "shopeeCommissionRate": snapshot.shopee_commission_rate,
            "shopType": json.dumps(snapshot.shop_type_codes),
            "productCatIds": json.dumps(snapshot.product_cat_ids),
            "availability_status": "available",
            "checked_at": snapshot.checked_at.isoformat(),
        }
    )
    return merged


if __name__ == "__main__":
    raise SystemExit(run())
