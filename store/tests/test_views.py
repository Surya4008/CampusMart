from django.test import TestCase, override_settings
from django.urls import reverse

from store.models import Category

from .factories import make_admin, make_category, make_product, make_user


class HomePageTests(TestCase):
    def test_home_renders_featured_and_latest(self):
        make_product("Featured Lamp", is_featured=True)
        make_product("Plain Kettle")
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Featured Lamp")
        self.assertContains(r, "Plain Kettle")
        self.assertIn(r.context["featured"][0].name, "Featured Lamp")

    def test_home_hides_unapproved_and_unavailable(self):
        make_product("Hidden Pending", seller=make_user())
        make_product("Hidden Rejected", seller=make_user(), status="rejected")
        make_product("Hidden Off", available=False)
        r = self.client.get("/")
        self.assertNotContains(r, "Hidden Pending")
        self.assertNotContains(r, "Hidden Rejected")
        self.assertNotContains(r, "Hidden Off")

    def test_navbar_footer_and_privacy_link(self):
        make_category("Textbooks")
        r = self.client.get("/")
        self.assertContains(r, "CampusMart")
        self.assertContains(r, "Textbooks")  # category dropdown
        self.assertContains(r, 'name="q"')  # search bar
        self.assertContains(r, 'data-testid="cart-count"')
        self.assertContains(r, reverse("store:privacy"))

    def test_official_badge_and_seller_attribution(self):
        make_product("Store Pen")
        ravi = make_user("ravi", first_name="Ravi", last_name="Teja")
        make_product("Used Book", seller=ravi, status="approved")
        r = self.client.get("/")
        self.assertContains(r, "CampusMart Store")
        self.assertContains(r, f'href="/seller/u/{ravi.pk}/">Ravi T.</a>')

    def test_price_shown_in_rupees(self):
        make_product("Lamp", price="1499.00")
        self.assertContains(self.client.get("/"), "₹1,499.00")


class CategoryPageTests(TestCase):
    def test_lists_only_that_category(self):
        books, gadgets = make_category("Books"), make_category("Gadgets")
        make_product("Algebra", category=books)
        make_product("Phone", category=gadgets)
        r = self.client.get(books.get_absolute_url())
        self.assertContains(r, "Algebra")
        self.assertNotContains(r, "Phone")

    def test_unknown_category_404(self):
        self.assertEqual(self.client.get("/category/nope/").status_code, 404)

    def test_pagination(self):
        cat = make_category("Bulk")
        for i in range(15):
            make_product(f"Item {i}", category=cat)
        r = self.client.get(cat.get_absolute_url())
        self.assertEqual(len(r.context["page"].object_list), 12)
        r2 = self.client.get(cat.get_absolute_url() + "?page=2")
        self.assertEqual(len(r2.context["page"].object_list), 3)


class ProductDetailTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.pending = make_product("Pending Lamp", seller=self.owner)

    def test_public_product(self):
        p = make_product("Kettle")
        r = self.client.get(p.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Add to cart")
        self.assertNotContains(r, 'data-testid="preview-banner"')

    def test_pending_hidden_from_anonymous(self):
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 404)

    def test_pending_hidden_from_other_students(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 404)

    def test_owner_sees_preview_banner(self):
        self.client.force_login(self.owner)
        r = self.client.get(self.pending.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'data-testid="preview-banner"')
        self.assertContains(r, "waiting for admin approval")
        self.assertNotContains(r, "Add to cart")

    def test_owner_sees_rejection_reason(self):
        p = make_product(seller=self.owner, status="rejected",
                         rejected_reason="Photo is blurry")
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(p.get_absolute_url()), "Photo is blurry")

    def test_staff_can_preview_pending(self):
        self.client.force_login(make_user(is_staff=True))
        self.assertEqual(self.client.get(self.pending.get_absolute_url()).status_code, 200)

    def test_out_of_stock_has_no_add_button(self):
        p = make_product("Gone", stock=0)
        r = self.client.get(p.get_absolute_url())
        self.assertContains(r, "Out of stock")
        self.assertNotContains(r, "Add to cart")


class SearchTests(TestCase):
    def setUp(self):
        self.books = make_category("Books")
        make_product("Scientific Calculator", description="exam approved")
        make_product("Organic Chemistry", category=self.books,
                     description="Reaction mechanisms")
        make_product("Secret Calculator", seller=make_user())  # pending

    def search(self, **params):
        return self.client.get(reverse("store:search"), params)

    def test_name_case_insensitive(self):
        r = self.search(q="CALCULATOR")
        self.assertContains(r, "Scientific Calculator")

    def test_description_match(self):
        self.assertContains(self.search(q="mechanisms"), "Organic Chemistry")

    def test_excludes_unapproved(self):
        self.assertNotContains(self.search(q="calculator"), "Secret Calculator")

    def test_multi_term_requires_all_terms(self):
        r = self.search(q="organic calculator")
        self.assertEqual(r.context["page"].paginator.count, 0)

    def test_category_filter(self):
        r = self.search(q="o", category="books")
        names = [p.name for p in r.context["page"].object_list]
        self.assertEqual(names, ["Organic Chemistry"])

    def test_empty_query_returns_nothing(self):
        self.assertEqual(self.search(q="  ").context["page"].paginator.count, 0)


