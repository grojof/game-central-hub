from datetime import timedelta


def test_process_state_records_an_aware_utc_start_time_without_deprecation_warnings():
    # filterwarnings = error turns datetime.utcnow()'s DeprecationWarning into a failure here.
    from core.process_manager import ProcessState

    state = ProcessState(instance_id=1, process=None)
    assert state.started_at.tzinfo is not None
    assert state.started_at.utcoffset() == timedelta(0)
