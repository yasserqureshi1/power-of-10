# app/middleware.py
import os
from functools import wraps
from flask import request, jsonify, abort
from datetime import datetime
from app.database import get_connection

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

def require_access_token(f):
    """Middleware to protect endpoints - checks user_tokens table and tracks usage."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Check for token in query param, header, or cookie
        token = (
            request.args.get("token") or  # ?token=xxx
            request.args.get("key") or    # ?key=xxx (backward compat)
            request.headers.get("Authorization", "").replace("Bearer ", "").strip() or
            request.cookies.get("access_token")
        )
        
        if not token:
            return jsonify({"error": "Unauthorized - No token provided"}), 401
        
        # Check if it's the admin token (admins can also view)
        if ADMIN_TOKEN and token == ADMIN_TOKEN:
            return f(*args, **kwargs)
        
        # Check user_tokens table
        conn = get_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT id, email, first_name, last_name, status 
            FROM user_tokens 
            WHERE token = ? AND status = 'active'
        """, (token,))
        
        user = cur.fetchone()
        
        if not user:
            conn.close()
            return jsonify({"error": "Unauthorized - Invalid or revoked token"}), 401
        
        # Update usage tracking
        cur.execute("""
            UPDATE user_tokens 
            SET last_accessed = ?, access_count = access_count + 1
            WHERE token = ?
        """, (datetime.now().isoformat(), token))
        
        conn.commit()
        conn.close()
        
        # Attach user info to request for potential use in routes
        request.user = {
            'id': user[0],
            'email': user[1],
            'first_name': user[2],
            'last_name': user[3]
        }
        
        return f(*args, **kwargs)
    return decorated_function


def require_admin_token(f):
    """Middleware to protect admin endpoints with ADMIN_TOKEN ONLY."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Check for admin token in query param or headers
        token = (
            request.args.get("token") or
            request.headers.get("Authorization", "").replace("Bearer ", "").strip() or
            request.headers.get("X-Admin-Token", "").strip()
        )
        
        if not ADMIN_TOKEN:
            # Dev mode: no admin token configured
            return f(*args, **kwargs)
        
        # ONLY accept ADMIN_TOKEN (not ACCESS_TOKEN)
        if token != ADMIN_TOKEN:
            return jsonify({"error": "Unauthorized - Admin access required"}), 403
        
        return f(*args, **kwargs)
    return decorated_function
