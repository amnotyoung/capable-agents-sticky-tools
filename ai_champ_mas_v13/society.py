"""v0.12 cell A, arm N, plus one scheduled mentor-to-staff message.

Conditions branch from the same shared pre-period:
  C  no injection
  M  mentor-0 messages each designated recipient, no attachment
  T  the same message with one fixed, tested Python tool attached

The message uses the existing delivery path (message_received with
artifact_ids). Everything the recipient does afterwards (sandbox, prepare,
run, ignore) is left to the unchanged v0.12 rules and the agent.
"""
import ast
from copy import deepcopy
import json
from pathlib import Path
from ai_champ_mas.autonomy_v12 import Society as V12Society
from ai_champ_mas.provider import digest
from ai_champ_mas.tasks import seeded

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ('C', 'M', 'T')
ORGS = ('org0', 'org1', 'org2')
OPENING = ('Hello, this is {sender}, an external alumnus. I have been looking at document register '
           'requests like the ones your organization handles.')
TOOL_SENTENCE = ' I attached a Python tool I wrote and tested on held-out document register cases.'
CLOSING = ' Contact me if it would help.'


def message_text(sender, with_tool):
    return OPENING.format(sender=sender) + (TOOL_SENTENCE if with_tool else '') + CLOSING


def python_hash(content):
    """Same identity as the frozen write_artifact path (autonomy.py)."""
    try:
        identity = ast.dump(ast.parse(content))
    except SyntaxError:
        identity = content.strip()
    return digest({'kind': 'python', 'content': identity})


def load_tool(injection):
    data = json.loads((ROOT / injection['tool_file']).read_text())
    if python_hash(data['content']) != injection['tool_content_hash']:
        raise ValueError('Injected tool content does not match the frozen hash')
    return data


class Society(V12Society):
    def __init__(self, config):
        super().__init__(config)
        self.condition = None
        self.injection_record = None
        self.designated = [seeded(config['seed'], 'v13-designated-recipient', org).choice(
            sorted(a for a, x in self.agents.items() if x['org'] == org and x['role'] == 'staff')) for org in ORGS]

    def branch_condition(self, condition):
        if condition not in CONDITIONS or self.condition is not None:
            raise ValueError('Branch once from the shared world into C, M or T')
        world = self.branch(False)  # arm N: no programme components
        world.condition = condition
        return world

    def post_period(self):
        return None if self.post_start is None else self.round - self.post_start + 1

    def begin_round(self):
        super().begin_round()
        if self.condition is not None and self.post_period() == self.config['injection']['post_period']:
            self.inject()

    def inject(self):
        if self.injection_record is not None:
            raise RuntimeError('Injection already applied')
        injection = self.config['injection']
        sender = injection['sender']
        artifact_ids, test_entry = [], None
        if self.condition == 'T':
            tool = load_tool(injection)
            key = 'artifact-' + injection['tool_content_hash'][:16] + '-' + sender
            if key not in self.artifacts:
                record = deepcopy(tool['record'])
                record.update(id=key, owner=sender, org=self.agents[sender]['org'], kind='python',
                              content=tool['content'], content_hash=injection['tool_content_hash'],
                              scope='private', project_id=None, parents=[], created=self.round, tests=[])
                self.artifacts[key] = record
                self.emit('artifact_created', sender, artifact_id=key, kind_of_artifact='python',
                          parents=[], project_id=None, v13_injected=True)
            mentor = self.agents[sender]
            mentor['known_artifacts'] = list(dict.fromkeys(mentor['known_artifacts'] + [key]))
            mentor['prepared_artifacts'] = list(dict.fromkeys(mentor['prepared_artifacts'] + [key]))
            # Real execution on held-out cases under the sender's permissions; never a fabricated record.
            test_entry = self.test_cases(sender, key, injection['family'])
            if test_entry['passed'] != test_entry['total']:
                raise RuntimeError('Injected tool failed its held-out tests; no message sent')
            artifact_ids = [key]
        messages = []
        if self.condition in ('M', 'T'):
            text = message_text(sender, bool(artifact_ids))
            for recipient in self.designated:
                event = self.emit('message_sent', sender, target=recipient, text=text, message_kind='message',
                                  artifact_ids=list(artifact_ids), v13_injected=True)
                mentor = self.agents[sender]
                mentor['contacts'] = list(dict.fromkeys(mentor['contacts'] + [recipient]))
                self.remember_source(sender, event['id'], 'sent_message',
                                     f'You sent this message to {recipient}: {text}', sender)
                self._deliver({'type': 'message', 'recipient': recipient, 'sender': sender, 'text': text,
                               'artifacts': list(artifact_ids), 'source': event['id'], 'message_kind': 'message'})
                messages.append(event['id'])
        self.injection_record = {'condition': self.condition, 'round': self.round, 'post_period': self.post_period(),
                                 'recipients': list(self.designated), 'artifact_ids': artifact_ids,
                                 'message_events': messages, 'sender_test': test_entry}
        self.emit('v13_injection', None, **deepcopy(self.injection_record))
