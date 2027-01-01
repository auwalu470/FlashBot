import os
import logging
import aiosqlite
from base58 import b58decode
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solana.rpc.core import RPCException
from solders.keypair import Keypair
from solders.pubkey import Pubkey as PublicKey
from solders.rpc.errors import InvalidParamsMessage
from solders.transaction import Transaction
from solders.message import Message
# An gyara wannan layin a nan
from solders.system_program import transfer as sol_transfer, TransferParams
from spl.token.instructions import transfer_checked, get_associated_token_address
from spl.token.constants import TOKEN_PROGRAM_ID

from config import SOLANA_RPC_URL, USDC_MINT
from security import get_wallet
from fee_manager import get_pending_rewards
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone


async def _dashboard_token_balance(client, account):
    try:
        value = (await client.get_token_account_balance(account)).value
        if value is None:
            raise ValueError("Invalid token account balance response")
        return value
    except RPCException as exc:
        error = exc.args[0] if exc.args else None
        if (not isinstance(error, InvalidParamsMessage)
                or not error.message.startswith("Invalid param: could not find account")):
            raise
        if (await client.get_account_info(account)).value is None:
            return None
        raise


def _usdc_amount(value):
    try:
        decimals = int(value.decimals)
        if decimals != 6:
            raise ValueError("Invalid USDC account balance")
        raw = getattr(value, "amount", None)
        text = getattr(value, "ui_amount_string", None)
        if raw is None and text is None:
            raise ValueError("Missing USDC account balance")
        amount = Decimal(int(raw)).scaleb(-decimals) if raw is not None else Decimal(text)
        if (not amount.is_finite() or amount < 0
                or amount.scaleb(decimals) != amount.scaleb(decimals).to_integral_value()):
            raise ValueError("Invalid USDC account balance")
        if text is not None and Decimal(text) != amount:
            raise ValueError("Inconsistent USDC account balance")
        return amount
    except (AttributeError, ValueError, TypeError, InvalidOperation) as exc:
        raise ValueError("Invalid USDC account balance") from exc

async def get_balances(user_id: int, *, strict: bool = False) -> dict:
    pk_b58 = await get_wallet(user_id)
    if not pk_b58: return {"error": "no_wallet"}

    keypair = Keypair.from_base58_string(pk_b58)
    pubkey = keypair.pubkey()
    balance_as_of = None

    async with AsyncClient(SOLANA_RPC_URL, commitment=Confirmed) as client:
        sol_resp = await client.get_balance(pubkey)
        sol_bal = sol_resp.value / 1e9
        usdc_ata = get_associated_token_address(pubkey, PublicKey.from_string(USDC_MINT))
        try:
            token_value = await _dashboard_token_balance(client, usdc_ata)
            balance_as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")
            exact = Decimal(0) if token_value is None else _usdc_amount(token_value)
            usdc_bal = float(exact)
        except Exception:
            if strict:
                raise
            logging.getLogger(__name__).warning("Could not read USDC balance", exc_info=True)
            return {"error": "balance_unavailable"}

    pending = await get_pending_rewards(user_id)
    result = {"wallet": str(pubkey), "sol": sol_bal, "usdc": usdc_bal, "pending_rewards_usdc": pending, "total_usdc": usdc_bal + pending}
    if strict:
        result["usdc_exact"] = format(exact, "f")
        result["balance_as_of"] = balance_as_of
    return result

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
    
async def get_token_balance_info(user_id: int, mint: str, *, missing_as_zero: bool = False) -> dict:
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

            value = (await _dashboard_token_balance(client, ata) if missing_as_zero
                     else (await client.get_token_account_balance(ata)).value)
            balance_as_of = datetime.now(timezone.utc).isoformat(timespec="seconds")
            if value is None:
                return {
                    "success": False,
                    "account_missing": True,
                    "balance_as_of": balance_as_of,
                    "error": "Token account does not exist.",
                }

            raw_amount = int(value.amount)
            decimals = int(value.decimals)
            if missing_as_zero and (raw_amount < 0 or not 0 <= decimals <= 255):
                raise ValueError("Invalid token account balance")
            ui_amount = float(value.ui_amount or 0)

            return {
                "success": True,
                "raw_amount": raw_amount,
                "decimals": decimals,
                "wallet_address": str(keypair.pubkey()),
                "ui_amount": ui_amount,
                "balance_as_of": balance_as_of,
            }

    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }
        
