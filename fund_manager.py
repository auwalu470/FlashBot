import os
import aiosqlite
from base58 import b58decode
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey as PublicKey
from solders.transaction import Transaction
from solders.message import Message
# An gyara wannan layin a nan
from solders.system_program import transfer as sol_transfer, TransferParams
from spl.token.instructions import transfer_checked, get_associated_token_address
from spl.token.constants import TOKEN_PROGRAM_ID

from config import SOLANA_RPC_URL, USDC_MINT
from security import get_wallet
from fee_manager import get_pending_rewards

async def get_balances(user_id: int, *, strict: bool = False) -> dict:
    pk_b58 = await get_wallet(user_id)
    if not pk_b58: return {"error": "no_wallet"}

    keypair = Keypair.from_base58_string(pk_b58)
    pubkey = keypair.pubkey()

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        sol_resp = await client.get_balance(pubkey)
        sol_bal = sol_resp.value / 1e9
        usdc_ata = get_associated_token_address(pubkey, PublicKey.from_string(USDC_MINT))
        try:
            usdc_resp = await client.get_token_account_balance(usdc_ata)
            usdc_bal = usdc_resp.value.ui_amount or 0.0
        except Exception:
            if strict:
                raise
            usdc_bal = 0.0

    pending = await get_pending_rewards(user_id)
    return {"wallet": str(pubkey), "sol": sol_bal, "usdc": usdc_bal, "pending_rewards_usdc": pending, "total_usdc": usdc_bal + pending}

async def transfer_usdc(user_id: int, to_wallet: str, amount_usdc: float) -> dict:
    pk_b58 = await get_wallet(user_id)
    if not pk_b58: return {"success": False, "error": "No wallet linked."}

    keypair = Keypair.from_base58_string(pk_b58)
    usdc_mint = PublicKey.from_string(USDC_MINT)
    amount_raw = int(amount_usdc * 1_000_000)
    
    sender_ata = get_associated_token_address(keypair.pubkey(), usdc_mint)
    recipient_ata = get_associated_token_address(PublicKey.from_string(to_wallet), usdc_mint)

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        ix = transfer_checked(program_id=TOKEN_PROGRAM_ID, source=sender_ata, mint=usdc_mint, destination=recipient_ata, owner=keypair.pubkey(), amount=amount_raw, decimals=6)
        
        blockhash = (await client.get_latest_blockhash()).value.blockhash
        msg = Message.new_with_blockhash([ix], keypair.pubkey(), blockhash)
        tx = Transaction.new_unsigned(msg)
        tx.sign([keypair], blockhash)
        
        try:
            res = await client.send_transaction(tx)
            return {"success": True, "signature": str(res.value)}
        except Exception as e:
            return {"success": False, "error": str(e)}

async def transfer_sol(user_id: int, to_wallet: str, amount_sol: float) -> dict:
    pk_b58 = await get_wallet(user_id)
    if not pk_b58: return {"success": False, "error": "No wallet linked."}

    keypair = Keypair.from_base58_string(pk_b58)
    lamports = int(amount_sol * 1_000_000_000)

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        ix = sol_transfer(TransferParams(from_pubkey=keypair.pubkey(), to_pubkey=PublicKey.from_string(to_wallet), lamports=lamports))
        
        blockhash = (await client.get_latest_blockhash()).value.blockhash
        msg = Message.new_with_blockhash([ix], keypair.pubkey(), blockhash)
        tx = Transaction.new_unsigned(msg)
        tx.sign([keypair], blockhash)
        
        try:
            res = await client.send_transaction(tx)
            return {"success": True, "signature": str(res.value)}
        except Exception as e:
            return {"success": False, "error": str(e)}

def is_valid_wallet(addr: str) -> bool:
    try:
        PublicKey.from_string(addr)
        return 32 <= len(addr) <= 44
    except Exception:
        return False

async def get_token_balance(user_id: int, mint: str) -> int:
    pk_b58 = await get_wallet(user_id)
    if not pk_b58: return 0
    
    keypair = Keypair.from_base58_string(pk_b58)
    mint_pubkey = PublicKey.from_string(mint)
    ata = get_associated_token_address(keypair.pubkey(), mint_pubkey)

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        try:
            resp = await client.get_token_account_balance(ata)
            return int(resp.value.amount)
        except Exception:
            return 0
    
async def get_token_balance_info(user_id: int, mint: str) -> dict:
    pk_b58 = await get_wallet(user_id)

    if not pk_b58:
        return {
            "success": False,
            "error": "No wallet linked."
        }

    try:
        keypair = Keypair.from_base58_string(pk_b58)
        mint_pubkey = PublicKey.from_string(mint)

        ata = get_associated_token_address(
            keypair.pubkey(),
            mint_pubkey
        )

        async with AsyncClient(
            SOLANA_RPC_URL,
            commitment=Confirmed
        ) as client:

            resp = await client.get_token_account_balance(ata)

            raw_amount = int(resp.value.amount)
            decimals = int(resp.value.decimals)
            ui_amount = float(resp.value.ui_amount or 0)

            return {
                "success": True,
                "raw_amount": raw_amount,
                "decimals": decimals,
                "wallet_address": str(keypair.pubkey()),
                "ui_amount": ui_amount
            }

    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }
        
