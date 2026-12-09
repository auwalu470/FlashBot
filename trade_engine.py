import os
import logging
from sol_trade_sdk import TradingClient, TradeConfig, SwqosConfig, TradeTokenType, SimpleBuyParams, SimpleSellParams
from settings_manager import get_settings

logger = logging.getLogger(__name__)
_client = None

def get_client():
    """Initialize and return the Solana Trading Client."""
    global _client
    if _client is None:
        rpc_url = os.getenv("SOLANA_RPC_URL")
        
        # In version 9.0.1, SwqosConfig for "Default" does not accept rpc_url.
        # The RPC URL is passed to TradeConfig instead.
        swqos_configs = [
            SwqosConfig(type="Default")
        ]
        
        _client = TradingClient(
            rpc_url=rpc_url,
            private_key=os.getenv("WALLET_PRIVATE_KEY", ""),
            config=TradeConfig(rpc_url, swqos_configs),
        )
    return _client

async def buy_with_usdc(user_id: int, token_mint: str, amount_usdc: float) -> dict:
    """Execute a buy order using USDC."""
    settings = await get_settings(user_id)
    client = get_client()
    
    if hasattr(client.config, 'priority_fee_lamports'):
        client.config.priority_fee_lamports = settings.priority_fee_lamports

    params = SimpleBuyParams(
        input_token_type=TradeTokenType.USDC,
        input_token_amount=int(amount_usdc * 1_000_000),
        mint=token_mint,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
    )
    try:
        result = await client.buy(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}

async def sell_to_usdc(user_id: int, token_mint: str, amount_tokens: int) -> dict:
    """Execute a sell order to USDC."""
    settings = await get_settings(user_id)
    client = get_client()
    
    if hasattr(client.config, 'priority_fee_lamports'):
        client.config.priority_fee_lamports = settings.priority_fee_lamports

    params = SimpleSellParams(
        input_mint=token_mint,
        output_token_type=TradeTokenType.USDC,
        amount=amount_tokens,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
    )
    try:
        result = await client.sell(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}
