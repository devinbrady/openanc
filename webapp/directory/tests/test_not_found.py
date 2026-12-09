from django.test import TestCase
from django.urls import reverse


class NotFoundPageTests(TestCase):
    """Unknown URLs get the site's own 404 page (with the sidebar and links to the main pages),
    not Django's bare default. Tests run with DEBUG=False, as production does."""

    def get_missing(self):
        return self.client.get('/no-such-page/')

    def test_status_is_404(self):
        self.assertEqual(self.get_missing().status_code, 404)

    def test_uses_site_template(self):
        response = self.get_missing()
        self.assertTemplateUsed(response, '404.html')
        self.assertTemplateUsed(response, 'directory/base.html')

    def test_says_page_not_found(self):
        response = self.get_missing()
        self.assertContains(response, '<title>Page Not Found | OpenANC</title>', status_code=404, html=False)
        self.assertContains(response, '<h1>Page Not Found</h1>', status_code=404, html=True)

    def test_links_to_main_pages(self):
        response = self.get_missing()
        for name in ('home', 'district_list', 'person_list', 'counts', 'about'):
            with self.subTest(name=name):
                self.assertContains(response, f'href="{reverse(f"directory:{name}")}"', status_code=404)

    def test_http404_from_a_view_uses_it_too(self):
        response = self.client.get(reverse('directory:person_detail', args=['nobody-by-this-name']))
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
