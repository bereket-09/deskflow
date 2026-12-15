# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Knowledge base: articles per desk with categories, search, and suggestions for the customer portal."""

import re

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.support.models import KBArticle, KBCategory, SupportDesk
from plane.support.services.tickets import sanitize_html
from plane.support.views.base import SupportTeamView, paginate
from plane.support.views.portal import NOT_FOUND, PortalView

TAG = re.compile(r"<[^>]+>")


def plain(html, limit=200):
    return re.sub(r"\s+", " ", TAG.sub(" ", html or "")).strip()[:limit]


def search_articles(qs, query):
    """Every word must appear in the title or body; title hits rank first."""
    words = [w for w in re.split(r"\W+", (query or "").lower()) if len(w) >= 2][:8]
    for w in words:
        qs = qs.filter(Q(title__icontains=w) | Q(body_html__icontains=w))
    return qs, words


def article_payload(a, body=True):
    data = {
        "id": str(a.id),
        "title": a.title,
        "desk": str(a.desk_id) if a.desk_id else None,
        "category": str(a.category_id) if a.category_id else None,
        "category_name": a.category.name if a.category_id else None,
        "status": a.status,
        "is_internal": a.is_internal,
        "excerpt": plain(a.body_html),
        "author": (a.author.display_name or a.author.email) if a.author_id else "",
        "published_at": a.published_at,
        "updated_at": a.updated_at,
        "view_count": a.view_count,
    }
    if body:
        data["body_html"] = a.body_html
    return data


