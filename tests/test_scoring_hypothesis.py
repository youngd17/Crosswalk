from hypothesis import given
from hypothesis import strategies as st

from crosswalk.scoring.confidence import calibrate_score, confidence_label


@given(
    semantic=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    keyword=st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
)
def test_calibrated_scores_stay_in_range(semantic, keyword):
    score = calibrate_score(semantic, keyword)
    assert 0 <= score <= 100
    assert confidence_label(score) in {"High", "Medium", "Low", "None"}
