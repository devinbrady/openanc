import datetime
import io

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from directory.models import CommissionerTerm, ElectionResult, WriteInWinner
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

START = datetime.date(2027, 1, 2)
END = datetime.date(2029, 1, 2)


class CreateCommissionerElectTermsTests(TestCase):
    def setUp(self):
        self.anc = make_anc(designator='1A')
        self.ward = make_ward()
        self.election = make_election(year=2026, results_status='certified')
        self.status = make_candidate_status()

    def district(self, designator):
        return make_district(designator=designator, anc=self.anc, ward=self.ward)

    def win(self, district, person=None, write_in=False):
        candidate = None
        if person and not write_in:
            candidate = make_candidate(person, self.election, district, status=self.status)
        return ElectionResult.objects.create(
            election=self.election, district=district, candidate=candidate,
            candidate_name_raw=person.full_name if candidate else 'Write-in',
            votes=10, ranking=1, is_winner=True, is_write_in_winner=write_in,
        )

    def run_command(self, *args):
        out = io.StringIO()
        call_command('create_commissioner_elect_terms', '--year', '2026', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_reports_and_writes_nothing(self):
        self.win(self.district('1A01'), make_person('Winning Person'))
        out = self.run_command()
        self.assertIn('1A01  Winning Person', out)
        self.assertIn('Dry run', out)
        self.assertFalse(CommissionerTerm.objects.exists())

    def test_apply_creates_terms_for_candidate_and_named_write_in_winners(self):
        candidate_winner = make_person('Candidate Winner')
        write_in_winner = make_person('Write In Winner')
        d1, d2 = self.district('1A01'), self.district('1A02')
        self.win(d1, candidate_winner)
        self.win(d2, write_in_winner, write_in=True)
        WriteInWinner.objects.create(
            election=self.election, district=d2, person=write_in_winner, candidate_name_raw='WRITE IN WINNER',
        )

        self.run_command('--apply')

        terms = {t.district.designator: t for t in CommissionerTerm.objects.select_related('district', 'person')}
        self.assertEqual(terms['1A01'].person, candidate_winner)
        self.assertEqual(terms['1A02'].person, write_in_winner)
        for term in terms.values():
            self.assertEqual((term.start_date, term.end_date), (START, END))
            self.assertEqual(term.history.first().history_change_reason, 'Certified 2026 election winner')

    def test_current_commissioner_reelected_gets_a_new_term_that_hands_off_the_same_day(self):
        incumbent = make_person('Incumbent')
        district = self.district('1A01')
        make_commissioner_term(incumbent, district, start_date=datetime.date(2025, 1, 2), end_date=START)
        self.win(district, incumbent)
        self.run_command('--apply')
        self.assertEqual(CommissionerTerm.objects.filter(person=incumbent, start_date=START, end_date=END).count(), 1)

    def test_skips_and_reports_seats_it_cannot_fill(self):
        unnamed, unmatched, nobody = self.district('1A01'), self.district('1A02'), self.district('1A03')
        self.win(unnamed, write_in=True)
        self.win(unmatched, write_in=True)
        WriteInWinner.objects.create(election=self.election, district=unmatched, candidate_name_raw='Raw Name')
        self.district('1A04')  # no results at all

        out = self.run_command('--apply')

        self.assertFalse(CommissionerTerm.objects.exists())
        self.assertIn('1A01  write-in winner not named yet', out)
        self.assertIn('1A02  write-in winner "Raw Name" not matched to a person', out)
        self.assertIn('1A03  no winner', out)
        self.assertIn('1A04  no winner', out)

    def test_rerun_is_idempotent(self):
        self.win(self.district('1A01'), make_person('Winning Person'))
        self.run_command('--apply')
        out = self.run_command('--apply')
        self.assertEqual(CommissionerTerm.objects.count(), 1)
        self.assertIn('1A01  Winning Person (already has this term)', out)
        self.assertIn('0 to create', out)

    def test_existing_conflicting_term_is_reported_not_overwritten(self):
        district = self.district('1A01')
        someone_else = make_person('Someone Else')
        make_commissioner_term(someone_else, district, start_date=START, end_date=END)
        self.win(district, make_person('Winning Person'))
        out = self.run_command('--apply')
        self.assertEqual(list(CommissionerTerm.objects.values_list('person__full_name', flat=True)), ['Someone Else'])
        self.assertIn('1A01  Winning Person: overlaps an existing term for Someone Else', out)

    def test_only_districts_from_the_elections_redistricting_cycle(self):
        make_district(designator='1A01', year=2012, anc=make_anc(designator='1A', year=2012),
                                     ward=make_ward(year=2012))
        self.district('1A01')
        out = self.run_command()
        self.assertEqual(out.count('1A01'), 1)

    def test_refuses_uncertified_results(self):
        self.election.results_status = 'unofficial'
        self.election.save()
        with self.assertRaisesMessage(CommandError, 'not certified'):
            self.run_command()

    def test_refuses_missing_election(self):
        with self.assertRaisesMessage(CommandError, 'No 2030 election'):
            call_command('create_commissioner_elect_terms', '--year', '2030', stdout=io.StringIO())
