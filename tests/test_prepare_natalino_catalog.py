from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "shopee"
    / "prepare_natalino_catalog.py"
)
SPEC = importlib.util.spec_from_file_location("prepare_natalino_catalog", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_natalino_cleaning_removes_identity_sports_and_generic_false_positives() -> None:
    rows = [
        {"itemId": "1", "productName": "Arvore de Natal iluminada"},
        {"itemId": "1", "productName": "Arvore de Natal iluminada duplicada"},
        {"itemId": "2", "productName": "Vestido Natalia vermelho"},
        {"itemId": "3", "productName": "Capacete pisca pisca de Natal"},
        {"itemId": "4", "productName": "Presente de Natal"},
    ]

    candidates, removed = MODULE._classify_and_deduplicate(rows)

    assert [row["itemId"] for row in candidates] == [1]
    assert candidates[0]["subniches"] == '["natalino"]'
    assert {row["rejection_reason"] for row in removed} == {
        "identity_false_positive",
        "sports_or_helmet_false_positive",
        "generic_christmas_text_only",
    }


def test_natalino_enriched_catalog_fails_closed_below_392(tmp_path: Path) -> None:
    feed = tmp_path / "feed.csv"
    with feed.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["itemId", "productName"])
        writer.writeheader()
        writer.writerow({"itemId": "1", "productName": "Arvore de Natal"})

    enriched = tmp_path / "enriched.csv"
    with enriched.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "itemId",
                "productName",
                "productLink",
                "offerLink",
                "imageUrl",
                "price",
                "sales",
                "ratingStar",
                "commission",
                "commissionRate",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "itemId": "1",
                "productName": "Arvore de Natal",
                "productLink": "https://shopee.test/p/1",
                "offerLink": "https://shopee.test/o/1",
                "imageUrl": "https://shopee.test/i/1.jpg",
                "price": "10",
                "sales": "10",
                "ratingStar": "4.8",
                "commission": "1",
                "commissionRate": "0.1",
            }
        )

    assert (
        MODULE.run(
            [
                "--feed-csv",
                str(feed),
                "--enriched-csv",
                str(enriched),
                "--output-dir",
                str(tmp_path / "out"),
            ]
        )
        == 2
    )
    assert (tmp_path / "out" / "natalino_catalog_ready.csv").exists()


def test_rejection_reason_accepts_a_clear_christmas_object() -> None:
    assert MODULE._rejection_reason("guirlanda de natal artesanal") is None


def test_operational_row_rejects_rating_below_import_floor() -> None:
    valid, missing = MODULE._validate_operational_row(
        {
            "itemId": "1",
            "productName": "Arvore de Natal",
            "productLink": "https://shopee.test/p/1",
            "offerLink": "https://shopee.test/o/1",
            "imageUrl": "https://shopee.test/i/1.jpg",
            "price": "10",
            "sales": "10",
            "ratingStar": "4.4",
            "commission": "1",
            "commissionRate": "0.1",
        }
    )

    assert valid is True
    assert MODULE._rating_meets_floor(
        {"ratingStar": "4.4"}
    ) is False
