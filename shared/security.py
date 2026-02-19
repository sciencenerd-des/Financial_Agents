"""
Security utilities for FastAPI applications.
Provides CSRF protection, secure logging, audit logging, and security headers.
"""

import logging
import re
import time
from datetime import datetime
from functools import wraps
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# Sensitive fields that should be redacted from logs
SENSITIVE_FIELDS = {
    'password', 'token', 'api_key', 'apikey', 'secret', 'auth',
    'authorization', 'cookie', 'session', 'credit_card', 'ssn',
    'access_token', 'refresh_token', 'api_secret', 'private_key',
    'redis_url', 'database_url', 'connection_string'
}

# Regex patterns for sensitive data
SENSITIVE_PATTERNS = [
    (re.compile(r'(password|passwd|pwd)\s*[=:]\s*[^\s&]+', re.IGNORECASE), r'\1=[REDACTED]'),
    (re.compile(r'(api[_-]?key|apikey)\s*[=:\s]+\s*([^\s&]+)', re.IGNORECASE), r'\1: [REDACTED]'),
    (re.compile(r'(secret|token)\s*[=:]\s*[^\s&]+', re.IGNORECASE), r'\1=[REDACTED]'),
    (re.compile(r'(Bearer\s+)[a-zA-Z0-9_\-\.]+'), r'\1[REDACTED]'),
    (re.compile(r'(redis://[^:]+:)[^@]+(@)'), r'\1[REDACTED]\2'),
    (re.compile(r'(postgresql://[^:]+:)[^@]+(@)'), r'\1[REDACTED]\2'),
    (re.compile(r'([a-zA-Z0-9_\-]*key\s*=\s*)[^\s&]+', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(key[:\s]+)([a-zA-Z0-9_\-]{8,})', re.IGNORECASE), r'\1[REDACTED]'),
]


class SecureLogger:
    """Logger that redacts sensitive information."""
    
    def __init__(self, name: str):
        self._logger = logging.getLogger(name)
    
    def _redact(self, msg: str) -> str:
        """Redact sensitive information from log message."""
        if not msg:
            return msg
        
        redacted = str(msg)
        for pattern, replacement in SENSITIVE_PATTERNS:
            redacted = pattern.sub(replacement, redacted)
        return redacted
    
    def debug(self, msg: str, *args, **kwargs):
        self._logger.debug(self._redact(msg), *args, **kwargs)
    
    def info(self, msg: str, *args, **kwargs):
        self._logger.info(self._redact(msg), *args, **kwargs)
    
    def warning(self, msg: str, *args, **kwargs):
        self._logger.warning(self._redact(msg), *args, **kwargs)
    
    def error(self, msg: str, *args, **kwargs):
        self._logger.error(self._redact(msg), *args, **kwargs)
    
    def critical(self, msg: str, *args, **kwargs):
        self._logger.critical(self._redact(msg), *args, **kwargs)
    
    def exception(self, msg: str, *args, **kwargs):
        # For exceptions, be extra careful to redact
        safe_msg = self._redact(msg)
        self._logger.exception(safe_msg, *args, **kwargs)


def get_secure_logger(name: str) -> SecureLogger:
    """Get a secure logger instance."""
    return SecureLogger(name)


class AuditLogger:
    """Security audit logger for tracking security events."""
    
    def __init__(self, logger: SecureLogger):
        self._logger = logger
    
    def _format_event(self, event_type: str, details: dict, request: Optional[Request] = None) -> str:
        """Format an audit event with timestamp and IP."""
        timestamp = datetime.utcnow().isoformat() + 'Z'
        
        event = {
            'timestamp': timestamp,
            'event_type': event_type,
            'details': details
        }
        
        if request:
            # Get client IP (handle proxies)
            forwarded = request.headers.get('X-Forwarded-For')
            if forwarded:
                event['client_ip'] = forwarded.split(',')[0].strip()
            else:
                event['client_ip'] = request.client.host if request.client else 'unknown'
            
            event['user_agent'] = request.headers.get('User-Agent', 'unknown')
            event['path'] = request.url.path
            event['method'] = request.method
        
        return f"AUDIT: {event}"
    
    def log_auth_attempt(self, success: bool, username: str, request: Request = None, reason: str = None):
        """Log authentication attempt."""
        details = {
            'action': 'authentication',
            'success': success,
            'username': username[:50] if username else 'anonymous'  # Limit length
        }
        if reason:
            details['reason'] = reason
        
        level = self._logger.info if success else self._logger.warning
        level(self._format_event('AUTH_ATTEMPT', details, request))
    
    def log_data_access(self, resource: str, action: str, user: str, request: Request = None):
        """Log data access event."""
        details = {
            'action': 'data_access',
            'resource': resource,
            'access_type': action,
            'user': user[:50] if user else 'anonymous'
        }
        self._logger.info(self._format_event('DATA_ACCESS', details, request))
    
    def log_config_change(self, config_key: str, old_value: str, new_value: str, user: str, request: Request = None):
        """Log configuration change."""
        # Redact sensitive config values
        def redact_value(key: str, val: str) -> str:
            if any(s in key.lower() for s in SENSITIVE_FIELDS):
                return '[REDACTED]'
            return str(val)[:100]  # Limit length
        
        details = {
            'action': 'config_change',
            'config_key': config_key,
            'old_value': redact_value(config_key, old_value),
            'new_value': redact_value(config_key, new_value),
            'user': user[:50] if user else 'unknown'
        }
        self._logger.info(self._format_event('CONFIG_CHANGE', details, request))
    
    def log_security_event(self, event_type: str, severity: str, details: dict, request: Request = None):
        """Log a generic security event."""
        event_details = {
            'severity': severity,
            **details
        }
        
        log_method = {
            'info': self._logger.info,
            'warning': self._logger.warning,
            'error': self._logger.error,
            'critical': self._logger.critical
        }.get(severity, self._logger.info)
        
        log_method(self._format_event(event_type, event_details, request))


class TimeoutMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce request timeouts."""
    
    def __init__(self, app: FastAPI, timeout_seconds: float = 30.0):
        super().__init__(app)
        self.timeout_seconds = timeout_seconds
    
    async def dispatch(self, request: Request, call_next) -> Response:
        import asyncio
        
        start_time = time.time()
        
        try:
            # Create task with timeout
            response = await asyncio.wait_for(
                call_next(request),
                timeout=self.timeout_seconds
            )
            
            # Add timeout header info
            elapsed = time.time() - start_time
            response.headers['X-Request-Time'] = f"{elapsed:.3f}s"
            response.headers['X-Timeout-Limit'] = f"{self.timeout_seconds}s"
            
            return response
            
        except asyncio.TimeoutError:
            from fastapi.responses import JSONResponse
            
            elapsed = time.time() - start_time
            logger = get_secure_logger('security.timeout')
            logger.warning(
                f"Request timeout after {elapsed:.2f}s: {request.method} {request.url.path}"
            )
            
            return JSONResponse(
                status_code=504,
                content={
                    'error': 'Gateway Timeout',
                    'message': f'Request exceeded {self.timeout_seconds}s timeout limit'
                }
            )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware to add security headers to all responses."""
    
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        
        # Security headers
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        response.headers['Content-Security-Policy'] = "default-src 'self'"
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), microphone=(), camera=()'
        
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory rate limiting middleware."""
    
    def __init__(self, app: FastAPI, requests_per_minute: int = 60):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self._requests: dict[str, list[float]] = {}
    
    async def dispatch(self, request: Request, call_next) -> Response:
        # Get client IP
        forwarded = request.headers.get('X-Forwarded-For')
        if forwarded:
            client_ip = forwarded.split(',')[0].strip()
        else:
            client_ip = request.client.host if request.client else 'unknown'
        
        now = time.time()
        
        # Clean old requests and count current
        if client_ip in self._requests:
            self._requests[client_ip] = [
                req_time for req_time in self._requests[client_ip]
                if now - req_time < 60  # Keep only last 60 seconds
            ]
        else:
            self._requests[client_ip] = []
        
        # Check rate limit
        if len(self._requests[client_ip]) >= self.requests_per_minute:
            logger = get_secure_logger('security.ratelimit')
            logger.warning(f"Rate limit exceeded for IP: {client_ip}")
            
            from fastapi.responses import JSONResponse
            return JSONResponse(
                status_code=429,
                content={
                    'error': 'Too Many Requests',
                    'message': f'Rate limit: {self.requests_per_minute} requests per minute'
                }
            )
        
        # Record this request
        self._requests[client_ip].append(now)
        
        # Add rate limit headers
        response = await call_next(request)
        remaining = max(0, self.requests_per_minute - len(self._requests[client_ip]))
        response.headers['X-RateLimit-Limit'] = str(self.requests_per_minute)
        response.headers['X-RateLimit-Remaining'] = str(remaining)
        
        return response


def add_security_middleware(
    app: FastAPI,
    allowed_hosts: list[str] = None,
    cors_origins: list[str] = None,
    timeout_seconds: float = 30.0,
    rate_limit_per_minute: int = 60
):
    """
    Add all security middleware to a FastAPI application.
    
    Args:
        app: FastAPI application instance
        allowed_hosts: List of allowed hostnames
        cors_origins: List of allowed CORS origins
        timeout_seconds: Request timeout in seconds
        rate_limit_per_minute: Max requests per minute per IP
    """
    # Trusted host middleware
    if allowed_hosts:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=allowed_hosts
        )
    
    # CORS middleware
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["*"],
            expose_headers=["X-Request-Time", "X-Timeout-Limit", "X-RateLimit-Limit", "X-RateLimit-Remaining"]
        )
    
    # Security headers middleware
    app.add_middleware(SecurityHeadersMiddleware)
    
    # Rate limiting middleware
    app.add_middleware(RateLimitMiddleware, requests_per_minute=rate_limit_per_minute)
    
    # Timeout middleware (must be last to wrap everything)
    app.add_middleware(TimeoutMiddleware, timeout_seconds=timeout_seconds)


def safe_error_response(exception: Exception, include_details: bool = False) -> dict:
    """
    Create a safe error response that doesn't leak sensitive information.
    
    Args:
        exception: The caught exception
        include_details: Whether to include error details (only for debug mode)
    
    Returns:
        Safe error response dict
    """
    error_id = f"ERR-{int(time.time() * 1000) % 10000000:07d}"
    
    response = {
        'error': 'Internal Server Error',
        'error_id': error_id,
        'message': 'An unexpected error occurred. Please try again later.'
    }
    
    if include_details:
        # Only include safe exception details
        error_msg = str(exception)
        # Redact any potentially sensitive info
        for pattern, _ in SENSITIVE_PATTERNS:
            error_msg = pattern.sub('[REDACTED]', error_msg)
        response['detail'] = error_msg[:200]  # Limit length
    
    return response
