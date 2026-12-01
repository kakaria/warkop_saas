from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from tenants.permissions import IsAuthenticatedAndHasTenant

# Endpoint yang memang publik (tanpa login).
PUBLIC_VIEWS = {
    "TenantRegisterView",
    "CustomLoginView",
    "CustomTokenRefreshView",
    "SpectacularAPIView",
    "SpectacularSwaggerView",
}

# Endpoint yang cukup login saja, tanpa cek keanggotaan tenant.
# Diisi setelah ditinjau satu per satu.
LOGIN_ONLY_VIEWS = set("ProfileView")


def _api_view_classes(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _api_view_classes(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            view_class = getattr(pattern.callback, "cls", None)
            if view_class is not None and issubclass(view_class, APIView):
                yield view_class


def _all_api_views():
    return {v.__name__: v for v in _api_view_classes(get_resolver().url_patterns)}


def test_no_endpoint_is_public_by_accident():
    open_views = {
        name
        for name, view in _all_api_views().items()
        if not view.permission_classes or AllowAny in view.permission_classes
    }

    assert open_views == PUBLIC_VIEWS


def test_non_public_views_check_tenant_membership():
    login_only = {
        name
        for name, view in _all_api_views().items()
        if name not in PUBLIC_VIEWS
        and not any(
            issubclass(p, IsAuthenticatedAndHasTenant) for p in view.permission_classes
        )
    }

    assert login_only == LOGIN_ONLY_VIEWS
