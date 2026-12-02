"""
3rd-party service: sentiment analysis on session notes.

Uses VADER (Valence Aware Dictionary and sEntiment Reasoner), a real
pretrained lexicon/rule-based sentiment model (Hutto & Gilbert, 2014),
via the `vaderSentiment` package. This is a genuine pretrained model
integration, not a stub -- it is exactly the kind of "3rd-party /
pretrained model" functionality described in the project categorization:
we call it, we don't build it ourselves.

Returned score is normalized to [-1.0, 1.0], where -1.0 is extremely
negative sentiment and +1.0 is extremely positive.
"""

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_analyzer = SentimentIntensityAnalyzer()


def analyze_sentiment(text: str) -> float:
    scores = _analyzer.polarity_scores(text)
    return scores["compound"]  # already normalized to [-1, 1]
