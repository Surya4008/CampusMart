from django import forms
from django.db import transaction
from django.db.models import Q
from django.utils.html import format_html_join

from .models import Category, Product, Report
from .photos import MAX_PHOTO_BYTES, MAX_PHOTOS, process_photo

ACCEPT = "image/jpeg,image/png,image/webp,image/gif"


def _add_bootstrap_classes(form):
    for field in form.fields.values():
        if isinstance(field.widget, forms.CheckboxInput):
            css = "form-check-input"
        elif isinstance(field.widget, forms.Select):
            css = "form-select"
        else:
            css = "form-control"
        field.widget.attrs.setdefault("class", css)


class PhotoField(forms.FileField):
    """One uploaded photo, checked and made square."""

    def clean(self, data, initial=None):
        file = super().clean(data, initial)
        return process_photo(file) if data and file else file


class MultiplePhotoInput(forms.FileInput):
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        return files.getlist(name) if hasattr(files, "getlist") else files.get(name)


class MultiplePhotoField(PhotoField):
    """Up to MAX_PHOTOS uploaded photos, as a list."""

    widget = MultiplePhotoInput

    def clean(self, data, initial=None):
        files = data or []
        if len(files) > MAX_PHOTOS:
            raise forms.ValidationError(f"Add up to {MAX_PHOTOS} photos.")
        cleaned = [super(MultiplePhotoField, self).clean(file) for file in files]
        if sum(file.size for file in files) > MAX_PHOTO_BYTES:
            raise forms.ValidationError(
                "These photos are over 4 MB together. Choose smaller ones."
            )
        return cleaned


class CategoryField(forms.ModelChoiceField):
    """Shows subcategories as "Electronics › Laptops"."""

    def __init__(self, queryset, **kwargs):
        super().__init__(queryset.grouped(), **kwargs)

    def label_from_instance(self, category):
        return category.full_name


class ProductForm(forms.ModelForm):
    """Form students use to list an item. Status fields are never exposed.

    Besides the new files in `photos`, the form reads position-<id> and remove
    for each saved photo, and position-new-<n> for each new one. See
    templates/seller/_photo_fields.html.
    """

    category = CategoryField(Category.objects.all(), empty_label="Choose a category")
    photos = MultiplePhotoField(required=False, label="Add photos")

    class Meta:
        model = Product
        fields = ["category", "name", "condition", "description", "location",
                  "actual_price", "price", "stock"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "location": forms.TextInput(
                attrs={"placeholder": "e.g. Hostel B or Main Library"}
            ),
        }
        help_texts = {
            "location": "Where buyers can collect the item. Everyone can see this, "
                        "so leave out your room number.",
            "actual_price": "The original price or MRP. If there is no discount, "
                            "enter the same amount as the current price.",
            "price": "What the buyer pays.",
        }
        labels = {"actual_price": "Actual price (₹)", "price": "Current price (₹)",
                  "stock": "Quantity available"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("description", "location", "actual_price"):
            self.fields[name].required = True
        # A listing may keep a category that was deactivated after it was made.
        active = Category.objects.active().values("pk")
        self.fields["category"].queryset = Category.objects.filter(
            Q(pk__in=active) | Q(pk=self.instance.category_id)
        ).grouped()
        # static/js/category-rules.js shows only the chosen category's rule.
        self.fields["category"].help_text = format_html_join(
            "", '<span class="cm-rule" data-rule-for="{}"><strong>{}:</strong> {}</span>',
            [(c.pk, c.full_name, c.rule)
             for c in self.fields["category"].queryset if c.rule],
        )
        self.saved_photos = []
        if self.instance.pk:
            self.instance.adopt_cover()
            self.saved_photos = list(self.instance.photos.all())
        self.fields["photos"].widget.attrs.update(
            {"accept": ACCEPT, "aria-describedby": "photos-help"}
        )
        if not self.saved_photos:
            self.fields["photos"].widget.attrs["required"] = True
        _add_bootstrap_classes(self)

    max_photos = MAX_PHOTOS
    max_photo_bytes = MAX_PHOTO_BYTES

    def _position(self, key, default):
        value = self.data.get(f"position-{key}", "")
        return int(value) if value.isdecimal() and len(value) < 4 else default

    @property
    def photo_tiles(self):
        """The saved photos with the position and removal the seller chose."""
        removed = self.data.getlist("remove") if self.is_bound else []
        return [
            {"photo": photo, "position": self._position(photo.pk, number),
             "number": number, "removed": str(photo.pk) in removed}
            for number, photo in enumerate(self.saved_photos, start=1)
        ]

    def clean(self):
        cleaned = super().clean()
        if "photos" not in cleaned:  # it already has an error
            return cleaned
        placed = []
        for tile in self.photo_tiles:
            if not tile["removed"]:
                # Typing 1 puts a photo before the one already there, and typing
                # a later number puts it after.
                moved = tile["position"] - tile["number"]
                tie = (moved > 0) - (moved < 0)
                placed.append((tile["position"], tie, tile["photo"]))
        for index, file in enumerate(cleaned["photos"]):
            placed.append((self._position(f"new-{index}", 1000), 0, file))
        placed.sort(key=lambda row: row[:2])
        self.chosen_photos = [photo for _, _, photo in placed]
        if not self.chosen_photos:
            self.add_error("photos", "Add at least one photo.")
        elif len(self.chosen_photos) > MAX_PHOTOS:
            self.add_error(
                "photos",
                f"A listing can have up to {MAX_PHOTOS} photos. Remove some.",
            )
        return cleaned

    @transaction.atomic
    def save_listing(self, seller):
        """Save the product and its photos, waiting for review again."""
        product = self.save(commit=False)
        product.seller = seller
        product.status = Product.Status.PENDING
        product.rejected_reason = ""
        product.save()
        product.set_photos(self.chosen_photos)
        return product


class ReportForm(forms.ModelForm):
    class Meta:
        model = Report
        fields = ["reason", "details"]
        widgets = {"details": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _add_bootstrap_classes(self)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("reason") == Report.Reason.OTHER and not cleaned.get("details"):
            self.add_error("details", "Tell us what is wrong.")
        return cleaned


class ProductFilterForm(forms.Form):
    """GET parameters shared by the shop, category and search pages."""

    SORT_CHOICES = [
        ("", "Newest first"),
        ("price_asc", "Price: low to high"),
        ("price_desc", "Price: high to low"),
        ("discount", "Biggest discount"),
    ]

    q = forms.CharField(max_length=100, required=False, widget=forms.HiddenInput)
    sort = forms.ChoiceField(choices=SORT_CHOICES, required=False, label="Sort by")
    category = CategoryField(
        Category.objects.active(), to_field_name="slug",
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