class SellerProfileTests(TestCase):
    def test_lists_only_live_items(self):
        seller = make_user("meera")
        make_product("Live Item", seller=seller, status="approved")
        make_product("Waiting Item", seller=seller)
        r = self.client.get(f"/seller/u/{seller.pk}/")
        self.assertContains(r, "Live Item")
        self.assertNotContains(r, "Waiting Item")

    def test_unknown_seller_404(self):
        for url in ("/seller/ghost/", "/seller/u/99999/"):
            self.assertEqual(self.client.get(url).status_code, 404)


class PrivacyPageTests(TestCase):
    def test_privacy_policy_public(self):
        r = self.client.get("/privacy/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Privacy policy")
        self.assertContains(r, "Google")


class SitePagesTests(TestCase):
    PAGES = ["shop", "about", "services", "contact", "faq", "terms"]

    def test_pages_load_and_are_linked_from_every_page(self):
        home = self.client.get("/")
        for name in self.PAGES:
            url = reverse(f"store:{name}")
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertContains(home, f'href="{url}')

    def test_active_page_is_marked_in_navbar(self):
        r = self.client.get(reverse("store:shop"))
        self.assertContains(r, 'aria-current="page" href="/shop/"')
        self.assertNotContains(r, 'aria-current="page" href="/"')

    def test_shop_and_footer_hide_unapproved_products(self):
        make_product("Live Lamp", is_featured=True)
        make_product("Hidden Lamp", seller=make_user(), is_featured=True)
        r = self.client.get(reverse("store:shop"))
        self.assertContains(r, "Live Lamp")
        self.assertNotContains(r, "Hidden Lamp")


class FeaturedAndOrderTests(TestCase):
    def test_featured_needs_stock_and_availability(self):
        make_product("Good One", is_featured=True)
        make_product("Sold Out", is_featured=True, stock=0)
        make_product("Switched Off", is_featured=True, available=False)
        r = self.client.get("/")
        self.assertEqual([p.name for p in r.context["featured"]], ["Good One"])

    def test_in_stock_items_come_first(self):
        make_product("Older In Stock")
        make_product("Newer Sold Out", stock=0)
        expected = ["Older In Stock", "Newer Sold Out"]
        self.assertEqual([p.name for p in self.client.get("/").context["latest"]],
                         expected)
        for sort in ("", "price_asc", "price_desc", "nonsense"):
            r = self.client.get(reverse("store:shop"), {"sort": sort})
            self.assertEqual([p.name for p in r.context["page"]], expected)


class NavigationTests(TestCase):
    def test_top_bar_links(self):
        self.client.force_login(make_user("nina"))
        nav = self.client.get("/").content.decode().split("</nav>")[0]
        for name in ("store:home", "store:shop", "seller:product_create",
                     "cart:detail", "orders:list", "seller:dashboard",
                     "accounts:logout"):
            self.assertIn(f'"{reverse(name)}"', nav)
        self.assertNotIn(f'"{reverse("chat:inbox")}"', nav)
        self.assertNotIn("Messages", nav)
        for name in ("store:services", "store:about", "store:contact"):
            self.assertNotIn(f'"{reverse(name)}"', nav)
        self.assertNotIn("Services", nav)

    def test_sell_link_only_in_nav_and_hero(self):
        self.client.force_login(make_user())
        self.assertContains(self.client.get("/"),
                            f'href="{reverse("seller:product_create")}"', count=2)

    def test_admin_link_for_staff_only(self):
        self.client.force_login(make_user())
        self.assertNotContains(self.client.get("/"), reverse("admin:index"))
        self.client.force_login(make_admin())
        self.assertContains(self.client.get("/"), reverse("admin:index"))

    def test_inactive_category_not_in_menus_but_products_stay(self):
        old = Category.objects.create(name="Old Stuff", is_active=False)
        make_product("Relic", category=old)
        self.assertNotContains(self.client.get("/faq/"), "Old Stuff")
        self.assertContains(self.client.get(old.get_absolute_url()), "Relic")


class ContactEmailTests(TestCase):
    PAGES = ["home", "contact", "terms", "privacy"]

    @override_settings(CONTACT_EMAIL="help@klu.ac.in")
    def test_shown_when_set(self):
        for name in self.PAGES:
            self.assertContains(self.client.get(reverse(f"store:{name}")),
                                "mailto:help@klu.ac.in")

    @override_settings(CONTACT_EMAIL="")
    def test_hidden_when_blank(self):
        for name in self.PAGES:
            self.assertNotContains(self.client.get(reverse(f"store:{name}")), "mailto:")

    def test_no_social_links(self):
        r = self.client.get("/")
        for site in ("facebook", "x.com", "youtube", "linkedin", "pinterest",
                     "instagram"):
            self.assertNotContains(r, site)


class OwnListingTests(TestCase):
    def test_seller_sees_no_add_button_anywhere(self):
        seller = make_user("meera")
        mine = make_product("My Lamp", seller=seller, status="approved",
                            is_featured=True)
        add = reverse("cart:add", args=[mine.pk])
        pages = ["/", "/shop/", "/search/?q=lamp", f"/seller/u/{seller.pk}/",
                 mine.category.get_absolute_url(), mine.get_absolute_url()]
        for url in pages:
            self.assertContains(self.client.get(url), add)  # visitors can buy
        self.client.force_login(seller)
        for url in pages:
            r = self.client.get(url)
            self.assertContains(r, "My Lamp")
            self.assertNotContains(r, add)
