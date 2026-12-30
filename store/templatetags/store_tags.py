from django import template

register = template.Library()


@register.filter
def sold_by(product, user):
    """{% if product|sold_by:user %}: is this the viewer's own listing?"""
    return product.is_sold_by(user)
