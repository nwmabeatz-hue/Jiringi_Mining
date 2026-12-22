import aiohttp
from decimal import Decimal

async def find_payment(address, comment, expected_ton, api_key=""):
    # TON Center v2 transaction lookup. A matching incoming transfer must have
    # the exact comment and at least the invoice amount.
    url = f"https://toncenter.com/api/v2/getTransactions?address={address}&limit=100"
    headers = {"X-API-Key": api_key} if api_key else {}
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=20) as resp:
            resp.raise_for_status()
            payload = await resp.json()
    for tx in payload.get("result", []):
        msg = tx.get("in_msg") or {}
        body = msg.get("message", "") or ""
        value = Decimal(str(msg.get("value", "0"))) / Decimal(10**9)
        if body == comment and value >= expected_ton:
            return tx.get("transaction_id", {}).get("hash", "")
    return None
