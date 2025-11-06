# tests/test_core_logic.py
"""
Unit tests for core logic: event normalization, SB window, active flag, time parsing.
Run with: python -m pytest tests/test_core_logic.py -v
"""
import sys
import os
from datetime import date, timedelta

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.scraper import (
    classify_event, 
    perf_to_seconds, 
    seconds_to_display,
    date_cutoff_months,
    date_cutoff_years,
    parse_po10_date
)


class TestEventNormalization:
    """Test canonical event classification."""
    
    def test_800m_variants(self):
        assert classify_event("800m") == "800"
        assert classify_event("800") == "800"
        assert classify_event("Men 800m Heat 1") == "800"
    
    def test_1500m_variants(self):
        assert classify_event("1500m") == "1500"
        assert classify_event("1500") == "1500"
    
    def test_5000_track_vs_road(self):
        assert classify_event("5000m") == "5000_track"
        assert classify_event("5k") == "5k_road"
        assert classify_event("5 km") == "5k_road"
    
    def test_10000_track_vs_road(self):
        assert classify_event("10000m") == "10000_track"
        assert classify_event("10k") == "10k_road"
        assert classify_event("10 km") == "10k_road"
    
    def test_marathon(self):
        assert classify_event("Marathon") == "marathon"
        assert classify_event("Half Marathon") == "half_marathon"
    
    def test_parkrun(self):
        assert classify_event("parkrun") == "parkrun"
        assert classify_event("Parkrun") == "parkrun"
    
    def test_unknown_event(self):
        assert classify_event("400m") is None
        assert classify_event("Triple Jump") is None


class TestTimeConversion:
    """Test performance time parsing and conversion."""
    
    def test_seconds_only(self):
        assert perf_to_seconds("59.3") == 59.3
        assert perf_to_seconds("12.45") == 12.45
    
    def test_minutes_seconds(self):
        assert perf_to_seconds("3:45.2") == 225.2
        assert perf_to_seconds("15:23") == 923.0
    
    def test_hours_minutes_seconds(self):
        assert perf_to_seconds("2:15:30") == 8130.0
        assert perf_to_seconds("1:05:15.5") == 3915.5
    
    def test_display_conversion(self):
        assert seconds_to_display(59.3) == "59.3"
        assert seconds_to_display(225.2) == "3:45.2"
        assert seconds_to_display(923.0) == "15:23"
    
    def test_none_handling(self):
        assert perf_to_seconds(None) is None
        assert perf_to_seconds("") is None
        assert seconds_to_display(None) is None


class TestDateWindows:
    """Test rolling window calculations for SB/Recent/Active."""
    
    def test_cutoff_months(self):
        cutoff = date_cutoff_months(12)
        expected = date.today() - timedelta(days=int(12 * 30.44))
        assert abs((cutoff - expected).days) <= 1  # Allow 1 day difference
    
    def test_cutoff_years(self):
        cutoff = date_cutoff_years(5)
        expected = date.today() - timedelta(days=int(5 * 365.25))
        assert abs((cutoff - expected).days) <= 1
    
    def test_sb_window_is_12_months(self):
        """SB should use 12-month rolling window, not calendar year."""
        from app.scraper import SB_MONTHS
        assert SB_MONTHS == 12


class TestDateParsing:
    """Test Power of 10 date format parsing."""
    
    def test_standard_format(self):
        assert parse_po10_date("15 Sep 2024") == date(2024, 9, 15)
        assert parse_po10_date("01 Jan 2023") == date(2023, 1, 1)
    
    def test_two_digit_year(self):
        d = parse_po10_date("15 Sep 24")
        assert d is not None
        assert d.month == 9
        assert d.day == 15
    
    def test_invalid_date(self):
        assert parse_po10_date("") is None
        assert parse_po10_date(None) is None
        assert parse_po10_date("invalid") is None


class TestActiveLogic:
    """Test active athlete flag calculation."""
    
    def test_active_years_config(self):
        """Verify ACTIVE_YEARS is correctly set to 5."""
        from app.scraper import ACTIVE_YEARS
        assert ACTIVE_YEARS == int(os.getenv("ACTIVE_YEARS", "5"))
        assert ACTIVE_YEARS >= 5  # Should be at least 5 years


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
