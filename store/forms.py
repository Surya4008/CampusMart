from django import forms

from .models import Category, Product


class ProductForm(forms.ModelForm):
    """Form students use to list an item. Status fields are never exposed."""

    new_category = forms.CharField(
        max_length=60,
        required=False,
        label="…or create a new category",
        help_text="Optional. If filled in, this wins over the dropdown.",
    )

    class Meta:
        model = Product
        fields = ["category", "new_category", "name", "description", "price",
                  "stock", "image"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}
        labels = {"price": "Price (₹)", "stock": "Quantity available"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].required = False
        self.fields["category"].queryset = Category.objects.all()
        self.fields["category"].empty_label = "Choose a category"
        self.fields["image"].help_text = "Resized to 600×600 automatically."
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault("class", "form-select")
            else:
                field.widget.attrs.setdefault("class", "form-control")

    def clean_new_category(self):
        return " ".join(self.cleaned_data.get("new_category", "").split())

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("new_category") and not cleaned.get("category"):
            self.add_error("category", "Choose a category or create a new one.")
        return cleaned

    def save(self, commit=True):
        new_name = self.cleaned_data.get("new_category")
        if new_name:
            category, _ = Category.get_or_create_by_name(new_name)
            self.instance.category = category
        return super().save(commit=commit)


class SearchForm(forms.Form):
    q = forms.CharField(max_length=100, required=False)
    category = forms.SlugField(required=False)
