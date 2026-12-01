from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from argparse import ArgumentParser
import json
import os
import sys

from .domain import VoucherClerk, InputError
from .engine import LunchDesk, fixture_at, sample_actor


SAMPLE = 'sample_data/counter_offers.json'


def human_demo(sample):
    with TemporaryDirectory(prefix='mealrelay-') as directory:
        subject = sample_actor(sample)
        brief = sample['request']
        when = sample['clock']
        station = LunchDesk(Path(directory,'demo.sqlite'),lambda:when)
        start = station.seed(sample)
        normal = station.decide(brief,subject)
        report = station.diagnostics(brief,subject)
        issued = station.publish(sample['incident'])
        alert = station.decide(brief,subject)
        reverted = station.rollback(dict(expected_cursor=issued['cursor'],effective=when,generation=start['generation']))
        resumed = station.decide(brief,subject)
        return dict(normal=normal,diagnostics=report,update=issued,degraded=alert,restored=reverted,resumed=resumed)


class Console:
    def __init__(self):
        self.parser = ArgumentParser(prog='mealrelay',description='社区助餐凭证履约检索')
        self.parser.add_argument('--db',default=os.getenv('DECISION_DB') or 'state/decisions.sqlite')
        self.parser.add_argument('--actor',default='operator')
        self.parser.add_argument('--role',action='append',default=[])
        self.commands = self.parser.add_subparsers(required=True)
        self.commands.add_parser('demo').set_defaults(action=self.demo)
        self.commands.choices['demo'].add_argument('--sample',default=SAMPLE)
        seed = self.commands.add_parser('seed')
        seed.add_argument('--sample',default=SAMPLE)
        seed.set_defaults(action=self.seed)
        self.commands.add_parser('versions').set_defaults(action=self.timeline)
        for command,target,audience in [('lunch','decide',True),('batch','batch',True),
                                        ('inspect','diagnostics',True),('publish','publish',False),('rollback','rollback',False)]:
            subcommand = self.commands.add_parser(command)
            subcommand.add_argument('input',help='path to JSON or - for stdin')
            subcommand.set_defaults(action=self.execute,target=target,use_actor=audience)

    @staticmethod
    def demo(argv):
        return human_demo(fixture_at(argv.sample))

    @staticmethod
    def seed(argv):
        return LunchDesk(argv.db).seed(fixture_at(argv.sample))

    @staticmethod
    def timeline(argv):
        return LunchDesk(argv.db).store.timeline()

    @staticmethod
    def execute(argv):
        source = nullcontext(sys.stdin) if argv.input == '-' else Path(argv.input).open(encoding='utf-8')
        with source as stream:
            envelope = json.load(stream)
        command = getattr(LunchDesk(argv.db),argv.target)
        if argv.use_actor:
            active = VoucherClerk(argv.actor,frozenset(argv.role),operator=True)
            return command(envelope,active)
        return command(envelope)

    def run(self):
        request = self.parser.parse_args()
        try:
            output = request.action(request)
        except (ValueError,OSError) as error:
            json.dump({'error':str(error)},sys.stderr,ensure_ascii=False)
            print(file=sys.stderr)
            return 2
        json.dump(output,sys.stdout,indent=2,ensure_ascii=False,allow_nan=False)
        print()
        return 0


if __name__ == '__main__':
    raise SystemExit(Console().run())
