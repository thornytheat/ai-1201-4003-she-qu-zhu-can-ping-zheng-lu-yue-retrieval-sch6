from collections import Counter
from dataclasses import dataclass
from math import fsum, isfinite
from ..domain import InputError, MealReferral, integer, terms


@dataclass(frozen=True)
class Evidence:
    channel: str
    strength: float
    details: dict

    def offer(self, card):
        weight = self.strength
        if weight < 0 or not isfinite(weight):
            raise InputError('candidate intensity outside score domain')
        return MealReferral(card,weight,(self.channel,),self.details)


@dataclass(frozen=True)
class Lexicon:
    labels: tuple
    body: tuple
    attributes: tuple

    @classmethod
    def build(cls, candidate):
        cached = candidate.stall_details.get('_published_terms')
        if cached is not None and isinstance(cached,list) and len(cached)==3:
            label, body, tags = (tuple(words) for words in cached)
        else:
            label = terms(candidate.label)
            body = terms(candidate.text)
            tags = terms(' '.join(candidate.tags))
        return cls(label,body,tags)

    def counts(self, weights=(3,1,2)):
        weighted = Counter()
        groups = zip((self.labels,self.body,self.attributes),weights)
        for sequence, score in groups:
            histogram = Counter(sequence)
            weighted.update({token:occurrences*score for token,occurrences in histogram.items()})
        return weighted

    def sentence_terms(self):
        return set((*self.labels,*self.body,*self.attributes))


def reciprocal(ranks, weight):
    constant = integer(weight,'rank prior',1,1000)
    lengths = (constant+position for position in ranks)
    return fsum(1/denominator for denominator in lengths)


def ordered(hits):
    def priority(hit):
        return -hit.score,hit.record.key
    return sorted(hits,key=priority)
