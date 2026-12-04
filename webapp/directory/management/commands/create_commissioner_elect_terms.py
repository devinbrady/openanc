"""Creates the next CommissionerTerm for each certified winner of an election, so commissioners-elect
show up on district and person pages and the new commissioners take over on their own on January 2.

Terms run from January 2 after the election to January 2 two years later, the same day the
outgoing terms end (a same-day handoff). The winner is the candidate on the winning ElectionResult,
or for a write-in win the WriteInWinner's person.

Seats it can't fill are listed and skipped: a write-in win DCBOE hasn't named, a named write-in
winner not matched to a Person yet, or no winner at all. Rerun it after adding those; terms that
already exist are left alone, and a district that already has a different overlapping term is
reported rather than changed. Dry run unless --apply:

  python manage.py create_commissioner_elect_terms --year 2026
  python manage.py create_commissioner_elect_terms --year 2026 --apply
"""
import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from simple_history.utils import update_change_reason

from directory.models import CommissionerTerm, District, Election, ElectionResult, WriteInWinner


class Command(BaseCommand):
    help = "Create terms for an election's certified winners (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, required=True)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        year = options['year']
        election = Election.objects.filter(year=year).first()
        if election is None:
            raise CommandError(f'No {year} election.')
        if not election.results_are_final:
            raise CommandError(f'{year} results are not certified yet.')
        start, end = datetime.date(year + 1, 1, 2), datetime.date(year + 3, 1, 2)

        districts = District.objects.filter(redistricting_year=settings.CURRENT_REDISTRICTING_YEAR).order_by('designator')
        winners = {
            r.district_id: r
            for r in ElectionResult.objects.filter(election=election, is_winner=True).select_related('candidate__person')
        }
        write_ins = {
            w.district_id: w for w in WriteInWinner.objects.filter(election=election).select_related('person')
        }
        overlapping = {}
        for term in CommissionerTerm.objects.filter(start_date__lt=end, end_date__gt=start).select_related('person'):
            overlapping.setdefault(term.district_id, []).append(term)

        to_create, lines, skipped = [], [], 0
        for district in districts:
            label = district.designator
            result = winners.get(district.id)
            person = None
            if result is None:
                lines.append(f'  {label}  no winner')
            elif result.candidate_id:
                person = result.candidate.person
            elif district.id not in write_ins:
                lines.append(f'  {label}  write-in winner not named yet')
            elif write_ins[district.id].person is None:
                lines.append(f'  {label}  write-in winner "{write_ins[district.id].candidate_name_raw}" not matched to a person')
            else:
                person = write_ins[district.id].person
            if person is None:
                skipped += 1
                continue

            existing = overlapping.get(district.id, [])
            if any(t.person_id == person.pk and (t.start_date, t.end_date) == (start, end) for t in existing):
                lines.append(f'  {label}  {person.full_name} (already has this term)')
            elif existing:
                others = ', '.join(t.person.full_name for t in existing)
                lines.append(f'  {label}  {person.full_name}: overlaps an existing term for {others}')
                skipped += 1
            else:
                lines.append(f'  {label}  {person.full_name}')
                to_create.append(CommissionerTerm(person=person, district=district, start_date=start, end_date=end))

        self.stdout.write(f'{year} commissioners-elect, terms {start} to {end}:')
        for line in lines:
            self.stdout.write(line)
        self.stdout.write(f'\n{len(to_create)} to create, {skipped} seat(s) skipped.')

        if not options['apply']:
            self.stdout.write('\nDry run -- pass --apply to write.')
            return
        with transaction.atomic():
            for term in to_create:
                term.full_clean()
                term.save()
                update_change_reason(term, f'Certified {year} election winner')
        self.stdout.write(self.style.SUCCESS(f'Created {len(to_create)} term(s).'))
