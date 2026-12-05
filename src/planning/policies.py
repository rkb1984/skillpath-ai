"""Versioned, capacity-independent greedy policy."""
from fractions import Fraction

POLICY_VERSION = '1.0.0'


def selection_key(mid, new_skills, incremental_hours):
    """Minimize hours per newly covered requirement; stable, exact decimal ties."""
    return (incremental_hours / len(new_skills), incremental_hours, mid)


def effort(value):
    """Exact rational representation of the published decimal hours."""
    if type(value) not in (int, float):
        raise ValueError('Invalid module duration')
    result = Fraction(str(value))
    if result <= 0:
        raise ValueError('Invalid module duration')
    return result
