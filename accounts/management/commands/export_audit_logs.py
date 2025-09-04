import csv
import json
from datetime import datetime, timedelta
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

AUDIT_FILENAME = 'security_audit.log'

class Command(BaseCommand):
    help = (
        'Parse security audit log and export filtered events to CSV or JSON. '\
        'Events include password change successes, failures, rate limits, and (once implemented) login failures, role changes.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--since', type=str, help='ISO8601 datetime or relative (e.g. 24h, 7d) to filter start time')
        parser.add_argument('--until', type=str, help='ISO8601 datetime end filter (default now)')
        parser.add_argument('--event', action='append', help='Event type filter (repeatable). E.g. PASSWORD_CHANGE_SUCCESS')
        parser.add_argument('--user', type=int, help='Filter by user id')
        parser.add_argument('--output', type=str, default='audit_export.csv', help='Output filename (.csv or .json)')
        parser.add_argument('--limit', type=int, default=0, help='Max number of rows (0 = unlimited)')

    def parse_time(self, value, default):
        if not value:
            return default
        # Relative forms: 24h, 7d, 15m
        try:
            if value.endswith(('h','d','m')):
                qty = int(value[:-1])
                unit = value[-1]
                now = datetime.utcnow()
                if unit == 'h':
                    return now - timedelta(hours=qty)
                if unit == 'd':
                    return now - timedelta(days=qty)
                if unit == 'm':
                    return now - timedelta(minutes=qty)
            # ISO 8601
            return datetime.fromisoformat(value)
        except Exception as e:
            raise CommandError(f'Could not parse time: {value} ({e})')

    def handle(self, *args, **options):
        log_path = Path(settings.BASE_DIR) / 'logs' / AUDIT_FILENAME
        if not log_path.exists():
            raise CommandError(f'Audit log file not found at {log_path}')

        since = self.parse_time(options.get('since'), datetime.utcnow() - timedelta(days=30))
        until = self.parse_time(options.get('until'), datetime.utcnow())
        event_filters = set([e.upper() for e in options.get('event') or []])
        user_filter = options.get('user')
        output_file = Path(options['output'])
        limit = options['limit']

        events = []
        with open(log_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                # Expected format from verbose formatter: LEVEL YYYY-MM-DD HH:MM:SS,ms module MESSAGE
                # We embed key=val pairs in MESSAGE
                try:
                    parts = line.split(' ', 3)
                    if len(parts) < 4:
                        continue
                    level, timestamp_raw, time_rest, remainder = parts
                    timestamp_str = f'{timestamp_raw} {time_rest.rstrip()}'
                    # Remove milliseconds comma if present
                    timestamp_clean = timestamp_str.split(',')[0]
                    timestamp = datetime.strptime(timestamp_clean, '%Y-%m-%d %H:%M:%S')
                    if not (since <= timestamp <= until):
                        continue
                    # Extract event type token (first uppercase word in remainder)
                    remainder_parts = remainder.split()
                    if not remainder_parts:
                        continue
                    event_type = remainder_parts[0]
                    if event_filters and event_type not in event_filters:
                        continue
                    # Extract key=value pairs
                    data = {}
                    for token in remainder_parts[1:]:
                        if '=' in token:
                            k, v = token.split('=', 1)
                            data[k.lower()] = v
                    # User filter
                    if user_filter and int(data.get('user', -1)) != user_filter:
                        continue
                    record = {
                        'timestamp': timestamp.isoformat(),
                        'level': level,
                        'event': event_type,
                        **data
                    }
                    events.append(record)
                    if limit and len(events) >= limit:
                        break
                except Exception:
                    # Skip malformed line
                    continue

        if output_file.suffix.lower() == '.json':
            with open(output_file, 'w', encoding='utf-8') as out:
                json.dump(events, out, indent=2)
            self.stdout.write(self.style.SUCCESS(f'Exported {len(events)} events to {output_file} (JSON)'))
        else:
            # Default to CSV
            fieldnames = sorted({k for ev in events for k in ev.keys()})
            with open(output_file, 'w', newline='', encoding='utf-8') as out:
                writer = csv.DictWriter(out, fieldnames=fieldnames)
                writer.writeheader()
                for ev in events:
                    writer.writerow(ev)
            self.stdout.write(self.style.SUCCESS(f'Exported {len(events)} events to {output_file} (CSV)'))
