"""Shared filtering, sorting and paging for the shop, category and search pages."""

from django.core.paginator import Paginator

from .forms import ProductFilterForm

PAGE_SIZE = 12


def paginate(request, queryset):
    return Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))


def browse(request, products, without=()):
    """Template context for a product listing, driven by the GET parameters.

    `without` names filters that don't apply to the page, e.g. "category" on a
    category page. Invalid values are ignored, so a bad URL never fails.
    """
    applied = ProductFilterForm(request.GET, without=without).applied()
    products = products.matching(
        query=applied.get("q", ""),
        category=applied.get("category"),
        condition=applied.get("condition"),
        min_price=applied.get("min_price"),
        max_price=applied.get("max_price"),
        in_stock=applied.get("in_stock", False),
    ).sorted_for_shop(applied.get("sort"))
    return {
        "page": paginate(request, products),
        # Unbound, so it shows what was applied and not what was rejected.
        "filters": ProductFilterForm(initial=applied, without=without),
        "applied": applied,
        "filter_count": len(applied.keys() - {"q", "sort"}),
    }
