"""Exact-prefix recovery, two transport retries and one syntax retry per logical request."""
import time
from .resume import PrefixThenLive as Previous
from .provider import OpenAIClient, ProviderError, canonical
import json
from collections import defaultdict
from pathlib import Path


class PrefixThenLive(Previous):
    def __init__(self, *args, budget, **kwargs):
        super().__init__(*args, **kwargs)
        self.budget = budget
        self.transport.update(max_syntax_retries=1, max_total_attempts_per_logical_request=4,
            retry_policy='Identical request only; no repair, output selection, refusal retry or replacement of validated behavior.')
        attempts = {}
        folder = self.source
        while folder is not None:
            manifest = json.loads((folder/'manifest.json').read_text())
            for path in [folder/'calls.jsonl', *sorted((folder/'network_attempts').glob('*.jsonl'))]:
                if not path.exists(): continue
                for line in path.read_text().splitlines():
                    record = json.loads(line)
                    if record['call'] not in attempts or record.get('record_type') == 'result':
                        attempts[record['call']] = record
            parent = manifest.get('resume', {}).get('source')
            folder = Path(parent) if parent else None
        self.prior_request_stats = defaultdict(lambda: {'attempts': 0, 'transport': 0, 'syntax': 0, 'terminal': False})
        for r in attempts.values():
            stats = self.prior_request_stats[canonical(r['metadata'])]
            stats['attempts'] += 1
            stats['transport'] += r.get('status') == 'transport_error'
            stats['syntax'] += r.get('status') == 'invalid_response'
            stats['terminal'] |= r.get('status') in ['incomplete','failed','cancelled'] or (r.get('status') == 'completed' and 'parsed' not in r)
        if attempts:
            self.usage = {k: sum((r.get('usage') or {}).get(k, 0) for r in attempts.values()) for k in self.usage}

    def worker(self, request):
        records, result, failure = [], None, None
        previous = self.prior_request_stats[canonical(request[3])]
        transport_errors, syntax_errors = previous['transport'], previous['syntax']
        if previous['terminal'] or previous['attempts'] >= 4 or transport_errors >= 3 or syntax_errors >= 2:
            return records, None, ProviderError('Logical request retry budget exhausted; no new request sent')
        for attempt in range(previous['attempts'], 4):
            with self.lock:
                if self.calls >= self.config['max_calls']:
                    return records, None, ProviderError('Call cap reached; pair is incomplete')
                number = self.calls+1
                budget_key = str(self.output.resolve())+':'+str(number)
                try: self.budget.reserve(budget_key, request, self.config['max_output_tokens'])
                except ProviderError as error: return records, None, error
                self.calls = number
            folder = self.output/'network_attempts'; folder.mkdir(exist_ok=True)
            path = folder/f'attempt-{number:06}.jsonl'
            config = {**self.config, 'timeout_seconds': self.transport['timeout_seconds']}
            client = OpenAIClient(config, path, self.key); client.calls = number-1
            try:
                result = client.complete(*request); failure = None
            except ProviderError as error:
                failure = error
            finally:
                if path.exists():
                    records.extend({**json.loads(line), 'transport_timeout_seconds': config['timeout_seconds']}
                                   for line in path.read_text().splitlines())
                self.budget.settle(budget_key, records)
                with self.lock:
                    for field in self.usage: self.usage[field] += client.usage[field]
            if failure is None: break
            text = str(failure)
            if text.startswith('API transport failure') and transport_errors < 2:
                transport_errors += 1
            elif text == 'API response could not be validated; pair is incomplete' and syntax_errors < 1:
                syntax_errors += 1
            else: break
            if attempt < 3: time.sleep(2**attempt)
        return records, result, failure
