"""Create a simulated commerce-platform plan without overwriting existing data."""

import argparse
import json
import tempfile

from agent_plan.store import ConflictError, Store, ValidationError


# Each feature's outcome becomes the concrete implementation/verification target.
PHASES = [
    ("mvp", "MVP: browse, buy and track orders",
     "A customer can register, find an in-stock product, checkout and view their order.", [
         ("foundation", "Customer and platform foundation", [
             ("workspace", "Reproducible development workspace", "A clean checkout starts the app and runs its tests using documented commands.", []),
             ("identity", "Customer registration and sign-in", "Customers can register and sign in; invalid credentials and cross-account access are rejected.", ["workspace"]),
             ("customer-profile", "Customer profile and addresses", "A signed-in customer can manage validated delivery addresses without accessing another customer's data.", ["identity"]),
         ]),
         ("catalog", "Product discovery and availability", [
             ("product-model", "Product and variant catalog", "Products have stable SKUs, price, images and selectable variants; duplicate SKUs are rejected.", ["workspace"]),
             ("product-browse", "Browse and filter products", "Customers can browse paginated products and filter by category without showing inactive products.", ["product-model"]),
             ("inventory", "Stock availability and reservation", "Checkout cannot oversell the last unit when two customers compete for it.", ["product-model"]),
         ]),
         ("ordering", "Customer purchase journey", [
             ("cart", "Persistent shopping cart", "Cart contents survive sign-in and refresh; totals reflect current prices and quantities.", ["identity", "product-model"]),
             ("checkout", "Delivery selection and order placement", "A valid cart and delivery address create one order; retries do not create duplicate orders.", ["cart", "customer-profile", "inventory"]),
             ("order-history", "Customer order history", "Customers can view only their own orders with immutable item prices and clear order states.", ["checkout"]),
         ]),
     ]),
    ("beta", "Beta: operate the shop reliably",
     "Shop staff can publish products, fulfill orders and diagnose failures for a limited real-user beta.", [
         ("merchant", "Merchant administration", [
             ("staff-access", "Staff roles and permissions", "Catalog editors and fulfillment staff can access only their permitted administrative actions.", ["identity"]),
             ("catalog-editor", "Product publishing workflow", "Editors can preview, publish and unpublish products with an audit trail.", ["staff-access", "product-model"]),
             ("stock-adjustments", "Audited stock adjustments", "Staff can adjust stock with a reason; conflicting adjustments do not lose updates.", ["staff-access", "inventory"]),
         ]),
         ("fulfillment", "Warehouse and customer service", [
             ("picking", "Pick and pack queue", "Warehouse staff can claim eligible orders and record packed quantities without double assignment.", ["staff-access", "checkout"]),
             ("shipment", "Shipment tracking", "A packed order can receive a tracking reference and customers can see its shipment timeline.", ["picking", "order-history"]),
             ("returns", "Returns and support cases", "Customers can request an eligible return and staff can record its resolution with an audit trail.", ["shipment"]),
         ]),
         ("reliability", "Beta release reliability", [
             ("observability", "Structured logs and health checks", "A failed checkout can be traced by request ID without logging credentials or payment data.", ["checkout"]),
             ("recovery", "Backup and recovery drill", "A staged backup can restore catalog and orders with a measured recovery time and integrity checks.", ["observability"]),
             ("beta-gate", "Beta acceptance and release gate", "Representative customer and staff journeys pass end-to-end checks and a rollback drill.", ["catalog-editor", "shipment", "recovery"]),
         ]),
     ]),
    ("launch", "Launch: payments, scale and growth",
     "The platform accepts live payments, handles the agreed traffic target and has an approved operational release.", [
         ("payments", "Live payment and financial integration", [
             ("payment-provider", "Hosted payment integration", "Orders become paid only after a verified provider event; duplicate webhooks are idempotent.", ["checkout"]),
             ("refunds", "Audited payment refunds", "Authorized staff can issue bounded refunds and reconcile provider outcomes against the original payment.", ["payment-provider", "returns"]),
             ("reconciliation", "Daily financial reconciliation", "Daily totals identify missing or mismatched payments and export an auditable reconciliation report.", ["refunds"]),
         ]),
         ("growth", "Customer growth capabilities", [
             ("promotions", "Promotion codes", "Eligible promotions apply once with explicit expiry, usage limits and deterministic cart totals.", ["cart", "payment-provider"]),
             ("notifications", "Transactional email delivery", "Order and shipment messages are retried safely and never sent twice for the same event.", ["shipment", "payment-provider"]),
             ("analytics", "Privacy-aware conversion reporting", "An approved consent flow controls collection and a funnel report excludes identifying customer fields.", ["promotions", "notifications"]),
         ]),
         ("operations", "Production launch readiness", [
             ("load-testing", "Capacity and contention testing", "The agreed 100 concurrent-user scenario stays below a 500 ms p95 API latency without overselling stock.", ["payment-provider", "inventory"]),
             ("incident-response", "Operational alerts and runbooks", "A simulated checkout outage pages the on-call role and a documented runbook restores service.", ["observability", "load-testing"]),
             ("launch-gate", "Production release review", "Payment, refund, recovery, privacy and capacity evidence is reviewed and release approval is recorded.", ["reconciliation", "analytics", "incident-response"]),
         ]),
     ]),
]

COMPLETE = {"workspace", "identity", "customer-profile", "product-model"}
ACTIVE = {"product-browse", "cart"}
BLOCKED = {"inventory"}


