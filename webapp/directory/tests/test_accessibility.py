"""Screen-reader accessibility of the public pages (issue #106).

These check the markup assistive technology relies on: landmarks, headings, labels, live
regions, and text equivalents for things shown only visually (bold, arrows, maps).
"""
import re
import time
from datetime import date

from django.contrib.staticfiles import finders

from django.template.loader import render_to_string
from django.urls import reverse

from directory.forms import make_form_token
from directory.models import ElectionResult
from directory.tests.base import PageRenderingTestCase
from directory.tests.factories import (
    make_anc,
    make_candidate,
    make_candidate_status,
    make_commissioner_term,
    make_district,
    make_election,
    make_person,
    make_ward,
)


class AccessibilityTestCase(PageRenderingTestCase):
    def setUp(self):
        self.ward = make_ward()
        self.anc = make_anc()
        self.district = make_district(anc=self.anc, ward=self.ward)
        self.person = make_person()
        make_commissioner_term(self.person, self.district)
        self.election = make_election()
        self.status = make_candidate_status()
        self.candidate = make_candidate(
            make_person(full_name='A Candidate'), self.election, self.district, status=self.status
        )

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def all_pages(self):
        return {
            'home': reverse('directory:home'),
            'contested': reverse('directory:contested'),
            'district_list': reverse('directory:district_list'),
            'person_list': reverse('directory:person_list'),
            'counts': reverse('directory:counts'),
            'about': reverse('directory:about'),
            'updates': reverse('directory:updates'),
            'suggest': reverse('directory:suggest_edit'),
            'district': self.district.get_absolute_url(),
            'anc': self.anc.get_absolute_url(),
            'ward': self.ward.get_absolute_url(),
            'person': self.person.get_absolute_url(),
        }


class SiteChromeTests(AccessibilityTestCase):
    def test_every_page_has_one_h1_and_a_skip_link_to_main(self):
        for name, url in self.all_pages().items():
            with self.subTest(page=name):
                html = self.page(url)
                self.assertEqual(len(re.findall(r'<h1[ >]', html)), 1)
                self.assertIn('<a href="#main-content" class="skip-link">Skip to main content</a>', html)
                self.assertIn('<main id="main-content" class="content" tabindex="-1">', html)

    def test_site_navigation_is_labeled_and_marks_the_current_page(self):
        html = self.page(reverse('directory:about'))
        self.assertIn('<nav class="sidebar" id="site-nav" aria-label="Site">', html)
        self.assertIn(f'<a href="{reverse("directory:about")}" aria-current="page">About OpenANC</a>', html)
        self.assertEqual(html.count('aria-current="page"'), 1)

    def test_mobile_menu_is_a_real_button_that_reports_its_state(self):
        html = self.page(reverse('directory:about'))
        self.assertIn(
            '<button type="button" class="menu-button" id="menu-button" aria-controls="site-nav" '
            'aria-expanded="false">',
            html,
        )
        self.assertIn('<span class="visually-hidden">Menu</span>', html)
        # The old pattern -- a display:none checkbox toggled by <label>s -- can't be reached by
        # keyboard and isn't announced as a control.
        self.assertNotIn('sidebar-toggle', html)
        self.assertIn('<button type="button" class="sidebar-close-btn" id="sidebar-close-btn" aria-label="Close menu">', html)

    def test_breadcrumbs_are_a_labeled_nav_with_the_current_page_marked(self):
        html = self.page(self.district.get_absolute_url())
        self.assertIn('<nav class="breadcrumbs" aria-label="Breadcrumb">', html)
        self.assertIn(f'<span aria-current="page">SMD {self.district.designator}</span>', html)
        self.assertIn('<span aria-hidden="true">&rsaquo;</span>', html)

    def test_decorative_arrows_in_link_text_are_hidden(self):
        html = self.page(self.district.get_absolute_url())
        self.assertIn('Suggest an edit for this district <span aria-hidden="true">&rarr;</span></a>', html)


class MapPageTests(AccessibilityTestCase):
    def test_map_pages_point_screen_reader_users_to_the_list(self):
        for name in ('home', 'contested'):
            with self.subTest(page=name):
                html = self.page(self.all_pages()[name])
                self.assertIn('<h1 class="visually-hidden">', html)
                self.assertIn(f'<a href="{reverse("directory:district_list")}">list of districts</a>', html)
                self.assertIn('<div id="map" role="region" aria-label="', html)

    def test_map_info_panels_announce_loaded_district_info(self):
        for name in ('home', 'contested'):
            with self.subTest(page=name):
                self.assertIn('<div id="map-info-panel-body" aria-live="polite">', self.page(self.all_pages()[name]))

    def test_home_close_button_says_what_it_closes(self):
        self.assertIn('aria-label="Close district information"', self.page(reverse('directory:home')))

    def test_contested_filter_is_a_fieldset_with_a_legend(self):
        html = self.page(reverse('directory:contested'))
        self.assertIn('<fieldset class="map-filter">', html)
        self.assertIn('<legend>Filter districts by:</legend>', html)

    def test_boundary_map_markup(self):
        # The factories don't create geometry, so render the include directly.
        html = render_to_string('directory/_boundary_map.html', {'map_label': 'Map of ANC 1A', 'boundary_geometry': {'type': 'Point'}})
        self.assertIn('<div id="map" class="boundary-map" role="region" aria-label="Map of ANC 1A"></div>', html)

    def test_district_summary_heading_is_an_h2(self):
        response = self.client.get(reverse(
            'directory:district_summary',
            kwargs={'year': self.district.redistricting_year, 'designator': self.district.designator},
        ))
        self.assertContains(response, f'<h2>SMD {self.district.designator}</h2>')


