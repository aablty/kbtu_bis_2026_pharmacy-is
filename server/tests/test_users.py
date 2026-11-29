import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password
from src.models.enums import UserRole
from src.models.user import User
from src.repositories.user_repository import UserRepository
from tests.conftest import MakeUserWithToken


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_search_users_by_name_or_email_case_insensitive(
    client: AsyncClient,
    db_session: AsyncSession,
    make_user_with_token: MakeUserWithToken,
) -> None:
    unique = uuid.uuid4().hex[:8]
    target = User(
        email=f"zendaya-{unique}@example.com",
        password_hash=hash_password("irrelevant-password-1"),
        full_name=f"Zendaya Target {unique}",
        role=UserRole.CUSTOMER,
        email_verified_at=datetime.now(UTC),
    )
    UserRepository(db_session).add(target)
    await db_session.commit()

    _, cashier_token = await make_user_with_token(UserRole.CASHIER)

    resp = await client.get(
        f"/users/search?q={unique.upper()}", headers=auth_headers(cashier_token)
    )
    assert resp.status_code == 200, resp.text
    results = resp.json()
    assert any(r["user_id"] == target.user_id for r in results)
    match = next(r for r in results if r["user_id"] == target.user_id)
    assert match["email"] == target.email
    assert match["full_name"] == target.full_name


async def test_search_users_excludes_staff_accounts(
    client: AsyncClient,
    db_session: AsyncSession,
    make_user_with_token: MakeUserWithToken,
) -> None:
    staff_user, cashier_token = await make_user_with_token(UserRole.PHARMACIST)
    search_term = staff_user.email.split("@")[0]

    resp = await client.get(
        f"/users/search?q={search_term}", headers=auth_headers(cashier_token)
    )
    assert resp.status_code == 200, resp.text
    assert not any(r["user_id"] == staff_user.user_id for r in resp.json())


async def test_search_users_requires_staff_role(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CUSTOMER)

    resp = await client.get("/users/search?q=anything", headers=auth_headers(token))
    assert resp.status_code == 403


async def test_update_profile_trims_name(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CUSTOMER)

    resp = await client.patch(
        "/users/me",
        json={"full_name": "  Ada Lovelace  "},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["full_name"] == "Ada Lovelace"


async def test_update_profile_blank_name_clears_it(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CUSTOMER)

    resp = await client.patch(
        "/users/me", json={"full_name": "   "}, headers=auth_headers(token)
    )
    assert resp.status_code == 200
    assert resp.json()["full_name"] is None


async def test_update_notification_prefs(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CUSTOMER)
    headers = auth_headers(token)

    resp = await client.get("/users/me", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["notify_email"] is True
    assert resp.json()["notify_whatsapp"] is False

    resp = await client.patch(
        "/users/me/notification-prefs",
        json={"notify_whatsapp": True, "notify_email": False},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["notify_whatsapp"] is True
    assert body["notify_email"] is False

    # Partial update only touches the field given.
    resp = await client.patch(
        "/users/me/notification-prefs", json={"notify_email": True}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["notify_email"] is True
    assert body["notify_whatsapp"] is True


async def test_change_password_checks_current_then_works_for_login(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    user, token = await make_user_with_token(UserRole.CUSTOMER)
    headers = auth_headers(token)

    resp = await client.post(
        "/users/me/password",
        json={"current_password": "wrong-password", "new_password": "brand-new-pass-1"},
        headers=headers,
    )
    assert resp.status_code == 400

    resp = await client.post(
        "/users/me/password",
        json={
            "current_password": "irrelevant-password-1",
            "new_password": "brand-new-pass-1",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text

    resp = await client.post(
        "/auth/login", json={"email": user.email, "password": "brand-new-pass-1"}
    )
    assert resp.status_code == 200, resp.text


async def test_admin_list_users_search_and_role_filter(
    client: AsyncClient,
    db_session: AsyncSession,
    make_user_with_token: MakeUserWithToken,
) -> None:
    unique = uuid.uuid4().hex[:8]
    target = User(
        email=f"pharma-admin-target-{unique}@example.com",
        full_name=f"Target Pharmacist {unique}",
        role=UserRole.PHARMACIST,
        email_verified_at=datetime.now(UTC),
    )
    UserRepository(db_session).add(target)
    await db_session.commit()

    _, admin_token = await make_user_with_token(UserRole.ADMIN)

    resp = await client.get(
        f"/admin/users?q={unique}&role=pharmacist", headers=auth_headers(admin_token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert any(u["user_id"] == target.user_id for u in body["items"])
    assert "password_hash" not in body["items"][0]


async def test_admin_list_users_requires_admin_role(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, token = await make_user_with_token(UserRole.CASHIER)

    resp = await client.get("/admin/users", headers=auth_headers(token))
    assert resp.status_code == 403


async def test_admin_get_user_detail(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    target, _ = await make_user_with_token(UserRole.CUSTOMER)
    _, admin_token = await make_user_with_token(UserRole.ADMIN)

    resp = await client.get(
        f"/admin/users/{target.user_id}", headers=auth_headers(admin_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["email"] == target.email


async def test_admin_can_change_role_and_deactivate_user(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    target, target_token = await make_user_with_token(UserRole.CUSTOMER)
    _, admin_token = await make_user_with_token(UserRole.ADMIN)

    resp = await client.patch(
        f"/admin/users/{target.user_id}",
        json={"role": "pharmacist"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "pharmacist"

    resp = await client.patch(
        f"/admin/users/{target.user_id}",
        json={"is_active": False},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_active"] is False

    # Deactivated user's own token is now rejected by get_current_user.
    resp = await client.get("/users/me", headers=auth_headers(target_token))
    assert resp.status_code == 401

    # Deactivated user also can't log in with their password.
    resp = await client.post(
        "/auth/login",
        json={"email": target.email, "password": "irrelevant-password-1"},
    )
    assert resp.status_code == 403


async def test_admin_cannot_demote_or_deactivate_self(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    admin, admin_token = await make_user_with_token(UserRole.ADMIN)
    headers = auth_headers(admin_token)

    resp = await client.patch(
        f"/admin/users/{admin.user_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert resp.status_code == 400

    resp = await client.patch(
        f"/admin/users/{admin.user_id}",
        json={"role": "customer"},
        headers=headers,
    )
    assert resp.status_code == 400


async def test_admin_update_user_not_found(
    client: AsyncClient, make_user_with_token: MakeUserWithToken
) -> None:
    _, admin_token = await make_user_with_token(UserRole.ADMIN)

    resp = await client.patch(
        "/admin/users/999999999",
        json={"role": "cashier"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 404


async def test_google_only_account_cannot_change_password(
    client: AsyncClient,
    db_session: AsyncSession,
    make_user_with_token: MakeUserWithToken,
) -> None:
    user, token = await make_user_with_token(UserRole.CUSTOMER)
    user.password_hash = None
    await db_session.commit()

    resp = await client.post(
        "/users/me/password",
        json={
            "current_password": "irrelevant-password-1",
            "new_password": "brand-new-pass-1",
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 400
    assert "no password" in resp.json()["detail"]