def populate(store, key="DEMO"):
    store.initialize(key, is_demo=True)
    if store.list():
        raise ConflictError(f"Refusing to overwrite a non-empty plan: {store.root}")
    ids = {}

    def create(alias, data):
        ids[alias] = store.create(data, "demo-planner")["id"]

    prior_phase = None
    feature_definitions = []
    for phase_id, phase_title, phase_outcome, epics in PHASES:
        create(phase_id, {
            "type": "phase", "title": phase_title,
            "description": "SIMULATED DEMO. " + phase_outcome,
            "acceptance_criteria": [phase_outcome],
            "dependencies": [ids[prior_phase]] if prior_phase else [],
        })
        prior_phase = phase_id
        for epic_id, epic_title, features in epics:
            create(epic_id, {
                "type": "epic", "title": epic_title, "parent_id": ids[phase_id],
                "description": f"Deliver the {epic_title.lower()} capability in {phase_title}.",
                "acceptance_criteria": [outcome for _, _, outcome, _ in features],
            })
            feature_definitions.extend((epic_id, feature) for feature in features)

    # Create all features before adding cross-epic dependencies.
    for epic_id, (feature_id, title, outcome, _) in feature_definitions:
        create(feature_id, {
            "type": "feature", "title": title, "parent_id": ids[epic_id],
            "description": f"Deliver measurable capability: {outcome}",
            "acceptance_criteria": [outcome],
        })
        for suffix, task_title, criterion in (
            ("contract", f"Define {title.lower()} contract and edge cases",
             f"Document interfaces, failure cases and fixtures covering: {outcome}"),
            ("build", f"Implement {title.lower()}",
             f"Implement the agreed contract so that: {outcome}"),
            ("verify", f"Verify {title.lower()} and document usage",
             f"Automated checks and a documented demo demonstrate: {outcome}"),
        ):
            previous = {"contract": None, "build": "contract", "verify": "build"}[suffix]
            create(f"{feature_id}-{suffix}", {
                "type": "task", "title": task_title,
                "parent_id": ids[feature_id], "description": criterion,
                "acceptance_criteria": [criterion],
                "dependencies": [ids[f"{feature_id}-{previous}"]] if previous else [],
            })
    for _, (feature_id, _, _, dependencies) in feature_definitions:
        if dependencies:
            store.update(ids[feature_id], {"dependencies": [ids[dependency] for dependency in dependencies]}, "demo-planner")

    for _, (feature_id, _, _, _) in feature_definitions:
        if feature_id not in COMPLETE | ACTIVE | BLOCKED:
            continue
        for index, suffix in enumerate(("contract", "build", "verify")):
            task_id = ids[f"{feature_id}-{suffix}"]
            if feature_id in COMPLETE or index == 0:
                store.update(task_id, {"status": "in_progress"}, "demo-builder")
                store.comment(task_id, "SIMULATED DEMO: agreed criteria checked; this is example evidence, not a real implementation result.", "demo-reviewer")
                store.update(task_id, {"status": "done"}, "demo-builder")
            elif index == 1 and feature_id != "cart":
                store.update(task_id, {"status": "in_progress"}, "demo-builder")
                if feature_id in BLOCKED:
                    store.comment(task_id, "SIMULATED BLOCKER: waiting for the warehouse team to confirm reservation expiry and stock reconciliation rules.", "demo-builder")
                    store.update(task_id, {"status": "blocked"}, "demo-builder")
                else:
                    store.comment(task_id, "SIMULATED PROGRESS: initial implementation is underway; edge-case verification is still pending.", "demo-builder")
        state = "done" if feature_id in COMPLETE else "blocked" if feature_id in BLOCKED else "in_progress"
        store.update(ids[feature_id], {"status": state}, "demo-builder")
        if state == "done":
            store.comment(ids[feature_id], "SIMULATED CONSOLIDATION: contract, implementation and verification tasks reviewed together.", "demo-reviewer")
    store.update(ids["foundation"], {"status": "done"}, "demo-reviewer")
    store.comment(ids["foundation"], "SIMULATED CONSOLIDATION: workspace, identity and customer profile are complete for the demo.", "demo-reviewer")
    for item_id in ("catalog", "ordering", "mvp"):
        store.update(ids[item_id], {"status": "in_progress"}, "demo-builder")
    store.comment(ids["cart"], f'SIMULATED HANDOFF: the cart contract is complete; {ids["cart-build"]} is ready for an agent to pick up.', "demo-planner")
    store.comment(ids["mvp"], "SIMULATED MILESTONE: foundation is complete; discovery and cart work are active. Inventory decisions block checkout. Beta and launch remain gated on explicit phase completion.", "demo-planner")
    store.comment(ids["beta"], "SIMULATED HANDOFF: this phase remains pending until MVP acceptance and consolidation are complete.", "demo-planner")
    return store.list()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".demo-work", help="Demo data directory (default: .demo-work)")
    parser.add_argument("--key", default="DEMO", help="3-4 uppercase letter demo project key")
    args = parser.parse_args()
    try:
        store = Store(args.root)
        # Validate the entire generated workflow before writing any demo items.
        with tempfile.TemporaryDirectory() as directory:
            populate(Store(directory), args.key)
        items = populate(store, args.key)
        print(json.dumps({
            "root": str(store.root), "items": len(items),
            "types": {kind: sum(item["type"] == kind for item in items) for kind in ("phase", "epic", "feature", "task")},
            "statuses": {status: sum(item["status"] == status for item in items) for status in ("pending", "in_progress", "blocked", "done")},
        }, indent=2))
    except (ValidationError, ConflictError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
