import os
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solana.keypair import Keypair
from solana.publickey import PublicKey
from solana.transaction import Transaction
from spl.token.instructions import transfer_checked, get_associated_token_address
from spl.token.constants import TOKEN_PROGRAM_ID
from base58 import b58decode
from config import USDC_MINT, SOLANA_RPC_URL

async def send_usdc(recipient_wallet: str, amount_usdc: float, sender_keypair: Keypair = None) -> dict:
    if sender_keypair is None:
        pk = os.getenv("WALLET_PRIVATE_KEY", "")
        if not pk: return {"success": False, "error": "No Bot Wallet configured"}
        sender_keypair = Keypair.from_secret_key(b58decode(pk))

    amount_raw = int(amount_usdc * 1_000_000)
    usdc_mint = PublicKey(USDC_MINT)
    sender_ata = get_associated_token_address(sender_keypair.public_key, usdc_mint)
    recipient_ata = get_associated_token_address(PublicKey(recipient_wallet), usdc_mint)

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        ix = transfer_checked(program_id=TOKEN_PROGRAM_ID, source=sender_ata, mint=usdc_mint, destination=recipient_ata, owner=sender_keypair.public_key, amount=amount_raw, decimals=6)
        tx = Transaction().add(ix)
        tx.recent_blockhash = (await client.get_latest_blockhash()).value.blockhash
        tx.sign(sender_keypair)
        try:
            res = await client.send_transaction(tx, sender_keypair)
            return {"success": True, "signature": res.value}
        except Exception as e:
            return {"success": False, "error": str(e)}
