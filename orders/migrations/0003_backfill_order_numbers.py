from django.db import migrations
from django.utils import timezone

from orders.numbers import generate_order_number


def forwards(apps, schema_editor):
    Order = apps.get_model("orders", "Order")
    used = set(Order.objects.exclude(number=None).values_list("number", flat=True))
    for pk, created in Order.objects.filter(number=None).values_list("pk", "created"):
        number = generate_order_number(timezone.localdate(created))
        while number in used:
            number = generate_order_number(timezone.localdate(created))
        used.add(number)
        Order.objects.filter(pk=pk).update(number=number)


class Migration(migrations.Migration):

    dependencies = [("orders", "0002_order_number")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
