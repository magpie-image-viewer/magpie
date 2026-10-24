"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): where the spike scripts read and write. Every location
comes from an environment variable and there is no default: a missing variable stops the script with a message naming it.
MAGPIE_DATA bulk data folder (owner grading folders live under it); MAGPIE_FALLBACK_WORK scratch folder of this spike (af_field
outputs, records.json, cardshift.json); EAGLE_CARD2 folder with the card features of the eagle run (card.json, bursts.json)."""

import os
import sys


def need(name, what):
    """value of the environment variable `name` (a folder holding `what`); exits with a clear message when it is unset or empty"""
    v = os.environ.get(name, '').strip()
    if not v:
        sys.exit(f'{name} is not set: point it at the folder with {what}')
    return v


def data():
    """bulk data folder (MAGPIE_DATA)"""
    return need('MAGPIE_DATA', 'the bulk data (owner grading folders eyebox-grading and card2-grading)')


def work():
    """scratch folder of this spike (MAGPIE_FALLBACK_WORK): the fit_* and test_* folders with cache.json and records.json"""
    return need('MAGPIE_FALLBACK_WORK', 'the spike scratch outputs (fit_*, test_*, cardshift.json)')


def eagle():
    """eagle card features folder (EAGLE_CARD2): card.json, card_digital.json, bursts.json, bursts_digital.json"""
    return need('EAGLE_CARD2', 'the eagle card features (card.json, bursts.json)')
