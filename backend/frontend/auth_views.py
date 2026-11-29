"""Login and logout views for the public site."""
from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView


class SiteLoginView(LoginView):
    """Logged-in users who open the login page go straight to the role router (or a safe ?next=)."""

    redirect_authenticated_user = True


class SiteLogoutView(LogoutView):
    """POST only (Django 5 rejects GET). Returns to the landing page with a confirmation message."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You've been logged out.")  # stored in the cookie, the session was just flushed
        return response
