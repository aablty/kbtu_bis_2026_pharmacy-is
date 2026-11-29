import csv
import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.whatsapp import NoopWhatsappSender
from src.models.enums import FulfillmentType, OrderStatus, UserRole
from src.models.order import Order
from src.repositories.order_repository import OrderRepository
from src.services.notification_service import NotificationService
from src.services.order_service import OrderService
from src.services.otp_service import OtpService
from tests.conftest import MakeUserWithToken, RecordingEmailSender


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _setup_medicine(
    client: AsyncClient,
    admin_headers: dict[str, str],
    *,
    stock_quantity: int = 10,
    price: str = "5.00",
    requires_prescription: bool = False,
) -> int:
    resp = await client.post(
        "/suppliers",
        json={"name": f"Supplier {uuid.uuid4().hex[:6]}"},
        headers=admin_headers,
    )
    supplier_id = resp.json()["supplier_id"]

    resp = await client.post(
        "/categories",
        json={"name": f"Category {uuid.uuid4().hex[:6]}"},
        headers=admin_headers,
    )
    category_id = resp.json()["category_id"]

    resp = await client.post(
        "/medicines",
        json={
            "name": f"Medicine {uuid.uuid4().hex[:6]}",
            "price": price,
            "category_id": category_id,
            "supplier_id": supplier_id,
            "stock_quantity": 0,
            "requires_prescription": requires_prescription,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text
    medicine_id = resp.json()["medicine_id"]

    if stock_quantity > 0:
        # Orders/sales now draw from batches (FEFO), not the raw counter -
        # receiving a batch here also bumps stock_quantity by the same
        # amount, so existing assertions against it still hold.
        resp = await client.post(
            "/batches",
            json={
                "medicine_id": medicine_id,
                "supplier_id": supplier_id,
                "quantity": stock_quantity,
                "expiry_date": "2099-12-31",
            },
            headers=admin_headers,
        )
        assert resp.status_code == 201, resp.text

    return medicine_id


async def _upload_and_approve_prescription(
    client: AsyncClient, customer_token: str, pharmacist_token: str
) -> int:
    resp = await client.post(
        "/prescriptions",
        files={"file": ("scan.jpg", b"fake-image-bytes", "image/jpeg")},
        headers=auth_headers(customer_token),
    )
    prescription_id = resp.json()["prescription_id"]
    resp = await client.patch(
        f"/prescriptions/{prescription_id}/review",
        json={"approve": True},
        headers=auth_headers(pharmacist_token),
    )
    assert resp.status_code == 200
    return prescription_id


def _order_payload(medicine_id: int, quantity: int = 2) -> dict:
    return {
        "items": [{"medicine_id": medicine_id, "quantity": quantity}],
        "fulfillment_type": "pickup",
        "payment_method": "card_simulated",
    }


async def test_place_order_confirms_and_decrements_stock(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=10
    )

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 3),
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "confirmed"
    assert body["payment"]["status"] == "paid"
    assert body["total_amount"] == "15.00"
    assert len(body["items"]) == 1

    resp = await client.get(f"/medicines/{medicine_id}")
    assert resp.json()["stock_quantity"] == 7


async def test_place_order_insufficient_stock_returns_409(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=1
    )

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 5),
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 409

    resp = await client.get(f"/medicines/{medicine_id}")
    assert resp.json()["stock_quantity"] == 1


async def test_place_order_unknown_medicine_returns_404(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    resp = await client.post(
        "/orders", json=_order_payload(999999, 1), headers=auth_headers(customer_token)
    )
    assert resp.status_code == 404


async def test_delivery_without_address_is_rejected(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    payload = _order_payload(medicine_id)
    payload["fulfillment_type"] = "delivery"

    resp = await client.post(
        "/orders", json=payload, headers=auth_headers(customer_token)
    )
    assert resp.status_code == 422


async def test_only_customer_role_can_place_order(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders", json=_order_payload(medicine_id), headers=auth_headers(admin_token)
    )
    assert resp.status_code == 403


async def test_idempotency_key_prevents_duplicate_order(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=10
    )

    headers = {**auth_headers(customer_token), "Idempotency-Key": "retry-key-1"}
    resp1 = await client.post(
        "/orders", json=_order_payload(medicine_id, 2), headers=headers
    )
    assert resp1.status_code == 201
    resp2 = await client.post(
        "/orders", json=_order_payload(medicine_id, 2), headers=headers
    )
    assert resp2.status_code == 201
    assert resp1.json()["order_id"] == resp2.json()["order_id"]

    # Stock should only have been decremented once, not twice.
    resp = await client.get(f"/medicines/{medicine_id}")
    assert resp.json()["stock_quantity"] == 8


async def test_customers_see_only_their_own_orders_staff_see_all(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_a_token = await make_user_with_token(UserRole.CUSTOMER)
    _, customer_b_token = await make_user_with_token(UserRole.CUSTOMER)
    _, pharmacist_token = await make_user_with_token(UserRole.PHARMACIST)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=10
    )

    resp_a = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 1),
        headers=auth_headers(customer_a_token),
    )
    resp_b = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 1),
        headers=auth_headers(customer_b_token),
    )
    order_a_id = resp_a.json()["order_id"]
    order_b_id = resp_b.json()["order_id"]

    resp = await client.get("/orders", headers=auth_headers(customer_a_token))
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    # The dev database is a shared, persistent branch - other sessions' manual
    # smoke-test orders may already be sitting in it, so assert presence of
    # *these* orders rather than an exact total count for the staff-wide view.
    resp = await client.get("/orders", headers=auth_headers(pharmacist_token))
    assert resp.status_code == 200
    staff_order_ids = {order["order_id"] for order in resp.json()}
    assert {order_a_id, order_b_id} <= staff_order_ids


