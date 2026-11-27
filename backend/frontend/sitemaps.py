"""sitemap.xml for the public site. URLs use the request's own domain (thealphaminds.com or .in),
so no Site record or hard-coded host is needed (django.contrib.sites is not installed)."""
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from core.pillars import PILLARS


class StaticPagesSitemap(Sitemap):
    changefreq = "monthly"

    # (url name, priority)
    _pages = [
        ("frontend:home", 1.0),
        ("frontend:enquire", 0.8),
        ("frontend:contact_page", 0.6),
        # TODO: add back when real policy text is published
        # ("frontend:privacy", 0.3),
        # ("frontend:terms", 0.3),
    ]

    def items(self):
        return self._pages

    def location(self, item):
        return reverse(item[0])

    def priority(self, item):
        return item[1]


class PillarsSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.8

    def items(self):
        return PILLARS

    def location(self, pillar):
        return reverse("frontend:pillar_detail", args=[pillar["slug"]])


sitemaps = {"pages": StaticPagesSitemap, "pillars": PillarsSitemap}
