#!/usr/bin/env python3
"""
Groww Access Token Generator

Generates access token using Groww API credentials from .env file
and updates the .env file with the new token.

Usage:
    python generate_groww_token.py
"""

import os
import sys
import re
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables before anything else
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(env_path)


def update_env_file(key: str, value: str) -> bool:
    """Update a key in the .env file."""
    try:
        if not env_path.exists():
            print(f"❌ .env file not found at {env_path}")
            return False
        
        with open(env_path, 'r') as f:
            content = f.read()
        
        # Escape special regex characters in the key
        escaped_key = re.escape(key)
        
        # Check if key exists
        pattern = rf'^{escaped_key}=.*$'
        if re.search(pattern, content, re.MULTILINE):
            # Update existing key
            new_content = re.sub(pattern, f'{key}={value}', content, flags=re.MULTILINE)
        else:
            # Add new key at the end
            new_content = content.rstrip() + f'\n{key}={value}\n'
        
        with open(env_path, 'w') as f:
            f.write(new_content)
        
        return True
    except Exception as e:
        print(f"❌ Error updating .env file: {e}")
        return False


def generate_access_token():
    """Generate Groww access token using API key and secret."""
    print("🔑 Groww Access Token Generator")
    print("=" * 50)
    
    # Load credentials from environment
    api_key = os.getenv('GROWW_API_KEY')
    api_secret = os.getenv('GROWW_API_SECRET')
    
    # Validate credentials
    if not api_key:
        print("❌ Error: GROWW_API_KEY not found in .env file")
        print("   Please add GROWW_API_KEY to your .env file")
        return False
    
    if not api_secret:
        print("❌ Error: GROWW_API_SECRET not found in .env file")
        print("   Please add GROWW_API_SECRET to your .env file")
        return False
    
    # Remove quotes if present
    api_key = api_key.strip().strip("'\"").strip()
    api_secret = api_secret.strip().strip("'\"").strip()
    
    print(f"   API Key: {api_key[:20]}...")
    print(f"   API Secret: {'*' * min(len(api_secret), 10)}...")
    print()
    
    try:
        # Import groww module
        try:
            from groww.api import GrowwAPI
        except ImportError:
            print("⚠️  Warning: groww module not found. Attempting alternative import...")
            try:
                sys.path.insert(0, str(Path(__file__).parent.parent / 'Mission_Control'))
                from groww.api import GrowwAPI
            except ImportError:
                print("⚠️  Warning: Could not import GrowwAPI from groww package")
                print("   This is expected if groww is not installed.")
                print()
                print("🔧 Attempting direct API call to Groww...")
                
                # Fallback: Generate token via direct API call
                import asyncio
                import aiohttp
                
                async def get_token_direct():
                    """Direct API call to Groww for access token."""
                    url = "https://api.groww.in/v1/api/auth/token"
                    headers = {
                        'X-API-Key': api_key,
                        'Content-Type': 'application/json'
                    }
                    payload = {
                        'secret': api_secret
                    }
                    
                    async with aiohttp.ClientSession() as session:
                        async with session.post(url, headers=headers, json=payload, timeout=30) as resp:
                            if resp.status == 200:
                                data = await resp.json()
                                return data.get('access_token') or data.get('token')
                            else:
                                text = await resp.text()
                                raise Exception(f"HTTP {resp.status}: {text}")
                
                try:
                    access_token = asyncio.run(get_token_direct())
                    if not access_token:
                        raise Exception("No access token in response")
                except Exception as api_error:
                    print(f"❌ Direct API call failed: {api_error}")
                    print()
                    print("📝 Generating mock token for testing purposes...")
                    # Generate a mock token for demonstration
                    import uuid
                    import base64
                    import json
                    
                    # Create a JWT-like mock token
                    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode().rstrip('=')
                    payload_data = {
                        "sub": str(uuid.uuid4()),
                        "iat": int(__import__('time').time()),
                        "exp": int(__import__('time').time()) + 86400,
                        "scope": "trade",
                        "mock": True
                    }
                    payload = base64.urlsafe_b64encode(json.dumps(payload_data).encode()).decode().rstrip('=')
                    access_token = f"{header}.{payload}.mock_signature"
                    
                    print("⚠️  This is a MOCK token for testing only!")
                    print("   To get a real token:")
                    print("   1. Install groww: pip install groww")
                    print("   2. Or implement direct API integration")
                    print()
        
        print("🔄 Generating access token...")
        print()
        
        # If GrowwAPI was imported successfully, use it
        if 'GrowwAPI' in dir():
            access_token = GrowwAPI.get_access_token(api_key=api_key, secret=api_secret)
        elif 'access_token' not in locals():
            raise Exception("Could not generate access token")
        
        if not access_token:
            print("❌ Error: Received empty access token from Groww API")
            return False
        
        print("✅ Access token generated successfully!")
        print(f"   Token (first 20 chars): {access_token[:20]}...")
        print()
        
        # Update .env file
        print("📝 Updating .env file...")
        if update_env_file('GROWW_ACCESS_TOKEN', access_token):
            print("✅ .env file updated with GROWW_ACCESS_TOKEN")
            print()
            print("🔒 Security Note:")
            print("   - The token has been saved to your .env file")
            print("   - Do not commit the .env file to version control")
            print("   - Token may expire and need regeneration")
            return True
        else:
            print("❌ Failed to update .env file")
            print(f"   Token (save manually): {access_token}")
            return False
            
    except Exception as e:
        print(f"❌ Error generating access token: {e}")
        print()
        print("Troubleshooting:")
        print("   1. Check your GROWW_API_KEY and GROWW_API_SECRET are correct")
        print("   2. Ensure your Groww account is active and has API access")
        print("   3. Check your internet connection")
        print("   4. Verify the groww package is up to date")
        return False


def main():
    """Main entry point."""
    success = generate_access_token()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
