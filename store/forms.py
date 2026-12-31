from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Q

from .models import Category, Product

# Vercel refuses requests over 4.5 MB. static/js/photo-resize.js shrinks bigger
# photos in the browser before they are sent.
MAX_PHOTO_BYTES = 4 * 1024 * 1024


def _add_bootstrap_classes(form):
    for field in form.fields.values():
        if isinstance(field.widget, forms.CheckboxInput):
            css = "form-check-input"
        elif isinstance(field.widget, forms.Select):
            css = "form-select"
        else:
            css = "form-control"
        field.widget.attrs.setdefault("class", css)


class ProductForm(forms.ModelForm):
    """Form students use to list an item. Status fields are never exposed."""

    class Meta:
        model = Product
        fields = ["category", "name", "condition", "description", "location",
                  "price", "stock", "image"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "location": forms.TextInput(
                attrs={"placeholder": "e.g. Hostel B or Main Library"}
            ),
        }
        help_texts = {
            "location": "Where buyers can collect the item. Everyone can see this, "
                        "so leave out your room number."
        }
        labels = {"price": "Price (₹)", "stock": "Quantity available"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("description", "location"):
            self.fields[name].required = True
        # A listing may keep a category that was deactivated after it was made.
        self.fields["category"].queryset = Category.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.category_id)
        )
        self.fields["category"].empty_label = "Choose a category"
        self.fields["image"].help_text = "Resized to 600×600 automatically."
        self.fields["image"].widget.attrs["data-max-bytes"] = MAX_PHOTO_BYTES
        _add_bootstrap_classes(self)

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if isinstance(image, UploadedFile) and image.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("Choose a photo smaller than 4 MB.")
        return image


class ProductFilterForm(forms.Form):
    """GET parameters shared by the shop, category and search pages."""

    SORT_CHOICES = [
        ("", "Newest first"),
        ("price_asc", "Price: low to high"),
        ("price_desc", "Price: high to low"),
    ]

    q = forms.CharField(max_length=100, required=False, widget=forms.HiddenInput)
    sort = forms.ChoiceField(choices=SORT_CHOICES, required=False, label="Sort by")
    category = forms.ModelChoiceField(
        Category.objects.filter(is_active=True), to_field_name="slug",
        required=False, empty_label="All categories",
    )
    condition = forms.ChoiceField(
        choices=[("", "Any condition"), *Product.Condition.choices], required=False
    )
    min_price = forms.DecimalField(
        min_value=0, max_digits=10, decimal_places=2, required=False,
        label="Min price (₹)",
    )
    max_price = forms.DecimalField(
        min_value=0, max_digits=10, decimal_places=2, required=False,
        label="Max price (₹)",
    )
    in_stock = forms.BooleanField(required=False, label="In stock only")

    def __init__(self, *args, without=(), **kwargs):
        kwargs.setdefault("auto_id", "filter_%s")
        super().__init__(*args, **kwargs)
        for name in without:
            del self.fields[name]
        _add_bootstrap_classes(self)

    def applied(self):
        """The valid, non-empty filters; anything invalid is dropped."""
        self.is_valid()
        return {
            name: value for name, value in self.cleaned_data.items()
            if value not in (None, "", False)
        }
