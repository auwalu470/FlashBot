import os
import logging

from solders.keypair import Keypair
from sol_trade_sdk import (
    TradingClient,
    TradeConfig,
    TradeTokenType,
    SimpleBuyParams,
    SimpleSellParams,
    BuyAmount,
    DexType
)

from settings_manager import get_settings
from security import get_wallet

logger = logging.getLogger(__name__)

# Client daban ga kowane user
_clients = {}


async def get_client(user_id: int, *, expected_wallet: str | None = None):
    pk_b58 = await get_wallet(user_id)

    if not pk_b58:
        raise ValueError("No active wallet linked to this account.")

    rpc_url = os.getenv("SOLANA_RPC_URL")

    if not rpc_url:
        raise ValueError("SOLANA_RPC_URL is missing.")

    payer = Keypair.from_base58_string(pk_b58)
    wallet_address = str(payer.pubkey())
    if expected_wallet is not None and wallet_address != expected_wallet:
        raise ValueError("Active wallet does not match the limit order wallet.")

    cached = _clients.get(user_id)

    # Idan user ya canza wallet, a sabunta client
    if cached and cached["wallet"] == wallet_address:
        return cached["client"]

    swqos_configs = []
    trade_config = TradeConfig(rpc_url, swqos_configs)

    client = TradingClient(payer, trade_config)

    _clients[user_id] = {
        "wallet": wallet_address,
        "client": client
    }

    return client


async def buy_with_usdc(
    user_id: int,
    token_mint: str,
    amount_usdc: float
) -> dict:

    try:
        settings = await get_settings(user_id)
        client = await get_client(user_id)

        if hasattr(client.config, "priority_fee_lamports"):
            client.config.priority_fee_lamports = (
                settings.priority_fee_lamports
            )

        extension_params = {
            "type": "PumpSwap",
            "params": {}
        }

        params = SimpleBuyParams(
            dex_type=DexType.PUMPSWAP,
            pay_with=TradeTokenType.USDC,
            amount=BuyAmount.with_max_input(
                int(amount_usdc * 1_000_000)
            ),
            mint=token_mint,
            slippage_basis_points=(
                None if settings.auto_slippage
                else settings.slippage_bps
            ),
            extension_params=extension_params
        )

        result = await client.buy(params)

        return {
            "success": True,
            "signature": str(result.signature)
        }

    except Exception as e:
        logger.exception("Buy execution failed for user %s", user_id)

        return {
            "success": False,
            "error": str(e)
        }


async def sell_to_usdc(
    user_id: int,
    token_mint: str,
    amount_tokens: int,
    *,
    expected_wallet: str | None = None
) -> dict:

    try:
        settings = await get_settings(user_id)
        client = await get_client(user_id, expected_wallet=expected_wallet)

        if hasattr(client.config, "priority_fee_lamports"):
            client.config.priority_fee_lamports = (
                settings.priority_fee_lamports
            )

        extension_params = {
            "type": "PumpSwap",
            "params": {}
        }

        params = SimpleSellParams(
            dex_type=DexType.PUMPSWAP,
            receive_as=TradeTokenType.USDC,
            input_mint=token_mint,
            amount=amount_tokens,
            slippage_basis_points=(
                None if settings.auto_slippage
                else settings.slippage_bps
            ),
            extension_params=extension_params
        )

        result = await client.sell(params)

        return {
            "success": True,
            "signature": str(result.signature)
        }

    except Exception as e:
        logger.exception("Sell execution failed for user %s", user_id)

        return {
            "success": False,
            "error": str(e)
        }
        
