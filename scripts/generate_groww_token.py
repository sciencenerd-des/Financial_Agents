#!/usr/bin/env python3
"""
Generate Groww Access Token
Uses GROWW_API_KEY and GROWW_API_SECRET from .env to generate access token
"""

import os
import sys
from pathlib import Path

# Load environment variables
from dotenv import load_dotenv
load_dotenv()


def generate_access_token():
    """Generate Groww access token from API key and secret"""
    
    api_key = os.getenv('GROWW_API_KEY')
    secret = os.getenv('GROWW_API_SECRET')
    
    if not api_key:
        print("❌ Error: GROWW_API_KEY not found in environment")
        sys.exit(1)
    
    if not secret:
        print("❌ Error: GROWW_API_SECRET not found in environment")
        sys.exit(1)
    
    print("🔑 Generating Groww access token...")
    print(f"   API Key: {api_key[:30]}...")
    print(f"   Secret: {secret[:10]}...")
    
    try:
        # Try importing groww package
        try:
            from groww.api import GrowwAPI
        except ImportError:
            print("⚠️  groww package not installed, trying growwapi...")
            try:
                from growwapi import GrowwAPI
            except ImportError:
                print("❌ Error: Neither 'groww' nor 'growwapi' package installed")
                print("   Install with: pip3 install growwapi")
                return None
        
        # Generate access token
        access_token = GrowwAPI.get_access_token(api_key=api_key, secret=secret)
        
        print(f"✅ Access token generated successfully!")
        print(f"   Token: {access_token[:50]}...")
        
        return access_token
        
    except Exception as e:
        print(f"❌ Error generating token: {e}")
        return None


def update_env_file(token: str):
    """Update .env file with the new access token"""
    
    env_path = Path('.env')
    
    if not env_path.exists():
        print(f"❌ Error: .env file not found at {env_path.absolute()}")
        sys.exit(1)
    
    # Read current content
    content = env_path.read_text()
    
    # Check if GROWW_ACCESS_TOKEN already exists
    if 'GROWW_ACCESS_TOKEN=' in content:
        # Replace existing token
        lines = content.split('\n')
        new_lines = []
        for line in lines:
            if line.startswith('GROWW_ACCESS_TOKEN='):
                new_lines.append(f'GROWW_ACCESS_TOKEN={token}')
            else:
                new_lines.append(line)
        new_content = '\n'.join(new_lines)
    else:
        # Add new token
        new_content = content + f'\nGROWW_ACCESS_TOKEN={token}\n'
    
    # Write back
    env_path.write_text(new_content)
    print(f"✅ Updated .env file with new access token")


def test_token(token: str):
    """Test the access token by making a simple API call"""
    
    print("\n🧪 Testing access token...")
    
    try:
        import httpx
        
        # Try to fetch NIFTY price as a test
        url = "https://groww.in/v1/api/stocks_data/v2/tr_live_prices/exchange/NSE/segment/CASH/NSE_INDEX|Nifty%2050"
        
        headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
            'User-Agent': 'Mozilla/5.0 (compatible; FinancialAgents/1.0)'
        }
        
        response = httpx.get(url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            price = data.get('close') or data.get('ltp') or data.get('lastPrice')
            print(f"✅ Token is valid! NIFTY price: ₹{price}")
            return True
        else:
            print(f"⚠️  Token test returned status {response.status_code}")
            return False
            
    except Exception as e:
        print(f"⚠️  Token test failed: {e}")
        return False


def main():
    """Main entry point"""
    
    print("="*60)
    print("Groww Access Token Generator")
    print("="*60)
    
    # Generate token
    token = generate_access_token()
    
    if not token:
        print("\n❌ Failed to generate access token")
        sys.exit(1)
    
    # Update .env file
    update_env_file(token)
    
    # Test token
    test_token(token)
    
    print("\n" + "="*60)
    print("✅ Done! Access token saved to .env")
    print("="*60)


if __name__ == "__main__":
    main()
