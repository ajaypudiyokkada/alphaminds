from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.conf import settings
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import include, path

from frontend.sitemaps import sitemaps
from frontend.views import robots_txt
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

def favicon(request):
    """Browsers ask for /favicon.ico on pages without <link rel=icon> (admin, API docs)."""
    return redirect(static("landing/branding/favicon.ico"), permanent=True)


urlpatterns = [
    path("favicon.ico", favicon),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="django.contrib.sitemaps.views.sitemap"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("admin/", admin.site.urls),
    path("", include("frontend.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("api/v1/", include("api.urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    ]