async def test_get_order_forbidden_for_other_customer(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, owner_token = await make_user_with_token(UserRole.CUSTOMER)
    _, other_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders", json=_order_payload(medicine_id), headers=auth_headers(owner_token)
    )
    order_id = resp.json()["order_id"]

    resp = await client.get(f"/orders/{order_id}", headers=auth_headers(other_token))
    assert resp.status_code == 403

    resp = await client.get(f"/orders/{order_id}", headers=auth_headers(owner_token))
    assert resp.status_code == 200


async def test_status_lifecycle_and_invalid_transition(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]
    assert resp.json()["status"] == "confirmed"

    # Skipping straight to "completed" from "confirmed" is not a legal transition.
    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "ready"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"

    # Terminal state - no further transitions allowed.
    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "cancelled"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


async def test_customer_cannot_update_order_status(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "ready"},
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 403


async def test_cancelling_an_order_restocks_the_medicine(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=10
    )

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 4),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]

    resp = await client.get(f"/medicines/{medicine_id}")
    assert resp.json()["stock_quantity"] == 6

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "cancelled"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    resp = await client.get(f"/medicines/{medicine_id}")
    assert resp.json()["stock_quantity"] == 10


async def test_idempotency_key_cannot_leak_another_customers_order(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_a_token = await make_user_with_token(UserRole.CUSTOMER)
    _, customer_b_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), stock_quantity=10
    )

    shared_key = "shared-key-attack"
    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 1),
        headers={**auth_headers(customer_a_token), "Idempotency-Key": shared_key},
    )
    assert resp.status_code == 201
    customer_a_order_id = resp.json()["order_id"]

    # Customer B reuses customer A's key for a genuinely different order - must
    # not get customer A's order (total, items, delivery address) handed back.
    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id, 1),
        headers={**auth_headers(customer_b_token), "Idempotency-Key": shared_key},
    )
    assert resp.status_code == 409
    body = resp.json()
    assert "order_id" not in body
    assert str(customer_a_order_id) not in resp.text

    # And customer B still cannot fetch customer A's order directly either.
    resp = await client.get(
        f"/orders/{customer_a_order_id}", headers=auth_headers(customer_b_token)
    )
    assert resp.status_code == 403


async def test_idempotency_key_over_max_length_rejected(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers={**auth_headers(customer_token), "Idempotency-Key": "x" * 101},
    )
    assert resp.status_code == 422


async def test_cancelling_a_paid_order_marks_payment_refunded(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]
    assert resp.json()["payment"]["status"] == "paid"

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "cancelled"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["payment"]["status"] == "refunded"


async def test_cancelling_an_order_with_no_payment_skips_refund(
    db_session: AsyncSession,
    make_user_with_token: MakeUserWithToken,
    email_sender: RecordingEmailSender,
) -> None:
    """An order with no associated paid Payment row (e.g. payment was never
    recorded) must still cancel directly - no Payment to refund, no error."""
    customer, _ = await make_user_with_token(UserRole.CUSTOMER)
    admin, _ = await make_user_with_token(UserRole.ADMIN)

    order = Order(
        customer_id=customer.user_id,
        status=OrderStatus.CONFIRMED,
        fulfillment_type=FulfillmentType.PICKUP,
        total_amount=Decimal("0.00"),
    )
    OrderRepository(db_session).add(order)
    await db_session.commit()

    service = OrderService(
        db_session,
        OtpService(db_session, email_sender, NoopWhatsappSender()),
        NotificationService(db_session, NoopWhatsappSender()),
    )
    updated = await service.update_status(
        order.order_id, OrderStatus.CANCELLED, admin.user_id
    )

    assert updated.status == OrderStatus.CANCELLED
    assert await service.get_payment(order.order_id) is None


