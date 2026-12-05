
from base58 import b58decode
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from spl.token.instructions import get_associated_token_address

from config import SOLANA_RPC_URL, USDC_MINT
from security import get_wallet


async def get_balances(user_id: int) -> dict:
    pk_b58 = await get_wallet(user_id)

    if not pk_b58:
        return {"error": "no_wallet"}

    keypair = Keypair.from_bytes(b58decode(pk_b58))
    pubkey = keypair.pubkey()

    async with AsyncClient(
        SOLANA_RPC_URL,
        commitment=Confirmed
    ) as client:

        sol_resp = await client.get_balance(pubkey)
        sol_balance = sol_resp.value / 1e9

        usdc_ata = get_associated_token_address(
            pubkey,
            Pubkey.from_string(USDC_MINT)
        )

        try:
            usdc_resp = await client.get_token_account_balance(usdc_ata)
            usdc_balance = usdc_resp.value.ui_amount or 0.0
        except Exception:
            usdc_balance = 0.0

    from fee_manager import get_pending_rewards
    pending = await get_pending_rewards(user_id)

    return {
        "wallet": str(pubkey),
        "sol": sol_balance,
        "usdc": usdc_balance,
        "pending_rewards_usdc": pending,
        "total_usdc": usdc_balance + pending
        }
    