class CategoryListView(SupportTeamView):
    def get(self, request, slug):
        qs = KBCategory.objects.filter(workspace=self.workspace)
        return Response(
            [
                {"id": str(c.id), "name": c.name, "desk": str(c.desk_id) if c.desk_id else None,
                 "sort_order": c.sort_order, "article_count": c.articles.count()}
                for c in qs
            ]
        )

    def post(self, request, slug):
        name = str(request.data.get("name", "")).strip()[:128]
        if not name:
            return Response({"name": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        desk = None
        if request.data.get("desk"):
            desk = SupportDesk.objects.filter(workspace=self.workspace, pk=request.data["desk"]).first()
            if desk is None:
                return Response({"desk": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
        c = KBCategory.objects.create(workspace=self.workspace, name=name, desk=desk)
        return Response({"id": str(c.id), "name": c.name, "desk": str(desk.id) if desk else None}, status=201)


class CategoryDetailView(SupportTeamView):
    def patch(self, request, slug, pk):
        c = KBCategory.objects.filter(workspace=self.workspace, pk=pk).first()
        if c is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if str(request.data.get("name", "")).strip():
            c.name = str(request.data["name"]).strip()[:128]
        if "sort_order" in request.data:
            c.sort_order = int(request.data["sort_order"] or 0)
        c.save()
        return Response({"id": str(c.id), "name": c.name})

    def delete(self, request, slug, pk):
        c = KBCategory.objects.filter(workspace=self.workspace, pk=pk).first()
        if c is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        c.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _apply(self, article, data):
    """Copy writable fields from a request; returns an error Response or None."""
    if "title" in data:
        title = str(data["title"]).strip()[:255]
        if not title:
            return Response({"title": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        article.title = title
    if "body_html" in data:
        article.body_html = sanitize_html(data["body_html"])
    if "is_internal" in data:
        article.is_internal = bool(data["is_internal"])
    if "desk" in data:
        if data["desk"]:
            desk = SupportDesk.objects.filter(workspace=self.workspace, pk=data["desk"]).first()
            if desk is None:
                return Response({"desk": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
            article.desk = desk
        else:
            article.desk = None
    if "category" in data:
        if data["category"]:
            cat = KBCategory.objects.filter(workspace=self.workspace, pk=data["category"]).first()
            if cat is None:
                return Response({"category": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
            article.category = cat
        else:
            article.category = None
    if "status" in data:
        if data["status"] not in (KBArticle.DRAFT, KBArticle.PUBLISHED):
            return Response({"status": ["Use draft or published"]}, status=status.HTTP_400_BAD_REQUEST)
        if data["status"] == KBArticle.PUBLISHED and article.status != KBArticle.PUBLISHED:
            article.published_at = timezone.now()
        article.status = data["status"]
    return None


class ArticleListView(SupportTeamView):
    def get(self, request, slug):
        qs = KBArticle.objects.filter(workspace=self.workspace).select_related("category", "author")
        p = request.query_params
        if p.get("desk"):
            qs = qs.filter(Q(desk_id=p["desk"]) | Q(desk__isnull=True))
        if p.get("category"):
            qs = qs.filter(category_id=p["category"])
        if p.get("status") in (KBArticle.DRAFT, KBArticle.PUBLISHED):
            qs = qs.filter(status=p["status"])
        qs, _ = search_articles(qs, p.get("q"))
        page, meta = paginate(request, qs.order_by("title"))
        return Response({"results": [article_payload(a, body=False) for a in page], **meta})

    def post(self, request, slug):
        article = KBArticle(workspace=self.workspace, author=request.user, title="", body_html="<p></p>")
        err = _apply(self, article, request.data)
        if err:
            return err
        if not article.title:
            return Response({"title": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        article.save()
        return Response(article_payload(article), status=status.HTTP_201_CREATED)


class ArticleDetailView(SupportTeamView):
    def _get(self, pk):
        return KBArticle.objects.filter(workspace=self.workspace, pk=pk).select_related("category", "author").first()

    def get(self, request, slug, pk):
        a = self._get(pk)
        return Response(article_payload(a)) if a else Response(status=status.HTTP_404_NOT_FOUND)

    def patch(self, request, slug, pk):
        a = self._get(pk)
        if a is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        err = _apply(self, a, request.data)
        if err:
            return err
        a.save()
        return Response(article_payload(a))

    def delete(self, request, slug, pk):
        a = self._get(pk)
        if a is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        a.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- portal side


class PortalArticleMixin:
    def visible(self):
        desk_ids = list(self.portal_desks().values_list("id", flat=True))
        return KBArticle.objects.filter(
            workspace_id=self.contact.workspace_id, status=KBArticle.PUBLISHED, is_internal=False
        ).filter(Q(desk__isnull=True) | Q(desk_id__in=desk_ids))


class PortalArticleListView(PortalArticleMixin, PortalView):
    def get(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        qs = self.visible().select_related("category")
        if request.query_params.get("desk"):
            qs = qs.filter(Q(desk_id=request.query_params["desk"]) | Q(desk__isnull=True))
        qs, _ = search_articles(qs, request.query_params.get("q"))
        page, meta = paginate(request, qs.order_by("title"))
        return Response({"results": [article_payload(a, body=False) for a in page], **meta})


class PortalArticleSuggestView(PortalArticleMixin, PortalView):
    """Up to five published articles that match what the client is typing for a new ticket."""

    def get(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        query = request.query_params.get("q", "")
        words = [w for w in re.split(r"\W+", query.lower()) if len(w) >= 3][:8]
        if not words:
            return Response([])
        qs = self.visible().select_related("category")
        if request.query_params.get("desk"):
            qs = qs.filter(Q(desk_id=request.query_params["desk"]) | Q(desk__isnull=True))
        cond = Q()
        for w in words:
            cond |= Q(title__icontains=w) | Q(body_html__icontains=w)
        scored = []
        for a in qs.filter(cond)[:100]:
            title, body = a.title.lower(), a.body_html.lower()
            score = sum(3 for w in words if w in title) + sum(1 for w in words if w in body)
            scored.append((score, a))
        scored.sort(key=lambda t: (-t[0], t[1].title))
        return Response([article_payload(a, body=False) for _, a in scored[:5]])


class PortalArticleDetailView(PortalArticleMixin, PortalView):
    def get(self, request, contact_id, article_id):
        if self.contact is None:
            return NOT_FOUND
        a = self.visible().filter(pk=article_id).select_related("category", "author").first()
        if a is None:
            return NOT_FOUND
        KBArticle.objects.filter(pk=a.pk).update(view_count=a.view_count + 1)
        return Response(article_payload(a))
