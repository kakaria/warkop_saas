import pytest


@pytest.mark.django_db
def test_profile_patch_ignores_privileged_fields(
    api_client, owner_user, owner_membership_a, tenantA
):
    api_client.force_authenticate(user=owner_user)

    response = api_client.patch(
        "/api/v1/users/me/",
        {
            "full_name": "New Name",
            "is_superuser": True,
            "is_staff": True,
            "email": "hacker@example.test",
        },
        format="json",
        HTTP_X_TENANT_ID=str(tenantA.id),
    )

    assert response.status_code == 200
    owner_user.refresh_from_db()
    assert owner_user.full_name == "New Name"
    assert owner_user.is_superuser is False
    assert owner_user.is_staff is False
    assert owner_user.email == "user1@test.com"
