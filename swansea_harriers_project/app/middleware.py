# app/middleware.py
import os
from functools import wraps
from flask import request, jsonify, abort

ACCESS_TOKEN = os.getenv("ACCESS_TOKEN", "")
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

def require_access_token(f):
    """Middleware to protect GET endpoints with ACCESS_TOKEN."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Check for token in query param, header, or cookie
        token = (
            request.args.get("key") or
            request.headers.get("Authorization", "").replace("Bearer ", "").strip() or
            request.cookies.get("access_token")
        )
        
        if not ACCESS_TOKEN:
            # No token configured, allow access (dev mode)
            return f(*args, **kwargs)
        
        if token != ACCESS_TOKEN:
            return jsonify({"error": "Unauthorized"}), 401
        
        return f(*args, **kwargs)
    return decorated_function


def require_admin_token(f):
    """Middleware to protect admin endpoints with ADMIN_TOKEN."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = (
            request.headers.get("Authorization", "").replace("Bearer ", "").strip() or
            request.headers.get("X-Admin-Token", "").strip()
        )
        
        if not ADMIN_TOKEN:
            return jsonify({"error": "Admin token not configured"}), 500
        
        if token != ADMIN_TOKEN:
            return jsonify({"error": "Unauthorized"}), 401
        
        return f(*args, **kwargs)
    return decorated_function