class VoteLeaderTextTests(AccessibilityTestCase):
    """Bold alone isn't announced by screen readers, so leaders get a text label too."""

    def _result(self, votes, ranking, candidate=None):
        return ElectionResult.objects.create(
            election=self.election, district=self.district, candidate=candidate,
            candidate_name_raw=candidate.person.full_name if candidate else 'Write-in',
            votes=votes, ranking=ranking,
        )

    def test_leading_candidate_is_labeled_leading_until_certified(self):
        self._result(100, 1, candidate=self.candidate)
        self.election.results_as_of = date(2026, 11, 5)
        self.election.save()
        summary_url = reverse(
            'directory:district_summary',
            kwargs={'year': self.district.redistricting_year, 'designator': self.district.designator},
        )
        for url in (reverse('directory:district_list'), self.ward.get_absolute_url(), self.anc.get_absolute_url(), summary_url):
            with self.subTest(url=url):
                self.assertContains(
                    self.client.get(url),
                    '</a></strong><span class="visually-hidden"> (leading)</span>',
                    count=1,
                )

        self.election.results_status = 'certified'
        self.election.save()
        ElectionResult.objects.update(is_winner=True)
        # Once certified, every page names the winner in a Commissioner-Elect label instead of bold.
        for url in (reverse('directory:district_list'), self.ward.get_absolute_url(), self.anc.get_absolute_url(), summary_url):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, 'visually-hidden"> (')
                self.assertContains(response, 'ommissioner-')


class TableTests(AccessibilityTestCase):
    def test_column_headers_have_scope(self):
        for name in ('district_list', 'counts', 'district', 'person', 'anc', 'ward'):
            with self.subTest(page=name):
                html = self.page(self.all_pages()[name])
                self.assertIn('<th scope="col">', html)
                self.assertNotRegex(html, r'<th>(?!Total)')

    def test_counts_corner_header_is_not_empty(self):
        html = self.page(reverse('directory:counts'))
        self.assertNotIn('<th></th>', html)
        self.assertNotIn('<th scope="col"></th>', html)


class PersonListFilterTests(AccessibilityTestCase):
    def test_filter_has_a_label_and_a_live_result_count(self):
        html = self.page(reverse('directory:person_list'))
        self.assertIn('<label for="person-filter" class="visually-hidden">Filter people by name</label>', html)
        self.assertIn('<p id="person-filter-status" class="visually-hidden" aria-live="polite"></p>', html)


class SuggestionFormTests(AccessibilityTestCase):
    def test_help_text_has_the_id_the_field_points_to(self):
        html = self.page(reverse('directory:suggest_edit'))
        self.assertIn('aria-describedby="id_message_helptext"', html)
        self.assertIn('<p class="muted" id="id_message_helptext">', html)
        self.assertIn('<p class="muted" id="id_link_helptext">', html)

    def test_errors_are_shown_for_every_field_with_the_id_the_field_points_to(self):
        response = self.client.post(reverse('directory:suggest_edit'), {'message': '', 'email': 'not-an-email'})
        html = response.content.decode()
        self.assertIn('aria-describedby="id_email_error"', html)
        self.assertIn('<div class="form-error" id="id_email_error">', html)
        self.assertIn('<div class="form-error" id="id_message_error">', html)

    def test_confirmation_message_is_a_status(self):
        response = self.client.post(reverse('directory:suggest_edit'), {
            'message': 'Please update this district.',
            'form_token': make_form_token(time.time() - 60),
        }, follow=True)
        self.assertContains(response, '<p role="status"><strong>Thanks!')


class LinkStyleTests(PageRenderingTestCase):
    """WCAG 1.4.1: links inside sentences need a non-color cue. Links whose position already
    marks them as links (nav, tables, link lists) may rely on context instead."""

    def setUp(self):
        self.css = open(finders.find('directory/css/site.css')).read()

    def rule(self, selector_pattern):
        match = re.search(rf'(?m)^({selector_pattern})\s*\{{([^}}]*)\}}', self.css)
        self.assertIsNotNone(match, selector_pattern)
        return match.group(1), match.group(2)

    def test_links_are_not_underlined_by_default(self):
        _, body = self.rule(r'a ')
        self.assertIn('text-decoration: none', body)

    def test_links_in_paragraphs_and_list_items_are_underlined_except_link_lists(self):
        selector, body = self.rule(r'\.content p a,[^{]*')
        self.assertIn('text-decoration: underline', body)
        self.assertIn('li a', selector)
        self.assertIn(':not(.link-list)', selector)
        self.assertIn(':not(.card-list)', selector)


class AccessibilityStatementTests(PageRenderingTestCase):
    def test_statement_page_covers_standard_limits_and_feedback(self):
        response = self.client.get(reverse('directory:accessibility'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h1>Accessibility</h1>')
        self.assertContains(response, '(WCAG) 2.2 Level AA')
        self.assertContains(response, '<h2>Known limitations</h2>')
        self.assertContains(response, f'<a href="{reverse("directory:suggest_edit")}">')
        self.assertContains(response, 'Last reviewed')

    def test_statement_is_linked_from_the_sidebar_and_about_page(self):
        url = reverse('directory:accessibility')
        for page in (reverse('directory:home'), reverse('directory:about')):
            with self.subTest(page=page):
                self.assertContains(self.client.get(page), f'<a href="{url}"')
        self.assertContains(self.client.get(url), f'<a href="{url}" aria-current="page">')
