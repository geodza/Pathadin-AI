"""Explicit, reviewable research rules; never an automatic clinical sign-out."""
PATTERNS = ('none', 'incomplete_faint', 'complete_weak_moderate',
            'complete_strong', 'incomplete_moderate_strong', 'unassessable')
HER2_SOURCE = 'https://www.cap.org/wp-content/uploads/documents/her2_breast_update_algorithms_2023.pdf'


def membrane_pattern(intensity, complete):
    if complete is None:
        return 'unassessable'
    if intensity == 0:
        return 'none'
    if complete:
        return 'complete_strong' if intensity == 3 else 'complete_weak_moderate'
    return 'incomplete_faint' if intensity == 1 else 'incomplete_moderate_strong'


def candidate(summary, eligible=True):
    """Aggregate cell patterns, not an average of per-field ordinal scores.

    Digital thresholds are not calibrated visual faint/moderate/strong grades.
    Contiguous invasive tumour, controls and discordance require human review.
    """
    n = summary['counted_cells']
    p = summary.get('membrane_patterns', {})
    result = {'value': None, 'kind': 'research_estimate', 'rule': 'breast-her2-patterns-v1',
              'source': HER2_SOURCE, 'requires_review': True, 'reason': '',
              'limitations': 'Unvalidated digital thresholds and candidate masks. Verify invasive tumour identity, controls, membrane localization, homogeneity and discordance.'}
    if not eligible:
        result['reason'] = 'Confirm the breast invasive-tumour context and select saved tumour regions before requesting a HER2 estimate.'
    elif not n:
        result['reason'] = 'No counted cells; a zero score cannot be inferred.'
    elif not p or sum(p.values()) != n or p.get('unassessable', 0):
        result['reason'] = 'Some membrane patterns are not assessable. Review their masks and completeness or exclude unsuitable objects.'
    else:
        strong = p.get('complete_strong', 0)
        complete_low = p.get('complete_weak_moderate', 0)
        unusual = p.get('incomplete_moderate_strong', 0)
        faint = p.get('incomplete_faint', 0)
        # Integer comparisons preserve the distinction between >10% and exactly 10%.
        if strong*10 > n:
            result.update(value='3+', reason=f'{strong}/{n} cells have a complete, strong candidate pattern (>10%). Verify a contiguous homogeneous invasive population.')
        elif complete_low*10 > n:
            result.update(value='2+', reason=f'{complete_low}/{n} cells have complete weak/moderate candidate staining (>10%). Equivocal pattern; pathologist review and ISH assessment are needed.')
        elif strong or unusual or complete_low:
            result.update(value='2+', reason='Focal complete staining or an incomplete moderate/strong pattern needs review as an unusual/equivocal pattern; assess ISH as appropriate.')
        elif faint*10 > n:
            result.update(value='1+', reason=f'{faint}/{n} cells have faint incomplete candidate staining (>10%).')
        else:
            result.update(value='0', reason=f'No candidate staining, or faint incomplete staining in at most 10% of counted cells ({faint}/{n}).')
    return result
