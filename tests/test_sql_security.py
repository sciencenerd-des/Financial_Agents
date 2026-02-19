#!/usr/bin/env python3
"""
SQL Injection and Input Validation Tests

Tests to verify:
- DEF-002: All SQL queries are parameterized (no f-strings/.format in SQL)
- DEF-003: Input validation rejects bad data
- DEF-010: SQLite timeouts work
- O-010: Maximum limits cannot be bypassed
"""

import sys
import os
import sqlite3
import pytest
from pathlib import Path
from datetime import datetime

# Add paths
sys.path.insert(0, os.path.expanduser("~/Developer/Financial_Agents/scripts"))
sys.path.insert(0, os.path.expanduser("~/Developer/Financial_Agents/Mission_Control"))
sys.path.insert(0, os.path.expanduser("~/Developer/Financial_Agents"))


class TestInputValidation:
    """Test input validation functions"""
    
    def test_validate_symbol_valid(self):
        """Test valid symbols pass validation"""
        from pnl_tracker import validate_symbol
        
        assert validate_symbol("RELIANCE") == "RELIANCE"
        assert validate_symbol("nifty") == "NIFTY"
        assert validate_symbol("NIFTY50") == "NIFTY50"
    
    def test_validate_symbol_invalid(self):
        """Test invalid symbols are rejected"""
        from pnl_tracker import validate_symbol
        
        with pytest.raises(ValueError):
            validate_symbol("")  # Empty
        with pytest.raises(ValueError):
            validate_symbol("AB")  # Too short
        with pytest.raises(ValueError):
            validate_symbol("VERYLONGSYMBOLNAME")  # Too long
        with pytest.raises(ValueError):
            validate_symbol("SYM!")  # Invalid char
    
    def test_validate_limit_valid(self):
        """Test valid limits pass"""
        from pnl_tracker import validate_limit
        
        assert validate_limit(1) == 1
        assert validate_limit(50) == 50
        assert validate_limit(100) == 100
    
    def test_validate_limit_invalid(self):
        """Test invalid limits are rejected"""
        from pnl_tracker import validate_limit
        
        with pytest.raises(ValueError):
            validate_limit(0)
        with pytest.raises(ValueError):
            validate_limit(-1)
        with pytest.raises(ValueError):
            validate_limit(101)  # Exceeds max
        with pytest.raises(ValueError):
            validate_limit("abc")  # Non-integer
    
    def test_validate_days_valid(self):
        """Test valid days pass"""
        from pnl_tracker import validate_days
        
        assert validate_days(1) == 1
        assert validate_days(30) == 30
        assert validate_days(365) == 365
    
    def test_validate_days_invalid(self):
        """Test invalid days are rejected"""
        from pnl_tracker import validate_days
        
        with pytest.raises(ValueError):
            validate_days(0)
        with pytest.raises(ValueError):
            validate_days(-1)
        with pytest.raises(ValueError):
            validate_days(366)  # Exceeds max
        with pytest.raises(ValueError):
            validate_days("abc")


class TestSQLInjectionPrevention:
    """Test that SQL injection attempts are blocked"""
    
    def test_pnl_tracker_no_format_in_sql(self):
        """Verify pnl_tracker uses parameters not .format()"""
        import pnl_tracker
        import inspect
        
        source = inspect.getsource(pnl_tracker)
        
        # Should not have .format() in SQL queries
        assert '.format(days)' not in source, "SQL injection vulnerability: .format() in SQL"
        assert 'f"' not in source or "date('now'" not in source, "SQL injection: f-string in SQL"
    
    def test_sqlite_timeout_configuration(self):
        """Test that SQLite connections have timeouts"""
        from pnl_tracker import get_db_connection
        
        # Create temp DB
        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name
        
        try:
            conn = get_db_connection(db_path)
            
            # Check PRAGMA settings
            cursor = conn.execute("PRAGMA busy_timeout")
            busy_timeout = cursor.fetchone()[0]
            assert busy_timeout == 5000, f"Busy timeout should be 5000ms, got {busy_timeout}"
            
            conn.close()
        finally:
            os.unlink(db_path)


class TestUnifiedTradeManager:
    """Test unified_trade_manager security"""
    
    def test_validate_symbol_in_manager(self):
        """Test symbol validation in unified_trade_manager"""
        from unified_trade_manager import validate_symbol, validate_limit
        
        # Valid
        assert validate_symbol("NIFTY") == "NIFTY"
        
        # Invalid
        with pytest.raises(ValueError):
            validate_symbol("DROP TABLE trades--")
    
    def test_database_timeout_settings(self):
        """Test that unified_trade_manager uses timeouts"""
        import unified_trade_manager
        import inspect
        
        source = inspect.getsource(unified_trade_manager)
        
        # Should use get_db_connection with timeouts
        assert 'timeout=10.0' in source, "Missing connection timeout"
        assert 'busy_timeout = 5000' in source, "Missing busy timeout"


class TestDataStore:
    """Test Mission_Control data_store security"""
    
    def test_validate_functions_exist(self):
        """Test validation functions exist"""
        import data_store
        
        assert hasattr(data_store, 'validate_symbol')
        assert hasattr(data_store, 'validate_limit')
        assert hasattr(data_store, 'validate_date_range')
    
    def test_validate_date_range(self):
        """Test date range validation"""
        from data_store import validate_date_range
        
        # Valid
        start, end = validate_date_range("2024-01-01", "2024-01-30")
        assert start is not None
        
        # End before start
        with pytest.raises(ValueError):
            validate_date_range("2024-02-01", "2024-01-01")
        
        # More than 90 days
        with pytest.raises(ValueError):
            validate_date_range("2024-01-01", "2024-05-01")  # 120 days


class TestRepository:
    """Test workflows repository security"""
    
    def test_validate_correlation_id(self):
        """Test correlation ID validation"""
        from workflows.repository import validate_correlation_id, validate_limit
        
        # Valid
        assert validate_correlation_id("abc-123_DEF") == "abc-123_DEF"
        
        # Invalid characters
        with pytest.raises(ValueError):
            validate_correlation_id("abc; DROP TABLE--")
        
        # Too long
        with pytest.raises(ValueError):
            validate_correlation_id("a" * 101)
    
    def test_limit_validation_in_repository(self):
        """Test limit validation"""
        from workflows.repository import validate_limit
        
        with pytest.raises(ValueError):
            validate_limit(200)  # Exceeds max


def run_tests():
    """Run all tests"""
    print("=" * 60)
    print("SQL INJECTION & INPUT VALIDATION TESTS")
    print("=" * 60)
    
    # Run with pytest if available
    try:
        exit_code = pytest.main([__file__, '-v', '--tb=short'])
        return exit_code
    except Exception as e:
        print(f"pytest error: {e}")
        print("Running basic assertions...")
        
        # Basic smoke tests
        from pnl_tracker import validate_symbol, validate_limit
        assert validate_symbol("TEST") == "TEST"
        try:
            validate_symbol(";DROP")
            assert False, "Should have raised ValueError"
        except ValueError:
            pass
        print("✅ Basic validation tests passed")
        return 0


if __name__ == '__main__':
    sys.exit(run_tests())
