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

logger = logging.getLogger(__name__)
_client = None

def get_client():
    """Initialize and return the Solana Trading Client."""
    global _client
    if _client is None:
        rpc_url = os.getenv("SOLANA_RPC_URL")
        private_key = os.getenv("WALLET_PRIVATE_KEY", "")
        
        payer = Keypair.from_base58_string(private_key)
        swqos_configs = []
        trade_config = TradeConfig(rpc_url, swqos_configs)
        
        _client = TradingClient(payer, trade_config)
    return _client

async def buy_with_usdc(user_id: int, token_mint: str, amount_usdc: float) -> dict:
    """Execute a buy order using USDC."""
    settings = await get_settings(user_id)
    client = get_client()
    
    if hasattr(client.config, 'priority_fee_lamports'):
        client.config.priority_fee_lamports = settings.priority_fee_lamports

    # Anan muna amfani da BuyAmount.with_max_input maimakon ExactInput
    buy_amount = BuyAmount.with_max_input(int(amount_usdc * 1_000_000))

    params = SimpleBuyParams(
        dex_type=DexType.PUMPSWAP,
        pay_with=TradeTokenType.USDC,
        amount=buy_amount,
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
        dex_type=DexType.PUMPSWAP,
        receive_as=TradeTokenType.USDC,
        input_mint=token_mint,
        amount=amount_tokens,
        slippage_basis_points=None if settings.auto_slippage else settings.slippage_bps,
    )
    try:
        result = await client.sell(params)
        return {"success": True, "signature": result.signature}
    except Exception as e:
        return {"success": False, "error": str(e)}
