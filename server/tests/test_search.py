import uuid

from httpx import AsyncClient

from src.models.enums import UserRole
from tests.conftest import MakeUserWithToken


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _create_medicine(client: AsyncClient, admin_headers: dict[str, str]) -> dict:
    unique = uuid.uuid4().hex[:8]
    resp = await client.post(
        "/suppliers", json={"name": f"Supplier {unique}"}, headers=admin_headers
    )
    supplier_id = resp.json()["supplier_id"]
    resp = await client.post(
        "/categories", json={"name": f"Category {unique}"}, headers=admin_headers
    )
    category_id = resp.json()["category_id"]

    name = f"Zyrtexamol {unique}"
    resp = await client.post(
        "/medicines",
        json={
            "name": name,
            "price": "9.99",
            "category_id": category_id,
            "supplier_id": supplier_id,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text
    return {"name": name, **resp.json()}


async def _place_order(
    client: AsyncClient, admin_headers: dict[str, str], customer_token: str
) -> int:
    medicine = await _create_medicine(client, admin_headers)
    resp = await client.post(
        "/batches",
        json={
            "medicine_id": medicine["medicine_id"],
            "supplier_id": medicine["supplier_id"],
            "quantity": 5,
            "expiry_date": "2099-12-31",
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text

    resp = await client.post(
        "/orders",
        json={
            "items": [{"medicine_id": medicine["medicine_id"], "quantity": 1}],
            "fulfillment_type": "pickup",
            "payment_method": "card_simulated",
        },
        headers=auth_headers(customer_token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["order_id"]


async def test_combined_search_matches_medicine_by_name(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    medicine = await _create_medicine(client, auth_headers(admin_token))

    resp = await client.get(
        "/search", params={"q": medicine["name"]}, headers=auth_headers(admin_token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(m["medicine_id"] == medicine["medicine_id"] for m in body["medicines"])
    assert body["orders"] == []
    assert body["prescriptions"] == []


async def test_combined_search_matches_order_by_id_and_scopes_to_owner(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)
    _, customer_token = await make_user_with_token(UserRole.CUSTOMER)
    _, other_customer_token = await make_user_with_token(UserRole.CUSTOMER)
    order_id = await _place_order(client, auth_headers(admin_token), customer_token)

    resp = await client.get(
        f"/search?q={order_id}", headers=auth_headers(customer_token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(o["order_id"] == order_id for o in body["orders"])

    # A different customer's own-scoped search must not see someone else's order.
    resp = await client.get(
        f"/search?q={order_id}", headers=auth_headers(other_customer_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["orders"] == []

    # Staff aren't scoped - they see it too.
    resp = await client.get(f"/search?q={order_id}", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    assert any(o["order_id"] == order_id for o in resp.json()["orders"])


async def test_combined_search_returns_empty_groups_for_no_match(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CUSTOMER)
    unique = uuid.uuid4().hex

    resp = await client.get(f"/search?q={unique}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {"medicines": [], "orders": [], "prescriptions": []}
