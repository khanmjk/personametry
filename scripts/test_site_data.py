"""Use invented entries. Never print personal records in CI."""
import unittest
from datetime import date

from site_data import COLUMNS, project


def snapshot():
    record = dict.fromkeys(COLUMNS, '')
    record.update(date='2027-01-01', year=2027, month=1, day=1, hours=0,
                  prioritisedPersona='P0 Life Constraints (Sleep)',
                  normalisedTask='[Individual] Rest n Sleep', external_id='123',
                  task='private', notes='private', arbitrary_new_field='private')
    return {
        'metadata': {'recordCount': 1, 'generatedAt': '2027-01-01T07:00:00+00:00',
                     'source': 'test', 'dateRange': {'start': record['date'], 'end': record['date']}},
        'entries': [record]
    }


class PublicDataTests(unittest.TestCase):
    def test_only_approved_fields_survive_without_changing_source(self):
        source = snapshot()
        public = project(source, today=date(2027, 1, 3))
        self.assertEqual(set(public['entries'][0]), set(COLUMNS))
        self.assertNotIn('private', str(public))
        self.assertEqual(source['entries'][0]['notes'], 'private')
        self.assertEqual(public['entries'][0]['hours'], 0)

    def test_reject_invalid_data(self):
        for change in ({'hours': -0.1}, {'hours': float('nan')}, {'year': 2026},
                       {'normalisedTask': 'unclassified'}, {'prioritisedPersona': 'ERROR'}):
            data = snapshot()
            data['entries'][0].update(change)
            with self.assertRaises(ValueError):
                project(data)

    def test_reject_inconsistent_metadata_and_ids(self):
        data = snapshot()
        data['entries'] *= 2
        with self.assertRaises(ValueError):
            project(data)
        data['metadata']['recordCount'] = 2
        with self.assertRaises(ValueError):
            project(data)

    def test_reject_future_or_stale(self):
        for today in (date(2027, 1, 4), date(2026, 12, 31)):
            with self.assertRaises(ValueError):
                project(snapshot(), today=today)