async def test_order_item_includes_medicine_name(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.get(f"/medicines/{medicine_id}")
    expected_name = resp.json()["name"]

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    assert resp.json()["items"][0]["medicine_name"] == expected_name


async def test_order_item_exposes_the_batch_it_was_drawn_from_to_its_owner(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    _, other_customer_token = await make_user_with_token(UserRole.CUSTOMER)
    admin_headers = auth_headers(admin_token)

    resp = await client.post(
        "/suppliers",
        json={"name": f"Trace Supplier {uuid.uuid4().hex[:6]}"},
        headers=admin_headers,
    )
    supplier_id = resp.json()["supplier_id"]
    supplier_name = resp.json()["name"]
    resp = await client.post(
        "/categories",
        json={"name": f"Category {uuid.uuid4().hex[:6]}"},
        headers=admin_headers,
    )
    category_id = resp.json()["category_id"]
    resp = await client.post(
        "/medicines",
        json={
            "name": f"Medicine {uuid.uuid4().hex[:6]}",
            "price": "5.00",
            "category_id": category_id,
            "supplier_id": supplier_id,
            "stock_quantity": 0,
        },
        headers=admin_headers,
    )
    medicine_id = resp.json()["medicine_id"]
    resp = await client.post(
        "/batches",
        json={
            "medicine_id": medicine_id,
            "supplier_id": supplier_id,
            "quantity": 10,
            "expiry_date": "2099-12-31",
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text
    batch_id = resp.json()["batch_id"]
    barcode = resp.json()["barcode"]

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 201, resp.text
    order_id = resp.json()["order_id"]
    batches = resp.json()["items"][0]["batches"]
    assert len(batches) == 1
    assert batches[0]["batch_id"] == batch_id
    assert batches[0]["barcode"] == barcode
    assert batches[0]["supplier_name"] == supplier_name
    assert batches[0]["expiry_date"] == "2099-12-31"

    resp = await client.get(f"/orders/{order_id}", headers=auth_headers(customer_token))
    assert resp.status_code == 200
    assert resp.json()["items"][0]["batches"][0]["batch_id"] == batch_id

    resp = await client.get(
        f"/orders/{order_id}", headers=auth_headers(other_customer_token)
    )
    assert resp.status_code == 403


# The concurrent idempotency-key race (two requests, same key, neither has
# committed when the other checks) is covered in tests/test_order_service.py
# using separate sessions per "request" - reusing one shared session here
# (as this file's `client` fixture does) can't faithfully simulate the
# commit/rollback boundary the real bug and fix are both about.


async def test_prescription_required_medicine_rejects_order_without_one(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True
    )

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 400


async def test_prescription_required_medicine_rejects_unapproved_prescription(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True
    )

    resp = await client.post(
        "/prescriptions",
        files={"file": ("scan.jpg", b"fake-image-bytes", "image/jpeg")},
        headers=auth_headers(customer_token),
    )
    prescription_id = resp.json()["prescription_id"]

    payload = _order_payload(medicine_id)
    payload["prescription_id"] = prescription_id
    resp = await client.post(
        "/orders", json=payload, headers=auth_headers(customer_token)
    )
    assert resp.status_code == 400


async def test_prescription_cannot_be_used_by_a_different_customer(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, pharmacist_token = await make_user_with_token(UserRole.PHARMACIST)
    _, owner_token = await make_user_with_token(UserRole.CUSTOMER)
    _, other_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True
    )
    prescription_id = await _upload_and_approve_prescription(
        client, owner_token, pharmacist_token
    )

    payload = _order_payload(medicine_id)
    payload["prescription_id"] = prescription_id
    resp = await client.post("/orders", json=payload, headers=auth_headers(other_token))
    assert resp.status_code == 403


async def test_order_with_approved_prescription_succeeds(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, pharmacist_token = await make_user_with_token(UserRole.PHARMACIST)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True
    )
    prescription_id = await _upload_and_approve_prescription(
        client, customer_token, pharmacist_token
    )

    payload = _order_payload(medicine_id)
    payload["prescription_id"] = prescription_id
    resp = await client.post(
        "/orders", json=payload, headers=auth_headers(customer_token)
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["prescription_id"] == prescription_id


async def test_completing_a_prescription_order_requires_the_pickup_code(
    client: AsyncClient,
    make_user_with_token: MakeUserWithToken,
    email_sender: RecordingEmailSender,
) -> None:
    """Regression/spec test for the order_pickup OTP flow: reaching `ready`
    on a prescription-gated order emails a pickup code, and `completed`
    cannot be reached without supplying the right one."""
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, pharmacist_token = await make_user_with_token(UserRole.PHARMACIST)
    customer, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True
    )
    prescription_id = await _upload_and_approve_prescription(
        client, customer_token, pharmacist_token
    )

    payload = _order_payload(medicine_id)
    payload["prescription_id"] = prescription_id
    resp = await client.post(
        "/orders", json=payload, headers=auth_headers(customer_token)
    )
    order_id = resp.json()["order_id"]

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "ready"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200

    # No code supplied at all.
    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400

    # Wrong code.
    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed", "pickup_code": "000000"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400

    # Right code, straight from the email the customer would have received.
    code = email_sender.last_code_for(customer.email)
    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed", "pickup_code": code},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"


async def test_order_without_prescription_items_completes_without_a_code(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "ready"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200

    resp = await client.patch(
        f"/orders/{order_id}/status",
        json={"status": "completed"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200


async def test_two_concurrent_prescription_orders_get_independent_pickup_codes(
    client: AsyncClient,
    make_user_with_token: MakeUserWithToken,
    email_sender: RecordingEmailSender,
) -> None:
    """Regression test: order_pickup codes are scoped per order_id, not just
    per destination. Without that scoping, marking a second prescription
    order "ready" for the same customer within the 60s resend cooldown would
    raise OtpCooldownError (both orders share one email), and completing one
    order could wrongly accept the other order's still-active code."""
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, pharmacist_token = await make_user_with_token(UserRole.PHARMACIST)
    customer, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(
        client, auth_headers(admin_token), requires_prescription=True, stock_quantity=10
    )
    prescription_id = await _upload_and_approve_prescription(
        client, customer_token, pharmacist_token
    )

    order_ids = []
    for _ in range(2):
        payload = _order_payload(medicine_id, 1)
        payload["prescription_id"] = prescription_id
        resp = await client.post(
            "/orders", json=payload, headers=auth_headers(customer_token)
        )
        assert resp.status_code == 201, resp.text
        order_ids.append(resp.json()["order_id"])

    codes = []
    for order_id in order_ids:
        resp = await client.patch(
            f"/orders/{order_id}/status",
            json={"status": "ready"},
            headers=auth_headers(admin_token),
        )
        assert resp.status_code == 200, resp.text
        codes.append(email_sender.last_code_for(customer.email))

    # Each order only accepts its own code, not the other order's.
    resp = await client.patch(
        f"/orders/{order_ids[0]}/status",
        json={"status": "completed", "pickup_code": codes[1]},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400

    resp = await client.patch(
        f"/orders/{order_ids[0]}/status",
        json={"status": "completed", "pickup_code": codes[0]},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200

    resp = await client.patch(
        f"/orders/{order_ids[1]}/status",
        json={"status": "completed", "pickup_code": codes[1]},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200


async def test_order_history_and_status_notification_reach_the_customer(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    order_id = resp.json()["order_id"]

    for status in ("ready", "completed"):
        resp = await client.patch(
            f"/orders/{order_id}/status",
            json={"status": status},
            headers=auth_headers(admin_token),
        )
        assert resp.status_code == 200, resp.text

    resp = await client.get(f"/orders/{order_id}", headers=auth_headers(customer_token))
    assert [h["status"] for h in resp.json()["history"]] == [
        "pending",
        "confirmed",
        "ready",
        "completed",
    ]

    resp = await client.get("/orders", headers=auth_headers(customer_token))
    (listed,) = [o for o in resp.json() if o["order_id"] == order_id]
    assert [h["status"] for h in listed["history"]] == [
        "pending",
        "confirmed",
        "ready",
        "completed",
    ]

    resp = await client.get("/notifications", headers=auth_headers(customer_token))
    related = [n for n in resp.json() if n["related_id"] == order_id]
    assert {n["type"] for n in related} == {"order_status"}
    assert {n["message_key"] for n in related} == {"order_status"}
    assert len(related) == 2


async def test_export_orders_returns_csv_with_header_and_data_row(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    medicine_id = await _setup_medicine(client, auth_headers(admin_token))

    resp = await client.post(
        "/orders",
        json=_order_payload(medicine_id),
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 201, resp.text
    order_id = resp.json()["order_id"]

    today = datetime.now(UTC).date().isoformat()
    resp = await client.get(
        "/orders/export",
        params={"from": today, "to": today},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")

    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == [
        "order_id",
        "customer_id",
        "status",
        "fulfillment_type",
        "total_amount",
        "created_at",
    ]
    assert any(row[0] == str(order_id) for row in rows[1:])


async def test_export_orders_rejects_customer(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    today = datetime.now(UTC).date().isoformat()
    resp = await client.get(
        "/orders/export",
        params={"from": today, "to": today},
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 403
