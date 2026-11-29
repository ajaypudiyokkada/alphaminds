from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.conf import settings
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import include, path

import programs.views as program_views
from frontend.auth_views import SiteLoginView, SiteLogoutView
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
    # our login/logout first; the rest of django.contrib.auth.urls (password reset/change) follows
    path("accounts/login/", SiteLoginView.as_view(), name="login"),
    path("login/", SiteLoginView.as_view()),
    path("accounts/logout/", SiteLogoutView.as_view(), name="logout"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("staff/reports/<int:report_id>/download/", program_views.download_report, name="report_download"),
    path("summaries/<int:summary_id>/", program_views.summary_view, name="summary_view"),
    path("summaries/<int:summary_id>/pdf/", program_views.summary_pdf, name="summary_pdf"),
    path("summaries/<int:summary_id>/reference/", program_views.summary_reference, name="summary_reference"),
    path("api/v1/", include("api.urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    ]
