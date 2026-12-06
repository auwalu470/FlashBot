import os
from base58 import b58decode
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey as PublicKey
from solders.transaction import Transaction
from solders.message import Message
from spl.token.instructions import transfer_checked, get_associated_token_address
from spl.token.constants import TOKEN_PROGRAM_ID
from config import USDC_MINT, SOLANA_RPC_URL

async def send_usdc(recipient_wallet: str, amount_usdc: float, sender_keypair: Keypair = None) -> dict:
    if sender_keypair is None:
        pk = os.getenv("WALLET_PRIVATE_KEY", "")
        if not pk: return {"success": False, "error": "No Bot Wallet configured"}
        sender_keypair = Keypair.from_base58_string(pk)

    amount_raw = int(amount_usdc * 1_000_000)
    usdc_mint = PublicKey.from_string(USDC_MINT)
    
    sender_ata = get_associated_token_address(sender_keypair.pubkey(), usdc_mint)
    recipient_ata = get_associated_token_address(PublicKey.from_string(recipient_wallet), usdc_mint)

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        ix = transfer_checked(program_id=TOKEN_PROGRAM_ID, source=sender_ata, mint=usdc_mint, destination=recipient_ata, owner=sender_keypair.pubkey(), amount=amount_raw, decimals=6)
        
        blockhash = (await client.get_latest_blockhash()).value.blockhash
        msg = Message.new_with_blockhash([ix], sender_keypair.pubkey(), blockhash)
        tx = Transaction.new_unsigned(msg)
        tx.sign([sender_keypair], blockhash)
        
        try:
            res = await client.send_transaction(tx)
            return {"success": True, "signature": str(res.value)}
        except Exception as e:
            return {"success": False, "error": str(e)}
