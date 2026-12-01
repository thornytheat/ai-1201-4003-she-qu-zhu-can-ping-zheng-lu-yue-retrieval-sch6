from dataclasses import replace
from ..domain import InputError, make_query, tokens
from .contracts import QueryBudget, operating_context
from .interpretation import diagnostics, interpret


class Intake:
    def __init__(self, release, clock):
        self.release = release
        self.clock = clock
        self.rules = QueryBudget.for_search(release)

    def analyze(self, submitted, operator, prior):
        original = make_query(submitted,operator,self.clock,context_transform=operating_context)
        offsets = [[span.start,span.end] for span in tokens(original.text)]
        reading, voucher_details = interpret(original,self.release,prior)
        self.rules.enforce(original,reading,len(offsets))
        qualified = replace(original,meal_terms=reading.words,voucher_notices=reading.voucher_notices)
        return replace(qualified,voucher_details=voucher_details | {'_source_spans':offsets})


def prepare(raw, actor, frame, now, hint=''):
    return Intake(frame,now).analyze(raw,actor,hint)


def inspect(raw, actor, frame, now):
    ready = Intake(frame,now).analyze(raw,actor,'')
    envelope = {'requested_at':ready.at,'edition_digest':frame.service_revision.digest}
    envelope.update({'notes':ready.voucher_notices,'search_terms':ready.meal_terms,'source_spans':ready.voucher_details['_source_spans']})
    envelope['interpretation'] = diagnostics(ready,frame)
    return envelope


def preflight(raw, actor, frame, now, hint=''):
    subject = Intake(frame,now).analyze(raw,actor,hint)
    if not diagnostics(subject,frame).get('fits_question_budget',True):
        raise InputError('independent question limit exceeded')
    return subject
