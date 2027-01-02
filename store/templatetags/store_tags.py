import json
from urllib.parse import urlencode, urljoin

from django import template
from django.conf import settings
from django.templatetags.static import static

from store import money

register = template.Library()


@register.filter
def sold_by(product, user):
    """{% if product|sold_by:user %}: is this the viewer's own listing?"""
    return product.is_sold_by(user)


@register.filter
def rupees(amount):
    return "" if amount in (None, "") else money.rupees(amount)


@register.filter
def absolute(url):
    """A full address on SITE_URL. Addresses that are already full stay as they are."""
    return urljoin(settings.SITE_URL + "/", str(url))


@register.filter
def photo_urls(product):
    """A JSON list of photo addresses, cover first. Empty with fewer than two."""
    photos = product.gallery
    return json.dumps([p.image.url for p in photos]) if len(photos) > 1 else ""


@register.inclusion_tag("includes/share_button.html")
def share_button(product, wide=False):
    url = absolute(product.get_absolute_url())
    text = f"{product.name} for {money.rupees(product.price)} on {settings.SITE_NAME}"
    return {
        "product": product, "wide": wide, "url": url, "text": text,
        "whatsapp": "https://wa.me/?" + urlencode({"text": f"{text}\n{url}"}),
        "telegram": "https://t.me/share/url?" + urlencode({"url": url, "text": text}),
    }


@register.inclusion_tag("includes/social_tags.html", takes_context=True)
def social_tags(context, product=None):
    """Open Graph and Twitter tags.

    Never add seller details or the seller's description: descriptions can hold
    e-mail addresses, and previews are copied to other sites.
    """
    tags = {
        "site_name": settings.SITE_NAME, "type": "website", "title": settings.SITE_NAME,
        "description": "Everything campus life needs. Buy and sell with verified "
                       "college students.",
        "image": absolute(static("img/og-default.png")), "product": product,
    }
    if product is None:
        tags["url"] = absolute(context["request"].path)
        return tags
    off = product.discount_percent
    price = money.rupees(product.price) + (f" ({off}% off)" if off else "")
    tags.update(
        type="product", title=product.name, url=absolute(product.get_absolute_url()),
        description=f"{price} · {product.get_condition_display()} · "
                    f"Buy it on {settings.SITE_NAME}",
    )
    if product.image:
        tags["image"] = absolute(product.image.url)
    return tags
